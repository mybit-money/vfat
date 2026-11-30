from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping

from . import INPUT_SCHEMA_VERSION, REPORT_SCHEMA_VERSION


DEFAULT_WALLET = "0x330d2a845d2df4e329034d72719c7c53f9c1f87a"
DEFAULT_CHAIN_ID = 999
DEFAULT_PROTOCOL = "nest"
EVM_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")
TX_HASH = re.compile(r"^0x[0-9a-fA-F]{64}$")
ACTIVITY_AUDIT_KEY = re.compile(r"^(\d+):(0x[0-9a-fA-F]{64})$")


@dataclass(frozen=True)
class PositionInput:
    position_id: str
    chain_id: int
    protocol: str
    position_type: str
    sickle_address: str
    token_id: str | None = None
    nft_manager_address: str | None = None
    active_from: datetime | None = None
    active_to: datetime | None = None
    metadata: Mapping[str, Any] | None = None
    position_root_token_id: str | None = None


@dataclass(frozen=True)
class ActivityInput:
    chain_id: int
    transaction_hash: str
    timestamp: datetime
    action_type: str
    source_position_ids: tuple[str, ...] = ()
    recipient_position_id: str | None = None
    is_automation: bool = False
    automation_payment_method: str | None = None


@dataclass(frozen=True)
class CapitalPoint:
    position_id: str
    timestamp: datetime
    current_balance_usd: Decimal
    total_pnl_usd: Decimal | None = None


@dataclass(frozen=True)
class TokenAmount:
    token_address: str
    symbol: str | None
    decimals: int
    raw_amount: int

    @property
    def amount(self) -> Decimal:
        return Decimal(self.raw_amount) / (Decimal(10) ** self.decimals)


@dataclass(frozen=True)
class AssetExposureComponent:
    token_address: str
    symbol: str | None
    decimals: int
    principal_raw_amount: int
    fee_raw_amount: int | None
    raw_amount: int
    amount_qualifier: str
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class AssetExposurePoint:
    position_id: str
    chain_id: int
    timestamp: datetime
    block_number: int
    block_hash: str
    status: str
    components: tuple[AssetExposureComponent, ...]
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class AssetExposureAsset:
    chain_id: int
    token_address: str
    symbol: str | None
    decimals: int
    raw_amount: int
    amount: Decimal
    amount_qualifier: str
    price_usd: Decimal | None
    usd_value: Decimal | None
    source_position_ids: tuple[str, ...]
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class AssetExposureDay:
    day: date
    status: str
    snapshot_timestamp: datetime
    assets: tuple[AssetExposureAsset, ...]
    total_usd: Decimal | None
    total_usd_qualifier: str | None
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Valuation:
    usd: Decimal | None
    source: str | None = None
    reason: str | None = None
    is_estimated: bool = field(default=False, metadata={"serialize": False})
    estimate_reason: str | None = field(default=None, metadata={"serialize": False})
    # Internal adapter contract: prices cannot complete missing amount evidence.
    # Keep schema 1.0's public USD/source/reason representation unchanged.
    evidence_complete: bool = field(default=True, metadata={"serialize": False})


@dataclass(frozen=True)
class NormalizedTransaction:
    chain_id: int
    transaction_hash: str
    timestamp: datetime
    action_type: str
    source_position_ids: tuple[str, ...] = ()
    recipient_position_ids: tuple[str, ...] = ()
    automation_payment_method: str | None = None
    gross_claims: tuple[TokenAmount, ...] = ()
    automation_fees: tuple[TokenAmount, ...] = ()
    lp_additions: tuple[TokenAmount, ...] = ()
    gross_claim_usd: Valuation = Valuation(None, reason="unavailable")
    automation_fee_usd: Valuation = Valuation(None, reason="unavailable")
    net_compound_usd: Valuation = Valuation(None, reason="unavailable")
    gas_account_debit_usd: Valuation = Valuation(Decimal(0), source="none")
    network_gas_native: Decimal | None = None
    network_gas_payer: str | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class DailyAggregate:
    day: date
    status: str
    average_capital_usd: Decimal | None
    capital_coverage: Decimal
    gross_claim_usd: Decimal | None
    net_compound_usd: Decimal | None
    automation_fee_usd: Decimal | None
    gas_account_debit_usd: Decimal | None
    realized_apr_percent: Decimal | None
    claim_transaction_count: int
    cumulative_pnl_usd: Decimal | None = None
    daily_pnl_usd: Decimal | None = None
    position_value_usd: Decimal | None = None
    daily_position_value_change_usd: Decimal | None = None
    net_claim_usd: Decimal | None = None
    gross_claim_usd_is_estimated: bool = field(default=False, metadata={"serialize": False})
    net_compound_usd_is_estimated: bool = field(default=False, metadata={"serialize": False})
    automation_fee_usd_is_estimated: bool = field(default=False, metadata={"serialize": False})
    gas_account_debit_usd_is_estimated: bool = field(default=False, metadata={"serialize": False})
    net_claim_usd_is_estimated: bool = field(default=False, metadata={"serialize": False})
    realized_apr_is_estimated: bool = field(default=False, metadata={"serialize": False})
    pnl_is_estimated: bool = False
    cumulative_pnl_is_estimated: bool = False
    daily_pnl_is_estimated: bool = False
    position_value_is_estimated: bool = False
    daily_position_value_change_is_estimated: bool = False
    reward_amounts: tuple[TokenAmount, ...] = ()
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Diagnostics:
    warnings: tuple[str, ...]
    reasons: tuple[str, ...]
    rpc_endpoints: tuple[str, ...]


@dataclass(frozen=True)
class Report:
    schema_version: str
    generated_at: datetime
    input_summary: Mapping[str, Any]
    days: tuple[DailyAggregate, ...]
    transactions: tuple[NormalizedTransaction, ...]
    diagnostics: Diagnostics
    asset_exposure_days: tuple[AssetExposureDay, ...] = ()


@dataclass(frozen=True)
class ReportInput:
    schema_version: str
    wallet: str
    start: datetime
    end: datetime
    chain_ids: tuple[int, ...]
    protocols: tuple[str, ...]
    reward_tokens: tuple[str, ...]
    positions: tuple[PositionInput, ...]
    activities: tuple[ActivityInput, ...]
    capital_points: tuple[CapitalPoint, ...]
    source: Mapping[str, Any]
    asset_exposure_points: tuple[AssetExposurePoint, ...] = ()


def _address(value: Any, field: str, *, optional: bool = False) -> str | None:
    if optional and value is None:
        return None
    if not isinstance(value, str) or not EVM_ADDRESS.fullmatch(value):
        raise ValueError(f"{field} must be a 20-byte EVM address")
    return value.lower()


def _timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO 8601 timestamp with a timezone")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO 8601 timestamp with a timezone") from error
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone and use UTC")
    if parsed.utcoffset() != timedelta(0):
        raise ValueError(f"{field} must use UTC")
    return parsed.astimezone(timezone.utc)


def _raw_integer(value: Any, field: str, *, optional: bool = False) -> int | None:
    if optional and value is None:
        return None
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        raise ValueError(f"{field} must be a non-negative decimal integer string")
    return int(value)


def _default_window(now: datetime) -> tuple[datetime, datetime]:
    if now.tzinfo is None:
        raise ValueError("now must include a timezone")
    now_utc = now.astimezone(timezone.utc)
    start_day = now_utc.date() - timedelta(days=6)
    return datetime.combine(start_day, time.min, tzinfo=timezone.utc), now_utc


def load_report_input(
    path: Path,
    now: datetime | None = None,
    history_root: Path | None = None,
) -> ReportInput:
    payload = json.loads(path.read_text(encoding="utf-8"))
    _validate_activity_audit(payload, str(path))
    if history_root is not None:
        payload = _merge_history_payloads(path, payload, history_root)
    schema_version = str(payload.get("schemaVersion", ""))
    if schema_version != INPUT_SCHEMA_VERSION:
        raise ValueError(
            f"schemaVersion must be {INPUT_SCHEMA_VERSION}, got {schema_version or 'missing'}"
        )

    effective_now = now or datetime.now(timezone.utc)
    default_start, default_end = _default_window(effective_now)
    period = payload.get("period") or {}
    start = _timestamp(period["from"], "period.from") if "from" in period else default_start
    end = _timestamp(period["to"], "period.to") if "to" in period else default_end
    if start >= end:
        raise ValueError("period.from must be earlier than period.to")

    wallet = _address(payload.get("wallet", DEFAULT_WALLET), "wallet")
    filters = payload.get("filters") or {}
    chain_ids = tuple(int(value) for value in filters.get("chainIds", [DEFAULT_CHAIN_ID]))
    protocols = tuple(str(value).lower() for value in filters.get("protocols", [DEFAULT_PROTOCOL]))
    reward_tokens = tuple(
        _address(value, f"filters.rewardTokens[{index}]") or ""
        for index, value in enumerate(filters.get("rewardTokens", []))
    )

    positions: list[PositionInput] = []
    for index, item in enumerate(payload.get("positions", [])):
        root_token_id = item.get("positionRootTokenId")
        if root_token_id is not None and not isinstance(root_token_id, str):
            raise ValueError(f"positions[{index}].positionRootTokenId must be a string or null")
        active_from = (
            _timestamp(item["activeFrom"], f"positions[{index}].activeFrom")
            if item.get("activeFrom")
            else None
        )
        active_to = (
            _timestamp(item["activeTo"], f"positions[{index}].activeTo")
            if item.get("activeTo")
            else None
        )
        positions.append(
            PositionInput(
                position_id=str(item["positionId"]),
                chain_id=int(item["chainId"]),
                protocol=str(item["protocol"]).lower(),
                position_type=str(item["positionType"]).lower(),
                sickle_address=_address(
                    item.get("sickleAddress"), f"positions[{index}].sickleAddress"
                )
                or "",
                token_id=str(item["tokenId"]) if item.get("tokenId") is not None else None,
                nft_manager_address=_address(
                    item.get("nftManagerAddress"),
                    f"positions[{index}].nftManagerAddress",
                    optional=True,
                ),
                active_from=active_from,
                active_to=active_to,
                metadata=item.get("metadata"),
                position_root_token_id=root_token_id,
            )
        )

    activities: list[ActivityInput] = []
    for index, item in enumerate(payload.get("activities", [])):
        tx_hash = str(item.get("transactionHash", "")).lower()
        if not TX_HASH.fullmatch(tx_hash):
            raise ValueError(f"activities[{index}].transactionHash must be a 32-byte hash")
        activities.append(
            ActivityInput(
                chain_id=int(item["chainId"]),
                transaction_hash=tx_hash,
                timestamp=_timestamp(item["timestamp"], f"activities[{index}].timestamp"),
                action_type=str(item["actionType"]),
                source_position_ids=tuple(str(value) for value in item.get("sourcePositionIds", [])),
                recipient_position_id=(
                    str(item["recipientPositionId"])
                    if item.get("recipientPositionId") is not None
                    else None
                ),
                is_automation=bool(item.get("isAutomation", False)),
                automation_payment_method=item.get("automationPaymentMethod"),
            )
        )

    capital_points = tuple(
        CapitalPoint(
            position_id=str(item["positionId"]),
            timestamp=_timestamp(item["timestamp"], f"capitalPoints[{index}].timestamp"),
            current_balance_usd=Decimal(str(item["currentBalanceUsd"])),
            total_pnl_usd=(
                Decimal(str(item["totalPnlUsd"]))
                if item.get("totalPnlUsd") is not None
                else None
            ),
        )
        for index, item in enumerate(payload.get("capitalPoints", []))
    )

    asset_exposure_points: list[AssetExposurePoint] = []
    token_metadata: dict[tuple[int, str], tuple[int, str | None]] = {}
    for point_index, item in enumerate(payload.get("assetExposurePoints", [])):
        prefix = f"assetExposurePoints[{point_index}]"
        block_hash = str(item.get("blockHash", "")).lower()
        if not TX_HASH.fullmatch(block_hash):
            raise ValueError(f"{prefix}.blockHash must be a 32-byte hash")
        block_number = item.get("blockNumber")
        if not isinstance(block_number, int) or isinstance(block_number, bool) or block_number < 0:
            raise ValueError(f"{prefix}.blockNumber must be a non-negative integer")
        status = str(item.get("status", ""))
        if status not in {"complete", "partial"}:
            raise ValueError(f"{prefix}.status must be complete or partial")

        components: list[AssetExposureComponent] = []
        for component_index, component in enumerate(item.get("components", [])):
            component_prefix = f"{prefix}.components[{component_index}]"
            token_address = _address(
                component.get("tokenAddress"), f"{component_prefix}.tokenAddress"
            ) or ""
            symbol_value = component.get("symbol")
            if symbol_value is not None and not isinstance(symbol_value, str):
                raise ValueError(f"{component_prefix}.symbol must be a string or null")
            symbol = symbol_value if symbol_value else None
            decimals = component.get("decimals")
            if (
                not isinstance(decimals, int)
                or isinstance(decimals, bool)
                or decimals < 0
                or decimals > 255
            ):
                raise ValueError(f"{component_prefix}.decimals must be an integer from 0 to 255")
            principal = _raw_integer(
                component.get("principalRawAmount"),
                f"{component_prefix}.principalRawAmount",
            )
            fee = _raw_integer(
                component.get("feeRawAmount"),
                f"{component_prefix}.feeRawAmount",
                optional=True,
            )
            raw = _raw_integer(component.get("rawAmount"), f"{component_prefix}.rawAmount")
            qualifier = str(component.get("amountQualifier", ""))
            if qualifier not in {"exact", "lower_bound"}:
                raise ValueError(
                    f"{component_prefix}.amountQualifier must be exact or lower_bound"
                )
            if qualifier == "exact" and fee is None:
                raise ValueError(f"{component_prefix}: exact component requires feeRawAmount")
            if raw != principal + (fee or 0):
                raise ValueError(
                    f"{component_prefix}.rawAmount must equal principalRawAmount plus feeRawAmount"
                )
            if status == "complete" and qualifier != "exact":
                raise ValueError(f"{prefix}: complete point cannot contain a lower_bound component")

            metadata_key = (int(item["chainId"]), token_address)
            previous = token_metadata.get(metadata_key)
            if previous is not None and (
                previous[0] != decimals
                or (previous[1] is not None and symbol is not None and previous[1] != symbol)
            ):
                raise ValueError(
                    f"asset_metadata_mismatch:{metadata_key[0]}:{metadata_key[1]}"
                )
            if previous is None or (previous[1] is None and symbol is not None):
                token_metadata[metadata_key] = (decimals, symbol)

            components.append(
                AssetExposureComponent(
                    token_address=token_address,
                    symbol=symbol,
                    decimals=decimals,
                    principal_raw_amount=principal,
                    fee_raw_amount=fee,
                    raw_amount=raw,
                    amount_qualifier=qualifier,
                    reasons=tuple(str(reason) for reason in component.get("reasons", [])),
                )
            )

        asset_exposure_points.append(
            AssetExposurePoint(
                position_id=str(item["positionId"]),
                chain_id=int(item["chainId"]),
                timestamp=_timestamp(item["timestamp"], f"{prefix}.timestamp"),
                block_number=block_number,
                block_hash=block_hash,
                status=status,
                components=tuple(components),
                reasons=tuple(str(reason) for reason in item.get("reasons", [])),
            )
        )

    return ReportInput(
        schema_version=schema_version,
        wallet=wallet or "",
        start=start,
        end=end,
        chain_ids=chain_ids,
        protocols=protocols,
        reward_tokens=reward_tokens,
        positions=tuple(positions),
        activities=tuple(activities),
        capital_points=capital_points,
        source=payload.get("source") or {},
        asset_exposure_points=tuple(asset_exposure_points),
    )


def _validate_activity_audit(payload: Mapping[str, Any], label: str) -> None:
    source = payload.get("source")
    if not isinstance(source, Mapping):
        return
    audit = source.get("activityAudit")
    if audit is None:
        return
    if not isinstance(audit, Mapping):
        raise ValueError(f"{label}: source.activityAudit must be an object")

    raw_expected = audit.get("expectedTransactionKeys")
    if not isinstance(raw_expected, list):
        raise ValueError(
            f"{label}: source.activityAudit.expectedTransactionKeys must be an array"
        )

    expected: set[str] = set()
    for raw_key in raw_expected:
        key = str(raw_key)
        match = ACTIVITY_AUDIT_KEY.fullmatch(key)
        if match is None:
            raise ValueError(f"{label}: invalid activity audit transaction key: {key}")
        normalized = f"{int(match.group(1))}:{match.group(2).lower()}"
        if normalized in expected:
            raise ValueError(f"{label}: duplicate activity audit transaction key: {normalized}")
        expected.add(normalized)

    actual: set[str] = set()
    for activity in payload.get("activities", []):
        if not isinstance(activity, Mapping):
            continue
        try:
            chain_id = int(activity["chainId"])
            transaction_hash = str(activity["transactionHash"]).lower()
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{label}: invalid activity while validating audit") from exc
        actual.add(f"{chain_id}:{transaction_hash}")

    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    if missing or unexpected:
        missing_text = ",".join(missing[:10]) or "none"
        unexpected_text = ",".join(unexpected[:10]) or "none"
        raise ValueError(
            f"{label}: activity_audit_mismatch:missing={missing_text};"
            f"unexpected={unexpected_text}"
        )


def _history_identity(payload: Mapping[str, Any]) -> tuple[Any, ...]:
    filters = payload.get("filters") or {}
    position_adapter_identities = []
    for position in payload.get("positions", []):
        metadata = position.get("metadata")
        metadata = metadata if isinstance(metadata, Mapping) else {}
        identity = (
            position.get("positionRootTokenId"),
            metadata.get("protocolType"),
            metadata.get("poolId"),
            metadata.get("poolManagerAddress"),
        )
        if any(value is not None for value in identity):
            position_adapter_identities.append((str(position.get("positionId", "")).lower(), *identity))
    return (
        str(payload.get("schemaVersion", "")),
        str(payload.get("wallet", DEFAULT_WALLET)).lower(),
        tuple(sorted(int(value) for value in filters.get("chainIds", [DEFAULT_CHAIN_ID]))),
        tuple(sorted(str(value).lower() for value in filters.get("protocols", [DEFAULT_PROTOCOL]))),
        tuple(sorted(str(value).lower() for value in filters.get("rewardTokens", []))),
        tuple(sorted(position_adapter_identities)),
    )


def _activity_raw_counts(payload: Mapping[str, Any]) -> dict[str, int]:
    source = payload.get("source")
    if not isinstance(source, Mapping):
        return {}
    audit = source.get("activityAudit")
    if not isinstance(audit, Mapping):
        return {}
    fetches = audit.get("positionFetches")
    if not isinstance(fetches, list):
        return {}

    counts: dict[str, int] = {}
    for fetch in fetches:
        if not isinstance(fetch, Mapping):
            continue
        position_id = fetch.get("positionId")
        raw_count = fetch.get("rawCount")
        if (
            not isinstance(position_id, str)
            or not isinstance(raw_count, int)
            or isinstance(raw_count, bool)
            or raw_count < 0
        ):
            continue
        key = position_id.lower()
        counts[key] = max(counts.get(key, 0), raw_count)
    return counts


def _validate_activity_history_monotonicity(
    primary: Mapping[str, Any],
    history: list[Mapping[str, Any]],
) -> None:
    current_counts = _activity_raw_counts(primary)
    previous_counts: dict[str, int] = {}
    for candidate in history:
        for position_id, raw_count in _activity_raw_counts(candidate).items():
            previous_counts[position_id] = max(
                previous_counts.get(position_id, 0), raw_count
            )

    for position_id, current_count in current_counts.items():
        previous_count = previous_counts.get(position_id)
        if previous_count is not None and current_count < previous_count:
            raise ValueError(
                "activity_history_regressed:"
                f"position={position_id};previous={previous_count};current={current_count}"
            )


def _merge_history_payloads(
    primary_path: Path,
    primary: dict[str, Any],
    history_root: Path,
) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    primary_resolved = primary_path.resolve()
    primary_identity = _history_identity(primary)
    for candidate_path in sorted(history_root.rglob("input.json")):
        if candidate_path.resolve() == primary_resolved:
            continue
        candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
        if _history_identity(candidate) != primary_identity:
            continue
        _validate_activity_audit(candidate, str(candidate_path))
        candidates.append(candidate)
    _validate_activity_history_monotonicity(primary, candidates)
    candidates.append(primary)

    merged = dict(primary)
    starts = [
        item.get("period", {}).get("from")
        for item in candidates
        if item.get("period", {}).get("from")
    ]
    merged["period"] = dict(primary.get("period") or {})
    if starts:
        merged["period"]["from"] = min(starts)

    positions: dict[str, dict[str, Any]] = {}
    activities: dict[tuple[int, str], dict[str, Any]] = {}
    capital_points: dict[tuple[str, str], dict[str, Any]] = {}
    asset_exposure_points: dict[tuple[str, str], dict[str, Any]] = {}
    for item in candidates:
        for position in item.get("positions", []):
            positions[str(position["positionId"]).lower()] = position
        for activity in item.get("activities", []):
            key = (
                int(activity["chainId"]),
                str(activity["transactionHash"]).lower(),
            )
            previous = activities.get(key)
            if previous is not None:
                activity = dict(activity)
                activity["sourcePositionIds"] = sorted(
                    set(previous.get("sourcePositionIds", []))
                    | set(activity.get("sourcePositionIds", []))
                )
            activities[key] = activity
        for point in item.get("capitalPoints", []):
            key = (str(point["positionId"]).lower(), str(point["timestamp"]))
            capital_points[key] = point
        for point in item.get("assetExposurePoints", []):
            key = (str(point["positionId"]).lower(), str(point["timestamp"]))
            asset_exposure_points[key] = point

    merged["positions"] = list(positions.values())
    merged["activities"] = sorted(
        activities.values(), key=lambda item: str(item["timestamp"])
    )
    merged["capitalPoints"] = sorted(
        capital_points.values(),
        key=lambda item: (str(item["timestamp"]), str(item["positionId"])),
    )
    merged["assetExposurePoints"] = sorted(
        asset_exposure_points.values(),
        key=lambda item: (str(item["timestamp"]), str(item["positionId"])),
    )
    return merged


def _json_value(value: Any) -> Any:
    if is_dataclass(value):
        return {
            item.name: _json_value(getattr(value, item.name))
            for item in fields(value) if item.metadata.get("serialize", True)
        }
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def report_to_dict(report: Report) -> dict[str, Any]:
    value = _json_value(report)
    asset_exposure_days = value.pop("asset_exposure_days", [])
    value["schemaVersion"] = value.pop("schema_version")
    value["generatedAt"] = value.pop("generated_at")
    value["inputSummary"] = value.pop("input_summary")
    if asset_exposure_days:
        value["assetExposureDays"] = asset_exposure_days
    return value


def write_report_json(report: Report, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(
        report_to_dict(report), ensure_ascii=False, indent=2, sort_keys=True
    ) + "\n"
    path.write_text(content, encoding="utf-8", newline="\n")
