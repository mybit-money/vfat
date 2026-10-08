from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from vfat_report.adapters.hyperevm_nest_exposure import (
    Q96,
    Q128,
    _decode_global_state,
    _decode_position,
    _decode_tick,
    _encode_int24,
    fee_growth_inside,
    get_sqrt_ratio_at_tick,
    principal_amounts,
    resolve_token_id_at,
    snapshot_nest_position,
    uncollected_fee,
)
from vfat_report.contracts import ActivityInput, PositionInput
from vfat_report.historical_state import BlockRef


FIXTURES = Path(__file__).parent / "fixtures" / "hyperevm-nest-exposure"
MANAGER = "0xeaf58788a405f3253814b4559391a22be8616250"
WHYPE = "0x5555555555555555555555555555555555555555"
DRV = "0x9628bba16db41ea7fe1fd84f9ce53bc27c63f59b"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeState:
    def __init__(self, fixture: dict, fail_selector: str | None = None) -> None:
        self.fixture = fixture
        self.fail_selector = fail_selector

    def eth_call(self, to: str, data: str, block: BlockRef) -> str:
        selector = data[:10]
        if selector == self.fail_selector:
            raise RuntimeError("unverified interface")
        if selector == "0x99fbab88":
            return self.fixture["position"]
        if selector == "0xe76c01e4":
            return self.fixture["globalState"]
        if selector == "0x6378ae44":
            return self.fixture["totalFeeGrowth0"]
        if selector == "0xecdecf42":
            return self.fixture["totalFeeGrowth1"]
        if selector == "0xf30dba93":
            tick = int(data[-6:], 16)
            if tick >= 1 << 23:
                tick -= 1 << 24
            position = _decode_position(self.fixture["position"])
            if tick == position.tick_lower:
                return self.fixture["tickLower"]
            if tick == position.tick_upper:
                return self.fixture["tickUpper"]
        raise AssertionError((to, data, block))


class AbiTests(unittest.TestCase):
    def test_decodes_real_position_and_six_word_global_state(self) -> None:
        fixture = _fixture("position-91811-2026-10-07.json")
        position = _decode_position(fixture["position"])
        global_state = _decode_global_state(fixture["globalState"])
        self.assertEqual((position.token0, position.token1), (WHYPE, DRV))
        self.assertEqual((position.tick_lower, position.tick_upper), (52500, 55500))
        self.assertGreater(position.liquidity, 0)
        self.assertEqual(global_state.tick, 54729)
        self.assertTrue(global_state.unlocked)

    def test_negative_int24_and_tick_fee_growth_are_decoded(self) -> None:
        fixture = _fixture("position-93271-negative-ticks.json")
        position = _decode_position(fixture["position"])
        global_state = _decode_global_state(fixture["globalState"])
        lower = _decode_tick(fixture["tickLower"])
        self.assertEqual((position.tick_lower, position.tick_upper), (-321050, -311050))
        self.assertEqual(global_state.tick, -318484)
        self.assertEqual(_encode_int24(-321050)[-6:], "fb19e6")
        self.assertGreater(lower.outer_fee_growth0, 0)
        self.assertGreater(lower.outer_fee_growth1, 0)

    def test_locked_or_malformed_abi_is_rejected(self) -> None:
        fixture = _fixture("position-91811-2026-10-07.json")
        locked = fixture["globalState"][:-64] + "0" * 64
        with self.assertRaisesRegex(ValueError, "unlocked"):
            _decode_global_state(locked)
        for decoder, value in (
            (_decode_position, "0x" + "00" * 32),
            (_decode_global_state, "0x" + "00" * 32),
            (_decode_tick, "0x" + "00" * 32),
        ):
            with self.subTest(decoder=decoder.__name__):
                with self.assertRaisesRegex(ValueError, "length"):
                    decoder(value)


class LiquidityMathTests(unittest.TestCase):
    def test_tick_math_known_values_and_boundaries(self) -> None:
        self.assertEqual(get_sqrt_ratio_at_tick(-1), 79224201403219477170569942574)
        self.assertEqual(get_sqrt_ratio_at_tick(0), Q96)
        self.assertEqual(get_sqrt_ratio_at_tick(1), 79232123823359799118286999568)
        self.assertGreater(get_sqrt_ratio_at_tick(-887272), 0)
        self.assertLess(get_sqrt_ratio_at_tick(887272), 1 << 160)
        with self.assertRaises(ValueError):
            get_sqrt_ratio_at_tick(887273)

    def test_principal_below_inside_above_and_rounding(self) -> None:
        liquidity = Q96
        below = principal_amounts(liquidity, get_sqrt_ratio_at_tick(-1), 0, 1)
        inside = principal_amounts(liquidity, Q96, -1, 1)
        above = principal_amounts(liquidity, get_sqrt_ratio_at_tick(1), 0, 1)
        self.assertEqual(below, (3961111044860422974007763, 0))
        self.assertEqual(inside, (3961111044860422974007763, 3961111044860422974007762))
        self.assertEqual(above, (0, 3961309095461524743049232))
        self.assertEqual(principal_amounts(0, Q96, -1, 1), (0, 0))
        self.assertEqual(principal_amounts(liquidity, Q96, 0, 1), below)

    def test_negative_tick_range_produces_non_negative_amounts(self) -> None:
        amount0, amount1 = principal_amounts(10**18, get_sqrt_ratio_at_tick(-15), -20, -10)
        self.assertGreater(amount0, 0)
        self.assertGreater(amount1, 0)


class FeeMathTests(unittest.TestCase):
    def test_fee_growth_inside_current_tick_branches(self) -> None:
        self.assertEqual(fee_growth_inside(-1, 0, 10, 10 * Q128, 5 * Q128, 3 * Q128), 2 * Q128)
        self.assertEqual(fee_growth_inside(5, 0, 10, 10 * Q128, 2 * Q128, 3 * Q128), 5 * Q128)
        self.assertEqual(fee_growth_inside(10, 0, 10, 10 * Q128, 3 * Q128, 7 * Q128), 4 * Q128)

    def test_uncollected_fee_includes_owed_and_wraps_uint256(self) -> None:
        self.assertEqual(uncollected_fee(7, 5 * Q128, Q128, 11), 39)
        self.assertEqual(fee_growth_inside(5, 0, 10, 1, (1 << 256) - 2, 0), 3)
        self.assertEqual(uncollected_fee(Q128, 1, (1 << 256) - 2, 0), 3)


class LineageTests(unittest.TestCase):
    def _position(self) -> PositionInput:
        return PositionInput(
            position_id=f"{MANAGER}:3", chain_id=999, protocol="nest", position_type="nft",
            sickle_address="0x05a34ca31a38c136b8489d4147112cfc4a92a155",
            token_id="3", nft_manager_address=MANAGER, position_root_token_id="1",
        )

    def _activity(self, hour: int, source: str, recipient: str) -> ActivityInput:
        return ActivityInput(
            999, "0x" + f"{hour:02x}" * 32,
            datetime(2026, 10, 7, hour, tzinfo=timezone.utc), "rebalanced",
            (f"{MANAGER}:{source}",), f"{MANAGER}:{recipient}",
        )

    def test_resolves_root_and_rebalance_lineage_at_timestamp(self) -> None:
        activities = (self._activity(10, "1", "2"), self._activity(20, "2", "3"))
        self.assertEqual(resolve_token_id_at(self._position(), activities, datetime(2026, 10, 7, 9, tzinfo=timezone.utc)), "1")
        self.assertEqual(resolve_token_id_at(self._position(), activities, datetime(2026, 10, 7, 15, tzinfo=timezone.utc)), "2")
        self.assertEqual(resolve_token_id_at(self._position(), activities, datetime(2026, 10, 7, 21, tzinfo=timezone.utc)), "3")

    def test_ambiguous_lineage_returns_unavailable(self) -> None:
        activities = (self._activity(10, "1", "2"), self._activity(11, "1", "4"))
        self.assertIsNone(resolve_token_id_at(
            self._position(), activities, datetime(2026, 10, 7, 15, tzinfo=timezone.utc)
        ))

    def test_non_rebalance_self_recipient_does_not_create_lineage_cycle(self) -> None:
        activity = ActivityInput(
            999, "0x" + "aa" * 32,
            datetime(2026, 10, 7, 10, tzinfo=timezone.utc), "compounded",
            (f"{MANAGER}:1",), f"{MANAGER}:1",
        )
        self.assertEqual(
            resolve_token_id_at(
                self._position(), (activity,),
                datetime(2026, 10, 7, 15, tzinfo=timezone.utc),
            ),
            "1",
        )


class SnapshotTests(unittest.TestCase):
    def _position(self, fixture: dict) -> PositionInput:
        return PositionInput(
            position_id=f"{MANAGER}:{fixture['tokenId']}", chain_id=999, protocol="nest",
            position_type="nft", sickle_address="0x05a34ca31a38c136b8489d4147112cfc4a92a155",
            token_id=fixture["tokenId"], nft_manager_address=fixture["positionManager"],
            metadata={
                "poolAddress": fixture["pool"],
                "underlying": [
                    {"address": WHYPE, "symbol": "WHYPE", "decimals": 18},
                    {"address": DRV, "symbol": "DRV", "decimals": 18},
                ],
            },
        )

    def _block(self, fixture: dict) -> BlockRef:
        value = fixture["block"]
        return BlockRef(
            value["number"], value["hash"],
            datetime.fromisoformat(value["timestamp"].replace("Z", "+00:00")),
        )

    def test_real_probe_reconstructs_exact_components(self) -> None:
        fixture = _fixture("position-91811-2026-10-07.json")
        point = snapshot_nest_position(
            self._position(fixture), fixture["tokenId"], self._block(fixture), FakeState(fixture)
        )
        self.assertEqual(point.status, "complete")
        self.assertEqual([item.token_address for item in point.components], [WHYPE, DRV])
        self.assertTrue(all(item.amount_qualifier == "exact" for item in point.components))
        self.assertEqual(
            [(item.principal_raw_amount, item.fee_raw_amount, item.raw_amount) for item in point.components],
            [
                (8095549228587437172, 0, 8095549228587437172),
                (5382161711866227609584, 0, 5382161711866227609584),
            ],
        )

    def test_fee_interface_failure_retains_principal_as_lower_bound(self) -> None:
        fixture = _fixture("position-91811-2026-10-07.json")
        point = snapshot_nest_position(
            self._position(fixture), fixture["tokenId"], self._block(fixture),
            FakeState(fixture, fail_selector="0xecdecf42"),
        )
        self.assertEqual(point.status, "partial")
        self.assertTrue(all(item.fee_raw_amount is None for item in point.components))
        self.assertTrue(all(item.raw_amount == item.principal_raw_amount for item in point.components))
        self.assertIn("uncollected_fees_unavailable", point.reasons)


if __name__ == "__main__":
    unittest.main()
