// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

// Test-only helpers. Never deployed by scripts/deploy.ts.

interface IRainPool {
    function submitVerifiedEvent(bytes32 policyId, bytes32 eventId, uint8 tier, bytes32 hash) external;
}

/// A farmer wallet that is also (wrongly) the oracle and tries to re-enter on payment.
contract ReentrantFarmer {
    IRainPool public pool;
    bytes32 public policyId;
    bytes32 public secondEventId;
    bool public reentryAttempted;
    bool public reentrySucceeded;

    constructor(address p) { pool = IRainPool(p); }

    function arm(bytes32 policy, bytes32 second) external {
        policyId = policy;
        secondEventId = second;
    }

    function trigger(bytes32 eventId, bytes32 hash) external {
        pool.submitVerifiedEvent(policyId, eventId, 2, hash);
    }

    receive() external payable {
        if (!reentryAttempted) {
            reentryAttempted = true;
            try pool.submitVerifiedEvent(policyId, secondEventId, 2, bytes32(0)) {
                reentrySucceeded = true;
            } catch {}
        }
    }
}

/// A farmer wallet that refuses payment.
contract RejectingFarmer {
    receive() external payable { revert("no thanks"); }
}
