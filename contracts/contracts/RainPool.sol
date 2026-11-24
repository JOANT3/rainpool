// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

// RainPool: pays verified parametric events from a community pool.
// Demo only, demo currency. Real deployment requires licensed insurer partners.
// No personal data on-chain: only policy ID, tier, amount and the SHA-256 event hash
// (plus the farmer's payout address). Off-chain fixed policy rules decide eligibility;
// this contract enforces the oracle role, one payout per event, the policy period,
// the coverage cap and the pool balance.

import "@openzeppelin/contracts/access/Ownable.sol";
import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";

contract RainPool is Ownable, ReentrancyGuard {
    enum Tier { None, Moderate, Severe, Extreme }

    struct Policy {
        address farmer;
        uint256 coverage;          // wei (demo currency)
        uint16[3] tierBps;         // payout % of coverage in basis points
        uint64 activeFrom;
        uint64 activeTo;
        uint256 paidOut;
        bool active;
    }

    address public oracle;
    uint256 public poolBalance;
    mapping(bytes32 => Policy) public policies;       // policyId => Policy
    mapping(bytes32 => bool) public eventPaid;        // eventId => paid
    mapping(bytes32 => bytes32) public eventHash;     // eventId => sha256

    event PolicyRegistered(bytes32 indexed policyId, address indexed farmer, uint256 coverage);
    event PoolFunded(address indexed from, uint256 amount);
    event PayoutExecuted(bytes32 indexed policyId, bytes32 indexed eventId, Tier tier, uint256 amount, bytes32 hash);

    modifier onlyOracle() { require(msg.sender == oracle, "not oracle"); _; }

    constructor(address _oracle) Ownable(msg.sender) { oracle = _oracle; }

    function setOracle(address a) external onlyOwner { oracle = a; }

    function fundPool() external payable {
        poolBalance += msg.value;
        emit PoolFunded(msg.sender, msg.value);
    }

    function registerPolicy(
        bytes32 policyId, address farmer, uint256 coverage,
        uint16[3] calldata tierBps, uint64 from, uint64 to
    ) external onlyOwner {
        require(!policies[policyId].active, "exists");
        policies[policyId] = Policy(farmer, coverage, tierBps, from, to, 0, true);
        emit PolicyRegistered(policyId, farmer, coverage);
    }

    function submitVerifiedEvent(
        bytes32 policyId, bytes32 eventId, Tier tier, bytes32 hash
    ) external onlyOracle nonReentrant {
        Policy storage p = policies[policyId];
        require(p.active, "inactive");
        require(block.timestamp >= p.activeFrom && block.timestamp <= p.activeTo, "outside period");
        require(!eventPaid[eventId], "already paid");
        require(tier != Tier.None, "no tier");

        uint256 amount = (p.coverage * p.tierBps[uint8(tier) - 1]) / 10000;
        require(p.paidOut + amount <= p.coverage, "coverage exceeded");
        require(amount <= poolBalance, "pool underfunded");

        eventPaid[eventId] = true;
        eventHash[eventId] = hash;
        p.paidOut += amount;
        poolBalance -= amount;

        (bool ok, ) = p.farmer.call{value: amount}("");
        require(ok, "transfer failed");
        emit PayoutExecuted(policyId, eventId, tier, amount, hash);
    }
}
