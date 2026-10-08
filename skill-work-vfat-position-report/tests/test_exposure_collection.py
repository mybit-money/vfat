from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from vfat_report.contracts import (
    AssetExposurePoint,
    PositionInput,
    ReportInput,
)
from vfat_report.exposure_collection import collect_exposure_points, snapshot_boundaries
from vfat_report.historical_state import BlockRef


UTC = timezone.utc
MANAGER = "0xeaf58788a405f3253814b4559391a22be8616250"


def _time(day: int, hour: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, tzinfo=UTC)


def _position(token: str, *, active_from: datetime | None = None, active_to: datetime | None = None) -> PositionInput:
    return PositionInput(
        f"{MANAGER}:{token}", 999, "nest", "nft",
        "0x05a34ca31a38c136b8489d4147112cfc4a92a155", token, MANAGER,
        active_from, active_to,
        {"protocolType": "nest", "poolAddress": "0x" + "11" * 20, "underlying": []},
        f"{MANAGER}:{token}",
    )


def _input(*positions: PositionInput, protocol: str = "nest") -> ReportInput:
    return ReportInput(
        "1.0", "0x330d2a845d2df4e329034d72719c7c53f9c1f87a",
        _time(5, 12), _time(8, 12), (999,), (protocol,), (), positions, (), (), {}, (),
    )


class FakeHistoricalState:
    def __init__(self) -> None:
        self.resolve_calls: list[tuple[datetime, bool]] = []

    def resolve_block_at_or_before(self, target: datetime, *, refresh: bool = False) -> BlockRef:
        self.resolve_calls.append((target, refresh))
        return BlockRef(
            100 + len(self.resolve_calls), "0x" + f"{len(self.resolve_calls):064x}", target
        )


class BoundaryTests(unittest.TestCase):
    def test_completed_days_and_current_partial_day_use_merged_start(self) -> None:
        actual = snapshot_boundaries(_input(_position("1")), _time(8, 8))
        self.assertEqual(
            actual,
            (
                datetime(2026, 10, 5, 23, 59, 59, 999999, tzinfo=UTC),
                datetime(2026, 10, 6, 23, 59, 59, 999999, tzinfo=UTC),
                datetime(2026, 10, 7, 23, 59, 59, 999999, tzinfo=UTC),
                _time(8, 8),
            ),
        )

    def test_boundary_at_exclusive_midnight_does_not_add_empty_day(self) -> None:
        report_input = _input(_position("1"))
        self.assertEqual(snapshot_boundaries(report_input, _time(8)), (
            datetime(2026, 10, 5, 23, 59, 59, 999999, tzinfo=UTC),
            datetime(2026, 10, 6, 23, 59, 59, 999999, tzinfo=UTC),
            datetime(2026, 10, 7, 23, 59, 59, 999999, tzinfo=UTC),
        ))


class CollectionTests(unittest.TestCase):
    def test_collects_one_point_per_active_position_and_orders_deterministically(self) -> None:
        state = FakeHistoricalState()
        report_input = _input(
            _position("2", active_from=_time(7)),
            _position("1", active_to=_time(7)),
        )

        def snapshot(position, token_id, block, _state):
            return AssetExposurePoint(
                position.position_id, 999, block.timestamp, block.number, block.block_hash,
                "complete", (),
            )

        with patch("vfat_report.exposure_collection.snapshot_nest_position", side_effect=snapshot):
            points = collect_exposure_points(report_input, state, data_through=_time(8, 8))

        self.assertEqual(
            [(point.timestamp.date().isoformat(), point.position_id.rsplit(":", 1)[1]) for point in points],
            [("2026-10-05", "1"), ("2026-10-06", "1"), ("2026-10-07", "2"), ("2026-10-08", "2")],
        )
        self.assertEqual([refresh for _, refresh in state.resolve_calls], [False] * 4)

    def test_refresh_applies_only_to_partial_day(self) -> None:
        state = FakeHistoricalState()
        with patch("vfat_report.exposure_collection.snapshot_nest_position") as snapshot:
            snapshot.side_effect = lambda position, token_id, block, _state: AssetExposurePoint(
                position.position_id, 999, block.timestamp, block.number, block.block_hash,
                "complete", (),
            )
            collect_exposure_points(_input(_position("1")), state, data_through=_time(8, 8), refresh=True)
        self.assertEqual([refresh for _, refresh in state.resolve_calls], [False, False, False, True])

    def test_position_failure_becomes_partial_point(self) -> None:
        state = FakeHistoricalState()
        with patch(
            "vfat_report.exposure_collection.snapshot_nest_position",
            side_effect=RuntimeError("archive unavailable"),
        ):
            points = collect_exposure_points(
                _input(_position("1", active_from=_time(8))), state, data_through=_time(8, 8)
            )
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0].status, "partial")
        self.assertIn("position_snapshot_unavailable", points[0].reasons)
        self.assertIn("current_day_partial", points[0].reasons)

    def test_unsupported_adapter_collects_no_points(self) -> None:
        state = FakeHistoricalState()
        self.assertEqual(
            collect_exposure_points(_input(_position("1"), protocol="other"), state, data_through=_time(8, 8)),
            (),
        )
        self.assertEqual(state.resolve_calls, [])


if __name__ == "__main__":
    unittest.main()
