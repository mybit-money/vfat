from __future__ import annotations

from argparse import Namespace
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable

from .adapters.base import AdapterResolutionError, unavailable_transaction
from .adapters.registry import get_report_adapter, resolve_adapter_key
from .aggregate import CLAIM_ACTIONS, build_report
from .asset_exposure import (
    build_asset_exposure_days,
    collect_asset_price_requests,
    reconcile_asset_exposure,
)
from .cache import ReportCache
from .capital import aggregate_daily_capital
from .contracts import (
    ActivityInput,
    Diagnostics,
    NormalizedTransaction,
    PositionInput,
    Report,
    load_report_input,
    write_report_json,
)
from .events import (
    ChainProfile,
    merge_position_activity,
)
from .html_report import render_html
from .prices import DefiLlamaPriceClient, collect_price_requests, value_transaction
from .rpc import JsonRpcClient


DEFAULT_RPCS = ("https://rpc.hyperliquid.xyz/evm", "https://rpc.hypurrscan.io")


def run(arguments: Namespace) -> int:
    explicit_now = _parse_now(arguments.now) if arguments.now else None
    report_input = load_report_input(
        Path(arguments.input),
        now=explicit_now,
        history_root=arguments.history_root,
    )
    key = resolve_adapter_key(
        report_input.positions, report_input.protocols,
        getattr(arguments, "adapter", None),
    )
    adapter = get_report_adapter(key)
    if adapter is not None and not all(
        adapter.supports_position(position) for position in report_input.positions
    ):
        raise AdapterResolutionError("adapter_position_unsupported")
    activities = merge_position_activity(report_input.activities)
    if any(activity.chain_id != key.chain_id for activity in activities):
        raise AdapterResolutionError("activity_chain_mismatch")
    transactions = []
    warnings: list[str] = []
    priceable_indices: list[int] = []
    rpc_endpoints: tuple[str, ...] = ()
    cache = None
    exposure_quotes = {}
    if adapter is None:
        transactions = [
            unavailable_transaction(activity, "chain_protocol_unsupported")
            for activity in activities
        ]
    else:
        profile = adapter.profile_for_positions(report_input.positions)
        cache = ReportCache(
            Path(arguments.cache_dir), profile.chain_id, report_input.wallet,
            adapter_key=key,
        )
        rpc_endpoints = tuple(arguments.rpc) or adapter.default_rpc_endpoints
        client = JsonRpcClient(rpc_endpoints) if activities else None
        for activity in activities:
            if arguments.refresh or cache.receipt_needs_fetch(activity.transaction_hash):
                receipt = client.get_receipt(activity.transaction_hash) if client else None
                cache.put_receipt(activity.transaction_hash, receipt)
            receipt = cache.get_receipt(activity.transaction_hash)
            if receipt is None:
                warnings.append(f"receipt_unavailable:{activity.transaction_hash}")
                transactions.append(unavailable_transaction(activity, "receipt_unavailable"))
                continue
            try:
                prepare = getattr(adapter, "prepare_receipt", None)
                if callable(prepare):
                    receipt = prepare(activity, receipt, cache, client)
                decoded = adapter.decode_receipt(
                    activity, receipt, report_input.positions
                )
            except ValueError as error:
                reason = str(error)
                warnings.append(f"decode_unavailable:{activity.transaction_hash}:{reason}")
                transactions.append(unavailable_transaction(activity, reason))
                continue
            priceable_indices.append(len(transactions))
            transactions.append(decoded)

    exposure_price_requests = (
        collect_asset_price_requests(
            report_input.asset_exposure_points,
            adapter.normalize_price_token,
        )
        if adapter is not None
        else ()
    )
    if (priceable_indices or exposure_price_requests) and not arguments.no_prices:
        price_client = DefiLlamaPriceClient(
            base_url=arguments.price_api_base, cache=cache
        )
        transaction_price_requests = collect_price_requests(
            (transactions[index] for index in priceable_indices),
            profile.native_price_token_address,
            price_token_resolver=adapter.normalize_price_token,
        )
        quotes = price_client.get_quotes(
            (*transaction_price_requests, *exposure_price_requests),
            chain_slug=adapter.price_chain_slug,
        )
        exposure_quotes = quotes
        for index in priceable_indices:
            transactions[index] = value_transaction(
                transactions[index],
                quotes,
                native_price_token=profile.native_price_token_address,
                price_token_resolver=adapter.normalize_price_token,
            )
        warnings.extend(price_client.diagnostics)

    asset_exposure_days = (
        build_asset_exposure_days(
            report_input.asset_exposure_points,
            exposure_quotes,
            price_token_resolver=adapter.normalize_price_token,
        )
        if adapter is not None and report_input.asset_exposure_points
        else ()
    )

    _assert_transaction_coverage(activities, transactions)
    capital = aggregate_daily_capital(
        report_input.positions,
        report_input.capital_points,
        report_input.start,
        report_input.end,
    )
    warnings.extend(
        reconcile_asset_exposure(asset_exposure_days, report_input.capital_points)
    )
    diagnostics = Diagnostics(
        warnings=tuple(warnings + (cache.diagnostics if cache else [])),
        reasons=("chain_protocol_unsupported",) if adapter is None else (),
        rpc_endpoints=rpc_endpoints if activities else (),
    )
    report = build_report(
        report_input, transactions, capital, diagnostics,
        asset_exposure_days=asset_exposure_days,
    )
    report = _annotate_unavailable(report, adapter is None)
    output = Path(arguments.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    write_report_json(report, output / "report.json")
    (output / "report.html").write_text(
        render_html(report), encoding="utf-8", newline="\n"
    )
    return 0


def _assert_transaction_coverage(
    activities: Iterable[ActivityInput],
    transactions: Iterable[NormalizedTransaction],
) -> None:
    expected = {
        (activity.chain_id, activity.transaction_hash.lower())
        for activity in activities
    }
    actual = {
        (transaction.chain_id, transaction.transaction_hash.lower())
        for transaction in transactions
    }
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    if missing or unexpected:
        format_keys = lambda keys: ",".join(f"{chain_id}:{tx_hash}" for chain_id, tx_hash in keys[:10]) or "none"
        raise RuntimeError(
            f"report_transaction_mismatch:missing={format_keys(missing)};"
            f"unexpected={format_keys(unexpected)}"
        )


def _annotate_unavailable(report: Report, unsupported: bool) -> Report:
    metrics = ("gross_claim_usd", "automation_fee_usd", "net_compound_usd",
               "gas_account_debit_usd")
    reasons_by_day: dict[date, set[str]] = {}
    blocked_by_day: dict[date, set[str]] = {}
    non_claim_blocked_days: set[date] = set()
    start = report.input_summary["from"].astimezone(timezone.utc)
    end = report.input_summary["to"].astimezone(timezone.utc)
    for transaction in report.transactions:
        timestamp = transaction.timestamp.astimezone(timezone.utc)
        if not start <= timestamp < end:
            continue
        action = transaction.action_type.strip().lower().replace("-", "_")
        blocked = {
            metric: getattr(transaction, metric) for metric in metrics
            if not getattr(transaction, metric).evidence_complete
        }
        if not blocked:
            continue
        blocked_by_day.setdefault(timestamp.date(), set()).update(blocked)
        reasons_by_day.setdefault(timestamp.date(), set()).update(
            valuation.reason or "evidence_unavailable" for valuation in blocked.values()
        )
        if action not in CLAIM_ACTIONS:
            non_claim_blocked_days.add(timestamp.date())
    days = []
    for day in report.days:
        reasons = set(reasons_by_day.get(day.day, ()))
        if unsupported:
            reasons.add("chain_protocol_unsupported")
        if not reasons:
            days.append(day)
            continue
        changes = {"reasons": tuple(dict.fromkeys((*day.reasons, *sorted(reasons))))}
        blocked_metrics = blocked_by_day.get(day.day, set())
        if blocked_metrics & {"net_compound_usd", "gas_account_debit_usd"}:
            changes["realized_apr_percent"] = None
        changes.update({metric: None for metric in blocked_metrics})
        if blocked_metrics & {"gross_claim_usd", "automation_fee_usd", "gas_account_debit_usd"}:
            changes["net_claim_usd"] = None
        if day.day in non_claim_blocked_days:
            changes["realized_apr_percent"] = None
            changes.update(
                gross_claim_usd=None, net_compound_usd=None,
                automation_fee_usd=None, net_claim_usd=None,
            )
        if unsupported:
            changes.update(
                gross_claim_usd=None, net_compound_usd=None,
                automation_fee_usd=None, gas_account_debit_usd=None,
                net_claim_usd=None, realized_apr_percent=None,
            )
        days.append(replace(day, **changes))
    return replace(report, days=tuple(days))


def profile_for_positions(
    profile: ChainProfile, positions: Iterable[PositionInput]
) -> ChainProfile:
    """Compatibility entry point for callers passing an explicit HyperEVM profile."""
    from .adapters.hyperevm_nest import profile_for_positions as enrich_profile

    return enrich_profile(profile, positions)


def _parse_now(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("--now must include a timezone")
    return parsed.astimezone(timezone.utc)
