from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from vfat_report.asset_exposure import reconcile_asset_exposure
from vfat_report.contracts import (
    AssetExposureAsset,
    AssetExposureDay,
    CapitalPoint,
    Diagnostics,
    Report,
)
from vfat_report.html_report import render_html


UTC = timezone.utc
WHYPE = "0x5555555555555555555555555555555555555555"
DRV = "0x9628bba16db41ea7fe1fd84f9ce53bc27c63f59b"


def _asset(
    address: str, symbol: str, amount: str, usd: str | None,
    positions: tuple[str, ...], qualifier: str = "exact",
    reasons: tuple[str, ...] = (),
) -> AssetExposureAsset:
    decimals = 18
    raw = int(Decimal(amount) * (Decimal(10) ** decimals))
    value = Decimal(usd) if usd is not None else None
    return AssetExposureAsset(
        999, address, symbol, decimals, raw, Decimal(amount), qualifier,
        value / Decimal(amount) if value is not None and Decimal(amount) else None,
        value, positions, reasons,
    )


def _day(
    day: int, assets: tuple[AssetExposureAsset, ...], total: str | None,
    status: str = "complete", qualifier: str | None = "exact",
) -> AssetExposureDay:
    return AssetExposureDay(
        date(2026, 10, day), status, datetime(2026, 10, day, 23, tzinfo=UTC),
        assets, Decimal(total) if total is not None else None, qualifier,
    )


class ReconciliationTests(unittest.TestCase):
    def test_uses_latest_fresh_point_per_contributing_position(self) -> None:
        day = _day(7, (_asset(WHYPE, "WHYPE", "10", "100", ("p1", "p2")),), "100")
        points = (
            CapitalPoint("p1", day.snapshot_timestamp - timedelta(minutes=60), Decimal("40")),
            CapitalPoint("p1", day.snapshot_timestamp - timedelta(minutes=10), Decimal("45")),
            CapitalPoint("p2", day.snapshot_timestamp - timedelta(minutes=5), Decimal("55")),
        )
        self.assertEqual(reconcile_asset_exposure((day,), points), ())

    def test_skips_missing_stale_or_partial_evidence(self) -> None:
        exact = _day(7, (_asset(WHYPE, "WHYPE", "10", "100", ("p1", "p2")),), "100")
        stale = (
            CapitalPoint("p1", exact.snapshot_timestamp - timedelta(minutes=66), Decimal("1")),
            CapitalPoint("p2", exact.snapshot_timestamp, Decimal("1")),
        )
        lower = _day(
            7, (_asset(WHYPE, "WHYPE", "10", "100", ("p1",), "lower_bound"),),
            "100", "partial", "lower_bound",
        )
        self.assertEqual(reconcile_asset_exposure((exact,), stale), ())
        self.assertEqual(reconcile_asset_exposure((lower,), (
            CapitalPoint("p1", lower.snapshot_timestamp, Decimal("50")),
        )), ())

    def test_warns_only_when_difference_exceeds_one_dollar_and_one_percent(self) -> None:
        day = _day(7, (_asset(WHYPE, "WHYPE", "10", "102", ("p1",)),), "102")
        original = day.assets[0].raw_amount
        warnings = reconcile_asset_exposure((day,), (
            CapitalPoint("p1", day.snapshot_timestamp, Decimal("100")),
        ))
        self.assertEqual(warnings, ("asset_exposure_value_mismatch:2026-10-07:2",))
        self.assertEqual(day.assets[0].raw_amount, original)
        near = _day(7, (_asset(WHYPE, "WHYPE", "10", "100.50", ("p1",)),), "100.50")
        self.assertEqual(reconcile_asset_exposure((near,), (
            CapitalPoint("p1", near.snapshot_timestamp, Decimal("100")),
        )), ())


class ExposureHtmlTests(unittest.TestCase):
    def test_renders_daily_asset_table_with_qualifiers_totals_and_escaping(self) -> None:
        days = (
            _day(8, (
                _asset(WHYPE, "WHYPE<script>", "2", "20", ("p1",), "lower_bound"),
                _asset(DRV, "DRV", "3", None, ("p1",)),
            ), None, "partial", None),
            _day(7, (_asset(WHYPE, "WHYPE", "1", "10", ("p1",)),), "10"),
        )
        report = Report(
            "1.0", datetime(2026, 10, 8, 8, tzinfo=UTC), {}, (), (),
            Diagnostics((), (), ()), days,
        )
        output = render_html(report)
        self.assertIn("Базовые активы позиций по дням", output)
        for header in ("Дата UTC", "Актив", "Количество", "Оценка USD"):
            self.assertIn(f"<th>{header}</th>", output)
        self.assertLess(output.index("2026-10-08 · неполный"), output.index("2026-10-07"))
        self.assertIn("≥ 2", output)
        self.assertIn("≥ 20.00", output)
        self.assertIn("нет данных", output)
        self.assertIn("Итого", output)
        self.assertIn("WHYPE&lt;script&gt;", output)
        self.assertNotIn("WHYPE<script>", output)

    def test_marks_estimated_asset_usd_yellow(self) -> None:
        asset = _asset(
            WHYPE, "WHYPE", "1", "10", ("p1",),
            reasons=("historical_asset_usd_estimated:901s",),
        )
        report = Report(
            "1.0", datetime(2026, 10, 8, 8, tzinfo=UTC), {}, (), (),
            Diagnostics((), (), ()), (_day(7, (asset,), "10"),),
        )

        output = render_html(report)

        self.assertIn('<td class="estimated">≈ 10.00</td>', output)


if __name__ == "__main__":
    unittest.main()
