from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from .contracts import (
    AssetExposureAsset,
    AssetExposureDay,
    AssetExposurePoint,
    CapitalPoint,
)
from .prices import PriceQuote


def _latest_points(points: Iterable[AssetExposurePoint]) -> tuple[AssetExposurePoint, ...]:
    latest: dict[tuple[date, str], AssetExposurePoint] = {}
    for point in points:
        timestamp = point.timestamp.astimezone(timezone.utc)
        key = (timestamp.date(), point.position_id.lower())
        previous = latest.get(key)
        if previous is None or timestamp > previous.timestamp.astimezone(timezone.utc):
            latest[key] = point
    return tuple(sorted(latest.values(), key=lambda point: (point.timestamp, point.position_id.lower())))


def collect_asset_price_requests(
    points: Iterable[AssetExposurePoint],
    price_token_resolver: Callable[[str], str],
) -> tuple[tuple[str, datetime], ...]:
    requests = {
        (price_token_resolver(component.token_address).lower(), point.timestamp)
        for point in _latest_points(points)
        for component in point.components
    }
    return tuple(sorted(requests, key=lambda item: (item[1], item[0])))


def build_asset_exposure_days(
    points: Iterable[AssetExposurePoint],
    quotes: Mapping[tuple[str, int], PriceQuote],
    *,
    price_token_resolver: Callable[[str], str],
) -> tuple[AssetExposureDay, ...]:
    by_day: dict[date, list[AssetExposurePoint]] = defaultdict(list)
    for point in _latest_points(points):
        by_day[point.timestamp.astimezone(timezone.utc).date()].append(point)

    days: list[AssetExposureDay] = []
    for day, day_points in by_day.items():
        groups: dict[tuple[int, str], list[tuple[AssetExposurePoint, object]]] = defaultdict(list)
        day_reasons: set[str] = set()
        status = "complete"
        for point in day_points:
            if point.status != "complete":
                status = "partial"
            day_reasons.update(point.reasons)
            for component in point.components:
                groups[(point.chain_id, component.token_address.lower())].append((point, component))

        assets: list[AssetExposureAsset] = []
        for (chain_id, token_address), contributions in groups.items():
            first = contributions[0][1]
            if any(
                component.decimals != first.decimals
                or (
                    component.symbol is not None
                    and first.symbol is not None
                    and component.symbol != first.symbol
                )
                for _, component in contributions[1:]
            ):
                raise ValueError(f"asset_metadata_mismatch:{chain_id}:{token_address}")
            symbol = next(
                (component.symbol for _, component in contributions if component.symbol is not None),
                None,
            )
            raw_amount = sum(component.raw_amount for _, component in contributions)
            amount = Decimal(raw_amount) / (Decimal(10) ** first.decimals)
            qualifier = (
                "lower_bound"
                if any(component.amount_qualifier == "lower_bound" for _, component in contributions)
                else "exact"
            )
            reasons = {
                reason
                for _, component in contributions
                for reason in component.reasons
            }
            usd_value = Decimal(0)
            all_quotes = True
            for point, component in contributions:
                key = (
                    price_token_resolver(component.token_address).lower(),
                    int(point.timestamp.astimezone(timezone.utc).timestamp()),
                )
                quote = quotes.get(key)
                if quote is None:
                    all_quotes = False
                    reasons.add("historical_asset_usd_unavailable")
                    continue
                if quote.is_estimated:
                    estimate_reason = (
                        f"historical_asset_usd_estimated:{quote.distance_seconds}s"
                    )
                    reasons.add(estimate_reason)
                    day_reasons.add(estimate_reason)
                component_amount = Decimal(component.raw_amount) / (
                    Decimal(10) ** component.decimals
                )
                usd_value += component_amount * quote.price_usd
            if not all_quotes:
                price_usd = None
                valued_usd: Decimal | None = None
                day_reasons.add("historical_asset_usd_unavailable")
            else:
                valued_usd = usd_value
                price_usd = usd_value / amount if amount else Decimal(0)
            assets.append(
                AssetExposureAsset(
                    chain_id=chain_id,
                    token_address=token_address,
                    symbol=symbol,
                    decimals=first.decimals,
                    raw_amount=raw_amount,
                    amount=amount,
                    amount_qualifier=qualifier,
                    price_usd=price_usd,
                    usd_value=valued_usd,
                    source_position_ids=tuple(sorted({point.position_id for point, _ in contributions})),
                    reasons=tuple(sorted(reasons)),
                )
            )

        assets.sort(key=lambda asset: ((asset.symbol or "").lower(), asset.token_address))
        if assets and all(asset.usd_value is not None for asset in assets):
            total_usd = sum((asset.usd_value or Decimal(0) for asset in assets), Decimal(0))
            total_qualifier = (
                "lower_bound"
                if any(asset.amount_qualifier == "lower_bound" for asset in assets)
                else "exact"
            )
        elif assets:
            total_usd = None
            total_qualifier = None
        else:
            total_usd = None
            total_qualifier = None
        days.append(
            AssetExposureDay(
                day=day,
                status=status,
                snapshot_timestamp=max(point.timestamp for point in day_points),
                assets=tuple(assets),
                total_usd=total_usd,
                total_usd_qualifier=total_qualifier,
                reasons=tuple(sorted(day_reasons)),
            )
        )
    return tuple(sorted(days, key=lambda item: item.day, reverse=True))


def reconcile_asset_exposure(
    days: Iterable[AssetExposureDay],
    capital_points: Iterable[CapitalPoint],
) -> tuple[str, ...]:
    by_position: dict[str, list[CapitalPoint]] = defaultdict(list)
    for point in capital_points:
        by_position[point.position_id.lower()].append(point)
    for points in by_position.values():
        points.sort(key=lambda point: point.timestamp)

    warnings: list[str] = []
    for day in days:
        if (
            day.status != "complete"
            or day.total_usd is None
            or day.total_usd_qualifier != "exact"
        ):
            continue
        position_ids = {
            position_id.lower()
            for asset in day.assets
            for position_id in asset.source_position_ids
        }
        if not position_ids:
            continue
        selected: list[CapitalPoint] = []
        for position_id in sorted(position_ids):
            candidates = [
                point
                for point in by_position.get(position_id, ())
                if point.timestamp <= day.snapshot_timestamp
            ]
            if not candidates:
                selected = []
                break
            latest = candidates[-1]
            age = day.snapshot_timestamp - latest.timestamp
            if age.total_seconds() < 0 or age > timedelta(minutes=65):
                selected = []
                break
            selected.append(latest)
        if len(selected) != len(position_ids):
            continue
        capital_total = sum(
            (point.current_balance_usd for point in selected), Decimal(0)
        )
        difference = abs(day.total_usd - capital_total)
        relative_threshold = abs(capital_total) * Decimal("0.01")
        if difference > Decimal(1) and difference > relative_threshold:
            shown = format(difference.normalize(), "f")
            warnings.append(
                f"asset_exposure_value_mismatch:{day.day.isoformat()}:{shown}"
            )
    return tuple(warnings)
