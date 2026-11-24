"""Bridge to the RainPool contract (spec section 10) with web3.py.

The backend is the oracle: once the fixed policy rules approve a verified
event, it calls submitVerifiedEvent(policyId, eventId, tier, hash). Only those
four values go on-chain, never personal data.

The oracle key comes only from ORACLE_PRIVATE_KEY. The contract address comes
from CONTRACT_ADDRESS or the contracts.json written by the deploy script. With
either missing, the backend stays in simulated mode and says so.
"""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("rainpool.chain")

CONTRACTS_FILE = Path(__file__).resolve().parents[1] / "contracts.json"
TIER_ENUM = {"moderate": 1, "severe": 2, "extreme": 3}
ZERO32 = "0x" + "00" * 32


class ChainError(Exception):
    pass


class ContractRejected(ChainError):
    """The contract refused the call (a require() failed). `reason` is its message."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class ChainUnavailable(ChainError):
    """The node could not be reached or did not answer in time."""


@dataclass
class TxResult:
    tx_hash: str
    block_number: int
    amount_wei: int
    chain_event_id: str
    network: str


def keccak_text(text: str) -> str:
    from eth_utils import keccak

    return "0x" + keccak(text=text).hex()


def policy_id_hex(policy_id: str) -> str:
    return keccak_text(policy_id)


def chain_event_id(event_id: str, started_at: datetime) -> str:
    """On-chain event id. Includes the start time so a demo reset (which reuses
    EVT-0001) can never collide with an event already paid on the same chain."""
    ts = int((started_at if started_at.tzinfo else started_at.replace(tzinfo=timezone.utc)).timestamp())
    return keccak_text(f"{event_id}|{ts}")


def wei_to_eth(wei: int) -> str:
    return str((Decimal(wei) / Decimal(10**18)).normalize())


def load_deployment(path: Path = CONTRACTS_FILE) -> Optional[dict[str, Any]]:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


class ChainClient:
    def __init__(self, rpc_url: str, private_key: str, deployment: dict[str, Any], address: Optional[str] = None):
        from eth_account import Account
        from web3 import Web3

        self.w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 10}))
        self.account = Account.from_key(private_key)
        self.address = Web3.to_checksum_address(address or deployment["address"])
        self.contract = self.w3.eth.contract(address=self.address, abi=deployment["abi"])
        self.network = deployment.get("network", "unknown")
        self.rpc_url = rpc_url
        self._lock = threading.Lock()  # one transaction at a time: no nonce races

    @classmethod
    def from_settings(cls, settings) -> Optional["ChainClient"]:
        """None (simulated mode) unless both an oracle key and a contract are configured."""
        if not settings.oracle_private_key:
            return None
        deployment = load_deployment()
        if deployment is None:
            log.warning("ORACLE_PRIVATE_KEY is set but contracts.json is missing; run the deploy script")
            return None
        return cls(settings.rpc_url, settings.oracle_private_key, deployment, settings.contract_address or None)

    def _wrap(self, fn):
        from requests.exceptions import RequestException
        from web3.exceptions import ContractLogicError, TimeExhausted

        try:
            return fn()
        except ContractLogicError as exc:
            msg = str(getattr(exc, "message", None) or exc)
            raise ContractRejected(msg.replace("execution reverted: ", "").strip()) from exc
        except (RequestException, TimeExhausted, ConnectionError, OSError) as exc:
            raise ChainUnavailable(f"{type(exc).__name__}: {exc}") from exc

    def submit(self, policy_id: str, event_id_hex: str, tier: str, event_hash_hex: str) -> TxResult:
        if tier not in TIER_ENUM:
            raise ContractRejected(f"no tier {tier!r}")
        fn = self.contract.functions.submitVerifiedEvent(
            bytes.fromhex(policy_id_hex(policy_id)[2:]),
            bytes.fromhex(event_id_hex[2:]),
            TIER_ENUM[tier],
            bytes.fromhex(event_hash_hex.removeprefix("0x")),
        )
        sender = self.account.address

        def send() -> TxResult:
            fn.call({"from": sender})  # dry run: surfaces the contract's revert reason
            tx = fn.build_transaction({
                "from": sender,
                "nonce": self.w3.eth.get_transaction_count(sender, "pending"),
                "chainId": self.w3.eth.chain_id,
            })
            signed = self.account.sign_transaction(tx)
            tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=30)
            if receipt["status"] != 1:
                raise ContractRejected("transaction reverted")
            logs = self.contract.events.PayoutExecuted().process_receipt(receipt)
            amount = int(logs[0]["args"]["amount"]) if logs else 0
            return TxResult(tx_hash="0x" + bytes(tx_hash).hex().removeprefix("0x"),
                            block_number=int(receipt["blockNumber"]), amount_wei=amount,
                            chain_event_id=event_id_hex, network=self.network)

        with self._lock:
            return self._wrap(send)

    def onchain_hash(self, event_id_hex: str) -> Optional[str]:
        raw = self._wrap(lambda: self.contract.functions.eventHash(bytes.fromhex(event_id_hex[2:])).call())
        h = "0x" + bytes(raw).hex()
        return None if h == ZERO32 else h[2:]

    def status(self) -> dict[str, Any]:
        def read():
            return {
                "mode": "onchain",
                "network": self.network,
                "chain_id": self.w3.eth.chain_id,
                "contract": self.address,
                "oracle_matches": self.contract.functions.oracle().call() == self.account.address,
                "pool_balance_eth": wei_to_eth(self.contract.functions.poolBalance().call()),
            }
        try:
            return self._wrap(read)
        except ChainError as exc:
            return {"mode": "onchain", "network": self.network, "contract": self.address,
                    "reachable": False, "error": str(exc)}
