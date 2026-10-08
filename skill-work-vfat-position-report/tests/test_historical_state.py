from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from vfat_report.cache import ReportCache
from vfat_report.historical_state import BlockRef, HistoricalStateClient


WALLET = "0x330d2a845d2df4e329034d72719c7c53f9c1f87a"
CONTRACT = "0x" + "ab" * 20


class FakeRpc:
    def __init__(self) -> None:
        self.blocks = {
            0: self._block(0, 0, "1"),
            1: self._block(1, 100, "2"),
            2: self._block(2, 200, "3"),
            3: self._block(3, 300, "4"),
        }
        self.calls: list[tuple[str, list[Any]]] = []
        self.call_result = "0x1234"
        self.failure: Exception | None = None

    @staticmethod
    def _block(number: int, timestamp: int, digit: str) -> dict[str, str]:
        return {"number": hex(number), "timestamp": hex(timestamp), "hash": "0x" + digit * 64}

    def call(self, method: str, params: list[Any]) -> Any:
        self.calls.append((method, params))
        if self.failure is not None:
            raise self.failure
        if method == "eth_blockNumber":
            return hex(max(self.blocks))
        if method == "eth_getBlockByNumber":
            return self.blocks.get(int(params[0], 16))
        if method == "eth_call":
            return self.call_result
        raise AssertionError(method)


def _utc(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


class HistoricalStateTests(unittest.TestCase):
    def _client(self, root: Path, rpc: FakeRpc) -> HistoricalStateClient:
        return HistoricalStateClient(rpc, ReportCache(root, 999, WALLET))

    def test_exact_timestamp_selects_exact_block(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            block = self._client(Path(temporary), FakeRpc()).resolve_block_at_or_before(_utc(200))
            self.assertEqual(block.number, 2)
            self.assertEqual(block.timestamp, _utc(200))

    def test_between_blocks_selects_previous_block(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            block = self._client(Path(temporary), FakeRpc()).resolve_block_at_or_before(_utc(250))
            self.assertEqual(block.number, 2)

    def test_pre_genesis_and_naive_timestamp_fail(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            client = self._client(Path(temporary), FakeRpc())
            with self.assertRaisesRegex(ValueError, "before genesis"):
                client.resolve_block_at_or_before(_utc(-1))
            with self.assertRaisesRegex(ValueError, "timezone"):
                client.resolve_block_at_or_before(datetime(2026, 1, 1))

    def test_chain_whose_first_valid_block_is_one(self) -> None:
        class BlockOneGenesisRpc(FakeRpc):
            def call(self, method: str, params: list[Any]) -> Any:
                if method == "eth_getBlockByNumber" and params[0] == "0x0":
                    self.calls.append((method, params))
                    raise RuntimeError("invalid block height: 0")
                return super().call(method, params)

        with tempfile.TemporaryDirectory() as temporary:
            rpc = BlockOneGenesisRpc()
            block = self._client(Path(temporary), rpc).resolve_block_at_or_before(_utc(150))
            self.assertEqual(block.number, 1)

    def test_resolution_cache_hit_avoids_second_search(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rpc = FakeRpc()
            client = self._client(Path(temporary), rpc)
            first = client.resolve_block_at_or_before(_utc(250))
            rpc.calls.clear()
            second = client.resolve_block_at_or_before(_utc(250))
            self.assertEqual(second, first)
            self.assertEqual([method for method, _ in rpc.calls], ["eth_getBlockByNumber"])

    def test_endpoint_failure_is_not_cached(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rpc = FakeRpc()
            rpc.failure = RuntimeError("endpoint unavailable")
            client = self._client(Path(temporary), rpc)
            with self.assertRaisesRegex(RuntimeError, "endpoint unavailable"):
                client.resolve_block_at_or_before(_utc(250))
            rpc.failure = None
            self.assertEqual(client.resolve_block_at_or_before(_utc(250)).number, 2)

    def test_cached_block_hash_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rpc = FakeRpc()
            client = self._client(Path(temporary), rpc)
            block = client.resolve_block_at_or_before(_utc(250))
            self.assertEqual(client.eth_call(CONTRACT, "0xdeadbeef", block), "0x1234")
            rpc.blocks[2] = rpc._block(2, 200, "f")
            with self.assertRaisesRegex(ValueError, "cached_block_hash_mismatch"):
                client.eth_call(CONTRACT, "0xdeadbeef", block)

    def test_eth_call_uses_immutable_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rpc = FakeRpc()
            client = self._client(Path(temporary), rpc)
            block = BlockRef(2, rpc.blocks[2]["hash"], _utc(200))
            self.assertEqual(client.eth_call(CONTRACT, "0xdeadbeef", block), "0x1234")
            rpc.calls.clear()
            self.assertEqual(client.eth_call(CONTRACT, "0xdeadbeef", block), "0x1234")
            self.assertEqual([method for method, _ in rpc.calls], ["eth_getBlockByNumber"])


if __name__ == "__main__":
    unittest.main()
