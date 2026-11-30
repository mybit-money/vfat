from __future__ import annotations

import unittest
from datetime import datetime, timezone
from decimal import Decimal

from vfat_report.asset_exposure import (
    build_asset_exposure_days,
    collect_asset_price_requests,
)
from vfat_report.contracts import AssetExposureComponent, AssetExposurePoint
from vfat_report.prices import PriceQuote


UTC = timezone.utc
WHYPE = "0x5555555555555555555555555555555555555555"
DRV = "0x9628bba16db41ea7fe1fd84f9ce53bc27c63f59b"
USDC = "0xb88339cb7199b77e23db6e890353e22632ba630f"
OTHER_USDC = "0x" + "cc" * 20


def _component(
    address: str, symbol: str, decimals: int, raw: int,
    qualifier: str = "exact",
) -> AssetExposureComponent:
    fee = 0 if qualifier == "exact" else None
    return AssetExposureComponent(
        address, symbol, decimals, raw, fee, raw, qualifier,
        () if qualifier == "exact" else ("uncollected_fees_unavailable",),
    )


def _point(day: int, position: str, *components: AssetExposureComponent, status: str = "complete") -> AssetExposurePoint:
    timestamp = datetime(2026, 10, day, 23, tzinfo=UTC)
    return AssetExposurePoint(
        position, 999, timestamp, day, "0x" + f"{day:064x}", status,
        tuple(components), () if status == "complete" else ("partial_position",),
    )


def _quote(address: str, timestamp: datetime, price: str) -> PriceQuote:
    unix = int(timestamp.timestamp())
    return PriceQuote(address, unix, unix, Decimal(price), None, "fixture")


class AssetExposureTests(unittest.TestCase):
    def test_sums_unique_assets_across_positions_and_pairs(self) -> None:
        points = (
            _point(7, "p1", _component(WHYPE, "WHYPE", 18, 10**18), _component(DRV, "DRV", 18, 2 * 10**18)),
            _point(7, "p2", _component(WHYPE, "WHYPE", 18, 3 * 10**18), _component(DRV, "DRV", 18, 4 * 10**18)),
            _point(7, "p3", _component(WHYPE, "WHYPE", 18, 5 * 10**18), _component(USDC, "USDC", 6, 6 * 10**6)),
        )
        timestamp = points[0].timestamp
        quotes = {
            (WHYPE, int(timestamp.timestamp())): _quote(WHYPE, timestamp, "10"),
            (DRV, int(timestamp.timestamp())): _quote(DRV, timestamp, "2"),
            (USDC, int(timestamp.timestamp())): _quote(USDC, timestamp, "1"),
        }
        day = build_asset_exposure_days(points, quotes, price_token_resolver=str.lower)[0]
        assets = {asset.token_address: asset for asset in day.assets}
        self.assertEqual(assets[WHYPE].amount, Decimal("9"))
        self.assertEqual(assets[WHYPE].usd_value, Decimal("90"))
        self.assertEqual(assets[WHYPE].source_position_ids, ("p1", "p2", "p3"))
        self.assertEqual(assets[DRV].amount, Decimal("6"))
        self.assertEqual(assets[USDC].amount, Decimal("6"))
        self.assertEqual(day.total_usd, Decimal("108"))
        self.assertEqual(day.total_usd_qualifier, "exact")

    def test_reward_like_tokens_are_excluded_unless_they_are_components(self) -> None:
        point = _point(7, "p1", _component(WHYPE, "WHYPE", 18, 10**18))
        day = build_asset_exposure_days((point,), {}, price_token_resolver=str.lower)[0]
        self.assertEqual([asset.token_address for asset in day.assets], [WHYPE])

    def test_same_symbol_different_address_stays_separate_and_order_is_stable(self) -> None:
        points = (
            _point(7, "z", _component(OTHER_USDC, "USDC", 6, 2 * 10**6)),
            _point(7, "a", _component(USDC, "USDC", 6, 10**6)),
            _point(8, "n", _component(WHYPE, "WHYPE", 18, 10**18)),
        )
        days = build_asset_exposure_days(reversed(points), {}, price_token_resolver=str.lower)
        self.assertEqual([day.day.isoformat() for day in days], ["2026-10-08", "2026-10-07"])
        self.assertEqual([asset.token_address for asset in days[1].assets], sorted((OTHER_USDC, USDC)))

    def test_partial_amount_is_lower_bound_and_missing_quote_keeps_amount(self) -> None:
        point = _point(
            7, "p1", _component(WHYPE, "WHYPE", 18, 2 * 10**18, "lower_bound"),
            _component(DRV, "DRV", 18, 3 * 10**18), status="partial",
        )
        quote = _quote(WHYPE, point.timestamp, "10")
        days = build_asset_exposure_days(
            (point,), {(WHYPE, int(point.timestamp.timestamp())): quote},
            price_token_resolver=str.lower,
        )
        assets = {asset.token_address: asset for asset in days[0].assets}
        self.assertEqual(assets[WHYPE].amount_qualifier, "lower_bound")
        self.assertEqual(assets[WHYPE].usd_value, Decimal("20"))
        self.assertIsNone(assets[DRV].price_usd)
        self.assertIsNone(assets[DRV].usd_value)
        self.assertEqual(assets[DRV].amount, Decimal("3"))
        self.assertIsNone(days[0].total_usd)
        self.assertIsNone(days[0].total_usd_qualifier)
        self.assertIn("historical_asset_usd_unavailable", days[0].reasons)

    def test_estimated_quote_is_disclosed_on_asset_and_day(self) -> None:
        point = _point(7, "p1", _component(WHYPE, "WHYPE", 18, 2 * 10**18))
        unix = int(point.timestamp.timestamp())
        quote = PriceQuote(
            WHYPE, unix, unix - 901, Decimal("10"), None, "fixture",
            is_estimated=True, distance_seconds=901,
        )

        day = build_asset_exposure_days(
            (point,), {(WHYPE, unix): quote}, price_token_resolver=str.lower,
        )[0]

        self.assertEqual(day.assets[0].usd_value, Decimal("20"))
        self.assertIn("historical_asset_usd_estimated:901s", day.assets[0].reasons)
        self.assertIn("historical_asset_usd_estimated:901s", day.reasons)

    def test_price_requests_are_deduplicated_after_token_normalization(self) -> None:
        points = (
            _point(7, "p1", _component(WHYPE.upper().replace("0X", "0x"), "WHYPE", 18, 1)),
            _point(7, "p2", _component(WHYPE, "WHYPE", 18, 2)),
        )
        self.assertEqual(
            collect_asset_price_requests(points, str.lower),
            ((WHYPE, points[0].timestamp),),
        )

    def test_latest_intraday_point_per_position_wins(self) -> None:
        early = _point(7, "p1", _component(WHYPE, "WHYPE", 18, 10**18))
        late = AssetExposurePoint(
            early.position_id, early.chain_id, early.timestamp.replace(hour=23, minute=30),
            99, "0x" + "99" * 32, "complete",
            (_component(WHYPE, "WHYPE", 18, 3 * 10**18),),
        )
        day = build_asset_exposure_days((late, early), {}, price_token_resolver=str.lower)[0]
        self.assertEqual(day.assets[0].amount, Decimal("3"))
        self.assertEqual(day.assets[0].source_position_ids, ("p1",))


if __name__ == "__main__":
    unittest.main()
