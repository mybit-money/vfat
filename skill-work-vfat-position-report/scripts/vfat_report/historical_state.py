from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .cache import ReportCache
from .rpc import JsonRpcClient


BLOCK_HASH = re.compile(r"^0x[0-9a-fA-F]{64}$")
ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")
CALLDATA = re.compile(r"^0x(?:[0-9a-fA-F]{2})*$")


@dataclass(frozen=True)
class BlockRef:
    number: int
    block_hash: str
    timestamp: datetime


class HistoricalStateClient:
    def __init__(self, rpc: JsonRpcClient, cache: ReportCache) -> None:
        self.rpc = rpc
        self.cache = cache
        self._genesis: BlockRef | None = None

    def resolve_block_at_or_before(
        self, target: datetime, *, refresh: bool = False
    ) -> BlockRef:
        if target.tzinfo is None:
            raise ValueError("target timestamp must include a timezone")
        target = target.astimezone(timezone.utc)
        target_key = int(target.timestamp() * 1_000_000)
        cache_key = f"historical_block_{target_key}"
        if not refresh:
            cached = self.cache.get_snapshot(cache_key)
            if cached is not None:
                block = self._block_ref_from_cache(cached, cache_key)
                self._validate_canonical_block(block)
                return block

        latest_raw = self.rpc.call("eth_blockNumber", [])
        latest_number = self._hex_integer(latest_raw, "eth_blockNumber")
        genesis = self._get_genesis()
        if target < genesis.timestamp:
            raise ValueError("target timestamp is before genesis")

        low = genesis.number
        high = latest_number
        best = genesis
        while low <= high:
            middle = (low + high) // 2
            block = self._get_block(middle)
            if block.timestamp <= target:
                best = block
                low = middle + 1
            else:
                high = middle - 1

        self.cache.put_snapshot(
            cache_key,
            {
                "blockNumber": best.number,
                "blockHash": best.block_hash,
                "timestamp": self._format_timestamp(best.timestamp),
            },
        )
        return best

    def _get_genesis(self) -> BlockRef:
        if self._genesis is not None:
            return self._genesis
        try:
            self._genesis = self._get_block(0)
        except RuntimeError:
            self._genesis = self._get_block(1)
        return self._genesis

    def eth_call(self, to: str, data: str, block: BlockRef) -> str:
        if not isinstance(to, str) or not ADDRESS.fullmatch(to):
            raise ValueError("eth_call target must be a 20-byte EVM address")
        if not isinstance(data, str) or not CALLDATA.fullmatch(data):
            raise ValueError("eth_call data must be an even-length hex string")
        self._validate_canonical_block(block)

        normalized_to = to.lower()
        normalized_data = data.lower()
        calldata_hash = hashlib.sha256(bytes.fromhex(normalized_data[2:])).hexdigest()
        cache_key = (
            f"historical_call_{self.cache.chain_id}_{block.block_hash[2:].lower()}_"
            f"{normalized_to[2:]}_{calldata_hash}"
        )
        cached = self.cache.get_snapshot(cache_key)
        if cached is not None:
            cached_hash = str(cached.get("blockHash", "")).lower()
            if cached_hash != block.block_hash.lower():
                raise ValueError("cached_block_hash_mismatch")
            result = cached.get("result")
            if not isinstance(result, str) or not result.startswith("0x"):
                raise ValueError("cached historical eth_call result is malformed")
            return result

        result = self.rpc.call(
            "eth_call",
            [{"to": normalized_to, "data": normalized_data}, hex(block.number)],
        )
        if not isinstance(result, str) or not result.startswith("0x"):
            raise ValueError("historical eth_call returned malformed data")
        self.cache.put_snapshot(
            cache_key,
            {"blockHash": block.block_hash.lower(), "result": result.lower()},
        )
        return result.lower()

    def _validate_canonical_block(self, block: BlockRef) -> None:
        canonical = self._get_block(block.number)
        if canonical.block_hash != block.block_hash.lower():
            raise ValueError("cached_block_hash_mismatch")

    def _get_block(self, number: int) -> BlockRef:
        raw = self.rpc.call("eth_getBlockByNumber", [hex(number), False])
        if not isinstance(raw, Mapping):
            raise ValueError(f"eth_getBlockByNumber returned null or malformed block {number}")
        block_number = self._hex_integer(raw.get("number"), "block.number")
        if block_number != number:
            raise ValueError(f"block number mismatch: requested {number}, got {block_number}")
        timestamp = self._hex_integer(raw.get("timestamp"), "block.timestamp")
        block_hash = str(raw.get("hash", "")).lower()
        if not BLOCK_HASH.fullmatch(block_hash):
            raise ValueError("block.hash must be a 32-byte hash")
        return BlockRef(
            number=block_number,
            block_hash=block_hash,
            timestamp=datetime.fromtimestamp(timestamp, tz=timezone.utc),
        )

    @staticmethod
    def _hex_integer(value: Any, field: str) -> int:
        if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]+", value):
            raise ValueError(f"{field} must be a hexadecimal integer")
        return int(value, 16)

    @classmethod
    def _block_ref_from_cache(cls, value: Mapping[str, Any], key: str) -> BlockRef:
        number = value.get("blockNumber")
        block_hash = str(value.get("blockHash", "")).lower()
        raw_timestamp = value.get("timestamp")
        if not isinstance(number, int) or isinstance(number, bool) or number < 0:
            raise ValueError(f"cached block number is malformed: {key}")
        if not BLOCK_HASH.fullmatch(block_hash):
            raise ValueError(f"cached block hash is malformed: {key}")
        if not isinstance(raw_timestamp, str):
            raise ValueError(f"cached block timestamp is malformed: {key}")
        try:
            timestamp = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError(f"cached block timestamp is malformed: {key}") from error
        if timestamp.tzinfo is None:
            raise ValueError(f"cached block timestamp is malformed: {key}")
        return BlockRef(number, block_hash, timestamp.astimezone(timezone.utc))

    @staticmethod
    def _format_timestamp(value: datetime) -> str:
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
