import { HardhatUserConfig } from "hardhat/config";
import "@nomicfoundation/hardhat-toolbox";

// Keys only from environment variables. The local node uses Hardhat's public test accounts.
const sepoliaKey = process.env.DEPLOYER_PRIVATE_KEY;

const config: HardhatUserConfig = {
  solidity: {
    version: "0.8.24",
    settings: { optimizer: { enabled: true, runs: 200 } },
  },
  networks: {
    localhost: { url: process.env.RPC_URL || "http://127.0.0.1:8545" },
    ...(process.env.SEPOLIA_RPC_URL && sepoliaKey
      ? { sepolia: { url: process.env.SEPOLIA_RPC_URL, accounts: [sepoliaKey] } }
      : {}),
  },
};

export default config;
