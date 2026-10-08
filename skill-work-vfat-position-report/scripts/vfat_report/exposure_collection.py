from __future__ import annotations

from dataclasses import replace
from datetime import datetime, time, timedelta, timezone

from .adapters.hyperevm_nest_exposure import (
    resolve_token_id_at,
    snapshot_nest_position,
)
from .contracts import AssetExposurePoint, PositionInput, ReportInput
from .historical_state import HistoricalStateClient


def snapshot_boundaries(
    report_input: ReportInput, data_through: datetime
) -> tuple[datetime, ...]:
    if data_through.tzinfo is None:
        raise ValueError("data_through must include a timezone")
    data_through = data_through.astimezone(timezone.utc)
    start = report_input.start.astimezone(timezone.utc)
    end = min(report_input.end.astimezone(timezone.utc), data_through)
    if end <= start:
        return ()

    boundaries: list[datetime] = []
    day = start.date()
    while datetime.combine(day, time.min, tzinfo=timezone.utc) < end:
        next_midnight = datetime.combine(
            day + timedelta(days=1), time.min, tzinfo=timezone.utc
        )
        if end >= next_midnight:
            boundary = next_midnight - timedelta(microseconds=1)
        else:
            boundary = end
        if boundary >= start:
            boundaries.append(boundary)
        day += timedelta(days=1)
    return tuple(boundaries)


def _active_at(position: PositionInput, timestamp: datetime) -> bool:
    return (
        (position.active_from is None or position.active_from <= timestamp)
        and (position.active_to is None or timestamp < position.active_to)
    )


def collect_exposure_points(
    report_input: ReportInput,
    state: HistoricalStateClient,
    *,
    data_through: datetime,
    refresh: bool = False,
) -> tuple[AssetExposurePoint, ...]:
    if (
        tuple(report_input.chain_ids) != (999,)
        or tuple(protocol.lower() for protocol in report_input.protocols) != ("nest",)
    ):
        return ()
    if data_through.tzinfo is None:
        raise ValueError("data_through must include a timezone")
    data_through = min(
        data_through.astimezone(timezone.utc), report_input.end.astimezone(timezone.utc)
    )
    boundaries = snapshot_boundaries(report_input, data_through)
    points: list[AssetExposurePoint] = []
    for boundary in boundaries:
        positions = sorted(
            (position for position in report_input.positions if _active_at(position, boundary)),
            key=lambda position: position.position_id.lower(),
        )
        if not positions:
            continue
        next_midnight = datetime.combine(
            boundary.date() + timedelta(days=1), time.min, tzinfo=timezone.utc
        )
        partial_day = boundary == data_through and boundary < next_midnight
        block = state.resolve_block_at_or_before(
            boundary, refresh=bool(refresh and partial_day)
        )
        for position in positions:
            token_id = resolve_token_id_at(position, report_input.activities, boundary)
            if token_id is None:
                points.append(
                    AssetExposurePoint(
                        position.position_id, position.chain_id, block.timestamp,
                        block.number, block.block_hash, "partial", (),
                        ("position_token_id_unavailable",),
                    )
                )
                continue
            try:
                point = snapshot_nest_position(position, token_id, block, state)
            except (RuntimeError, ValueError, OSError):
                point = AssetExposurePoint(
                    position.position_id, position.chain_id, block.timestamp,
                    block.number, block.block_hash, "partial", (),
                    ("position_snapshot_unavailable",),
                )
            if partial_day:
                point = replace(
                    point,
                    status="partial",
                    reasons=tuple(dict.fromkeys((*point.reasons, "current_day_partial"))),
                )
            points.append(point)
    return tuple(sorted(points, key=lambda point: (point.timestamp, point.position_id.lower())))
