import { loadFixture, time } from "@nomicfoundation/hardhat-toolbox/network-helpers";
import { expect } from "chai";
import { ethers } from "hardhat";

const Tier = { None: 0, Moderate: 1, Severe: 2, Extreme: 3 };
const id = (s: string) => ethers.keccak256(ethers.toUtf8Bytes(s));
const POLICY = id("POL-RP001-2026");
const HASH = "0x" + "ab".repeat(32);
const COVERAGE = ethers.parseEther("1");
const BPS: [number, number, number] = [2000, 5000, 8000];
const DAY = 24 * 3600;

async function deployed() {
  const [owner, oracle, farmer, stranger] = await ethers.getSigners();
  const pool = await ethers.deployContract("RainPool", [oracle.address]);
  const now = await time.latest();
  await pool.registerPolicy(POLICY, farmer.address, COVERAGE, BPS, now - DAY, now + 30 * DAY);
  await pool.connect(stranger).fundPool({ value: ethers.parseEther("10") });
  return { pool, owner, oracle, farmer, stranger, now };
}

describe("RainPool", () => {
  describe("setup", () => {
    it("sets owner and oracle", async () => {
      const { pool, owner, oracle } = await loadFixture(deployed);
      expect(await pool.owner()).to.equal(owner.address);
      expect(await pool.oracle()).to.equal(oracle.address);
    });

    it("only the owner can change the oracle", async () => {
      const { pool, stranger } = await loadFixture(deployed);
      await expect(pool.connect(stranger).setOracle(stranger.address))
        .to.be.revertedWithCustomError(pool, "OwnableUnauthorizedAccount");
      await pool.setOracle(stranger.address);
      expect(await pool.oracle()).to.equal(stranger.address);
    });

    it("anyone can fund the pool", async () => {
      const { pool, stranger } = await loadFixture(deployed);
      await expect(pool.connect(stranger).fundPool({ value: 5n }))
        .to.emit(pool, "PoolFunded").withArgs(stranger.address, 5n);
      expect(await pool.poolBalance()).to.equal(ethers.parseEther("10") + 5n);
    });

    it("registers a policy once, owner only", async () => {
      const { pool, farmer, stranger, now } = await loadFixture(deployed);
      const p = await pool.policies(POLICY);
      expect(p.farmer).to.equal(farmer.address);
      expect(p.coverage).to.equal(COVERAGE);
      expect(p.active).to.equal(true);
      await expect(pool.registerPolicy(POLICY, farmer.address, 1n, BPS, now, now + DAY)).to.be.revertedWith("exists");
      await expect(pool.connect(stranger).registerPolicy(id("X"), farmer.address, 1n, BPS, now, now + DAY))
        .to.be.revertedWithCustomError(pool, "OwnableUnauthorizedAccount");
      await expect(pool.registerPolicy(id("POL-2"), farmer.address, 7n, BPS, now, now + DAY))
        .to.emit(pool, "PolicyRegistered").withArgs(id("POL-2"), farmer.address, 7n);
    });
  });

  describe("submitVerifiedEvent", () => {
    it("pays the farmer the tier share and records the hash", async () => {
      const { pool, oracle, farmer } = await loadFixture(deployed);
      const ev = id("EVT-0001");
      const half = ethers.parseEther("0.5");
      const tx = pool.connect(oracle).submitVerifiedEvent(POLICY, ev, Tier.Severe, HASH);
      await expect(tx).to.changeEtherBalances([farmer, pool], [half, -half]);
      await expect(tx).to.emit(pool, "PayoutExecuted").withArgs(POLICY, ev, Tier.Severe, half, HASH);
      expect(await pool.eventPaid(ev)).to.equal(true);
      expect(await pool.eventHash(ev)).to.equal(HASH);
      expect(await pool.poolBalance()).to.equal(ethers.parseEther("9.5"));
      expect((await pool.policies(POLICY)).paidOut).to.equal(half);
    });

    for (const [name, tier, share] of [["moderate", Tier.Moderate, "0.2"], ["extreme", Tier.Extreme, "0.8"]] as const) {
      it(`pays ${share} of coverage for ${name}`, async () => {
        const { pool, oracle, farmer } = await loadFixture(deployed);
        await expect(pool.connect(oracle).submitVerifiedEvent(POLICY, id(name), tier, HASH))
          .to.changeEtherBalance(farmer, ethers.parseEther(share));
      });
    }

    it("only the oracle can submit", async () => {
      const { pool, owner, farmer } = await loadFixture(deployed);
      for (const who of [owner, farmer]) {
        await expect(pool.connect(who).submitVerifiedEvent(POLICY, id("E"), Tier.Severe, HASH))
          .to.be.revertedWith("not oracle");
      }
    });

    it("rejects a second payout for the same event", async () => {
      const { pool, oracle } = await loadFixture(deployed);
      await pool.connect(oracle).submitVerifiedEvent(POLICY, id("E"), Tier.Moderate, HASH);
      await expect(pool.connect(oracle).submitVerifiedEvent(POLICY, id("E"), Tier.Moderate, HASH))
        .to.be.revertedWith("already paid");
    });

    it("enforces the coverage cap", async () => {
      const { pool, oracle } = await loadFixture(deployed);
      await pool.connect(oracle).submitVerifiedEvent(POLICY, id("E1"), Tier.Extreme, HASH); // 0.8
      await expect(pool.connect(oracle).submitVerifiedEvent(POLICY, id("E2"), Tier.Severe, HASH)) // +0.5
        .to.be.revertedWith("coverage exceeded");
      await pool.connect(oracle).submitVerifiedEvent(POLICY, id("E3"), Tier.Moderate, HASH); // +0.2 = 1.0 exactly
      expect((await pool.policies(POLICY)).paidOut).to.equal(COVERAGE);
    });

    it("rejects events outside the policy period", async () => {
      const { pool, oracle, farmer, now } = await loadFixture(deployed);
      await pool.registerPolicy(id("FUTURE"), farmer.address, COVERAGE, BPS, now + 10 * DAY, now + 20 * DAY);
      await expect(pool.connect(oracle).submitVerifiedEvent(id("FUTURE"), id("E"), Tier.Severe, HASH))
        .to.be.revertedWith("outside period");
      await time.increaseTo(now + 31 * DAY); // past the main policy's end
      await expect(pool.connect(oracle).submitVerifiedEvent(POLICY, id("E"), Tier.Severe, HASH))
        .to.be.revertedWith("outside period");
    });

    it("rejects an unknown policy and tier None", async () => {
      const { pool, oracle } = await loadFixture(deployed);
      await expect(pool.connect(oracle).submitVerifiedEvent(id("NOPE"), id("E"), Tier.Severe, HASH))
        .to.be.revertedWith("inactive");
      await expect(pool.connect(oracle).submitVerifiedEvent(POLICY, id("E"), Tier.None, HASH))
        .to.be.revertedWith("no tier");
    });

    it("rejects payouts the pool cannot cover", async () => {
      const [owner, oracle, farmer] = await ethers.getSigners();
      const pool = await ethers.deployContract("RainPool", [oracle.address]);
      const now = await time.latest();
      await pool.registerPolicy(POLICY, farmer.address, COVERAGE, BPS, now - DAY, now + DAY);
      await pool.fundPool({ value: ethers.parseEther("0.3") });
      await expect(pool.connect(oracle).submitVerifiedEvent(POLICY, id("E"), Tier.Severe, HASH))
        .to.be.revertedWith("pool underfunded");
      expect(await pool.eventPaid(id("E"))).to.equal(false);
      expect(owner.address).to.not.equal(farmer.address);
    });

    it("rolls back everything if the farmer refuses the payment", async () => {
      const { pool, oracle, now } = await loadFixture(deployed);
      const refuser = await ethers.deployContract("RejectingFarmer");
      await pool.registerPolicy(id("R"), await refuser.getAddress(), COVERAGE, BPS, now - DAY, now + DAY);
      await expect(pool.connect(oracle).submitVerifiedEvent(id("R"), id("E"), Tier.Severe, HASH))
        .to.be.revertedWith("transfer failed");
      expect(await pool.eventPaid(id("E"))).to.equal(false);
      expect(await pool.poolBalance()).to.equal(ethers.parseEther("10"));
    });
  });

  describe("reentrancy", () => {
    it("blocks a farmer contract from re-entering during payment", async () => {
      const { pool, now } = await loadFixture(deployed);
      const attacker = await ethers.deployContract("ReentrantFarmer", [await pool.getAddress()]);
      const attackerAddr = await attacker.getAddress();
      // Worst case: the attacker is both the farmer and the oracle.
      await pool.setOracle(attackerAddr);
      await pool.registerPolicy(id("ATTACK"), attackerAddr, COVERAGE, BPS, now - DAY, now + DAY);
      await attacker.arm(id("ATTACK"), id("E2"));

      await attacker.trigger(id("E1"), HASH);

      expect(await attacker.reentryAttempted()).to.equal(true);
      expect(await attacker.reentrySucceeded()).to.equal(false);
      expect(await pool.eventPaid(id("E1"))).to.equal(true);
      expect(await pool.eventPaid(id("E2"))).to.equal(false);
      expect(await ethers.provider.getBalance(attackerAddr)).to.equal(ethers.parseEther("0.5"));
      expect(await pool.poolBalance()).to.equal(ethers.parseEther("9.5"));
    });
  });
});
