from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .adapters.base import AdapterKey
from .adapters.hyperevm_nest import HyperEvmNestAdapter
from .cache import ReportCache
from .contracts import AssetExposurePoint, load_report_input
from .exposure_collection import collect_exposure_points, snapshot_boundaries
from .historical_state import HistoricalStateClient
from .rpc import JsonRpcClient


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect historical NEST base-asset exposure")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--history-root", type=Path)
    parser.add_argument("--cache-dir", default=".cache/vfat-position-report")
    parser.add_argument("--rpc", action="append", default=[])
    parser.add_argument("--now", help="UTC ISO timestamp for reproducible runs")
    parser.add_argument("--refresh", action="store_true")
    return parser.parse_args(argv)


def _parse_now(value: str | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("--now must include a timezone")
    return parsed.astimezone(timezone.utc)


def _timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _point_json(point: AssetExposurePoint) -> dict[str, Any]:
    return {
        "positionId": point.position_id,
        "chainId": point.chain_id,
        "timestamp": _timestamp(point.timestamp),
        "blockNumber": point.block_number,
        "blockHash": point.block_hash,
        "status": point.status,
        "components": [
            {
                "tokenAddress": component.token_address,
                "symbol": component.symbol,
                "decimals": component.decimals,
                "principalRawAmount": str(component.principal_raw_amount),
                "feeRawAmount": (
                    str(component.fee_raw_amount)
                    if component.fee_raw_amount is not None
                    else None
                ),
                "rawAmount": str(component.raw_amount),
                "amountQualifier": component.amount_qualifier,
                "reasons": list(component.reasons),
            }
            for component in point.components
        ],
        "reasons": list(point.reasons),
    }


def _audit(
    points: tuple[AssetExposurePoint, ...],
    boundaries: tuple[datetime, ...],
    endpoints: tuple[str, ...],
    data_through: datetime,
) -> dict[str, Any]:
    resolved = {
        (point.block_number, point.block_hash, point.timestamp)
        for point in points
    }
    unavailable: dict[str, set[str]] = {}
    for point in points:
        if point.reasons:
            unavailable.setdefault(point.position_id, set()).update(point.reasons)
    return {
        "collectedAt": _timestamp(data_through),
        "dataThrough": _timestamp(data_through),
        "rpcEndpoints": list(endpoints),
        "requestedBoundaries": [_timestamp(value) for value in boundaries],
        "resolvedBlocks": [
            {"number": number, "hash": block_hash, "timestamp": _timestamp(timestamp)}
            for number, block_hash, timestamp in sorted(resolved)
        ],
        "successfulPositionIds": sorted({
            point.position_id for point in points if point.components
        }),
        "unavailableReasons": {
            position_id: sorted(reasons)
            for position_id, reasons in sorted(unavailable.items())
        },
        "pointCount": len(points),
    }


def run(arguments: argparse.Namespace) -> int:
    now = _parse_now(arguments.now)
    input_path = Path(arguments.input)
    output_path = Path(arguments.output)
    report_input = load_report_input(
        input_path, now=now, history_root=arguments.history_root
    )
    adapter = HyperEvmNestAdapter()
    endpoints = tuple(arguments.rpc) or adapter.default_rpc_endpoints
    cache = ReportCache(
        Path(arguments.cache_dir), 999, report_input.wallet,
        adapter_key=AdapterKey(999, "nest"),
    )
    state = HistoricalStateClient(JsonRpcClient(endpoints), cache)
    points = collect_exposure_points(
        report_input, state, data_through=now, refresh=arguments.refresh
    )

    payload = json.loads(input_path.read_text(encoding="utf-8"))
    payload["assetExposurePoints"] = [_point_json(point) for point in points]
    source = payload.get("source")
    source = dict(source) if isinstance(source, dict) else {}
    effective_through = min(now, report_input.end.astimezone(timezone.utc))
    source["assetExposureAudit"] = _audit(
        points,
        snapshot_boundaries(report_input, effective_through),
        endpoints,
        effective_through,
    )
    payload["source"] = source

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    temporary.replace(output_path)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    return run(parse_args(argv))
