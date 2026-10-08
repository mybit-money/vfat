from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..contracts import (
    ActivityInput,
    AssetExposureComponent,
    AssetExposurePoint,
    PositionInput,
)
from ..historical_state import BlockRef, HistoricalStateClient


Q96 = 1 << 96
Q128 = 1 << 128
UINT256_MOD = 1 << 256
MIN_TICK = -887272
MAX_TICK = 887272
POSITION_SELECTOR = "0x99fbab88"
GLOBAL_STATE_SELECTOR = "0xe76c01e4"
TICKS_SELECTOR = "0xf30dba93"
TOTAL_FEE_GROWTH0_SELECTOR = "0x6378ae44"
TOTAL_FEE_GROWTH1_SELECTOR = "0xecdecf42"
ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")


@dataclass(frozen=True)
class PositionState:
    token0: str
    token1: str
    tick_lower: int
    tick_upper: int
    liquidity: int
    fee_growth_inside0_last: int
    fee_growth_inside1_last: int
    tokens_owed0: int
    tokens_owed1: int


@dataclass(frozen=True)
class GlobalState:
    sqrt_price_x96: int
    tick: int
    unlocked: bool


@dataclass(frozen=True)
class TickState:
    liquidity_total: int
    liquidity_delta: int
    previous_tick: int
    next_tick: int
    outer_fee_growth0: int
    outer_fee_growth1: int


def _abi_words(value: str, expected: int, label: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not value.startswith("0x"):
        raise ValueError(f"{label} ABI value must be hex")
    payload = value[2:]
    if len(payload) != expected * 64:
        raise ValueError(f"{label} ABI length must be {expected} words")
    if not re.fullmatch(r"[0-9a-fA-F]+", payload):
        raise ValueError(f"{label} ABI value must be hex")
    return tuple(int(payload[index : index + 64], 16) for index in range(0, len(payload), 64))


def _decode_address(word: int, label: str) -> str:
    if word >> 160:
        raise ValueError(f"{label} address has non-zero ABI padding")
    return "0x" + f"{word:040x}"


def _decode_signed(word: int, bits: int, label: str) -> int:
    mask = (1 << bits) - 1
    raw = word & mask
    value = raw - (1 << bits) if raw & (1 << (bits - 1)) else raw
    encoded = value % UINT256_MOD
    if word != encoded:
        raise ValueError(f"{label} has invalid signed ABI extension")
    return value


def _decode_position(value: str) -> PositionState:
    words = _abi_words(value, 11, "positions")
    tick_lower = _decode_signed(words[4], 24, "tickLower")
    tick_upper = _decode_signed(words[5], 24, "tickUpper")
    if tick_lower >= tick_upper:
        raise ValueError("position tick range is invalid")
    if words[6] >= 1 << 128 or words[9] >= 1 << 128 or words[10] >= 1 << 128:
        raise ValueError("position uint128 field overflow")
    return PositionState(
        token0=_decode_address(words[2], "token0"),
        token1=_decode_address(words[3], "token1"),
        tick_lower=tick_lower,
        tick_upper=tick_upper,
        liquidity=words[6],
        fee_growth_inside0_last=words[7],
        fee_growth_inside1_last=words[8],
        tokens_owed0=words[9],
        tokens_owed1=words[10],
    )


def _decode_global_state(value: str) -> GlobalState:
    words = _abi_words(value, 6, "globalState")
    if words[0] >= 1 << 160:
        raise ValueError("globalState price exceeds uint160")
    tick = _decode_signed(words[1], 24, "globalState.tick")
    if words[5] not in (0, 1):
        raise ValueError("globalState unlocked flag is not boolean")
    if words[5] != 1:
        raise ValueError("globalState must be unlocked")
    return GlobalState(words[0], tick, True)


def _decode_tick(value: str) -> TickState:
    words = _abi_words(value, 6, "ticks")
    if words[0] >= 1 << 128:
        raise ValueError("tick liquidity exceeds uint128")
    return TickState(
        liquidity_total=words[0],
        liquidity_delta=_decode_signed(words[1], 128, "tick.liquidityDelta"),
        previous_tick=_decode_signed(words[2], 24, "tick.previous"),
        next_tick=_decode_signed(words[3], 24, "tick.next"),
        outer_fee_growth0=words[4],
        outer_fee_growth1=words[5],
    )


def _encode_uint256(value: int) -> str:
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < UINT256_MOD:
        raise ValueError("uint256 value out of range")
    return f"{value:064x}"


def _encode_int24(value: int) -> str:
    if not isinstance(value, int) or isinstance(value, bool) or not -(1 << 23) <= value < (1 << 23):
        raise ValueError("int24 value out of range")
    return f"{value % UINT256_MOD:064x}"


def _decode_single_uint(value: str, label: str) -> int:
    return _abi_words(value, 1, label)[0]


def get_sqrt_ratio_at_tick(tick: int) -> int:
    if not MIN_TICK <= tick <= MAX_TICK:
        raise ValueError("tick out of range")
    absolute = -tick if tick < 0 else tick
    ratio = (
        0xFFFcb933BD6FAD37AA2D162D1A594001
        if absolute & 0x1
        else 0x100000000000000000000000000000000
    )
    constants = (
        (0x2, 0xFFF97272373D413259A46990580E213A),
        (0x4, 0xFFF2E50F5F656932EF12357CF3C7FDCC),
        (0x8, 0xFFE5CACA7E10E4E61C3624EAA0941CD0),
        (0x10, 0xFFCB9843D60F6159C9DB58835C926644),
        (0x20, 0xFF973B41FA98C081472E6896DFB254C0),
        (0x40, 0xFF2EA16466C96A3843EC78B326B52861),
        (0x80, 0xFE5DEE046A99A2A811C461F1969C3053),
        (0x100, 0xFCBE86C7900A88AEDCFFC83B479AA3A4),
        (0x200, 0xF987A7253AC413176F2B074CF7815E54),
        (0x400, 0xF3392B0822B70005940C7A398E4B70F3),
        (0x800, 0xE7159475A2C29B7443B29C7FA6E889D9),
        (0x1000, 0xD097F3BDFD2022B8845AD8F792AA5825),
        (0x2000, 0xA9F746462D870FDF8A65DC1F90E061E5),
        (0x4000, 0x70D869A156D2A1B890BB3DF62BAF32F7),
        (0x8000, 0x31BE135F97D08FD981231505542FCFA6),
        (0x10000, 0x9AA508B5B7A84E1C677DE54F3E99BC9),
        (0x20000, 0x5D6AF8DEDB81196699C329225EE604),
        (0x40000, 0x2216E584F5FA1EA926041BEDFE98),
        (0x80000, 0x48A170391F7DC42444E8FA2),
    )
    for bit, constant in constants:
        if absolute & bit:
            ratio = (ratio * constant) >> 128
    if tick > 0:
        ratio = (UINT256_MOD - 1) // ratio
    return (ratio >> 32) + (1 if ratio & ((1 << 32) - 1) else 0)


def _amount0(liquidity: int, sqrt_a: int, sqrt_b: int) -> int:
    if sqrt_a > sqrt_b:
        sqrt_a, sqrt_b = sqrt_b, sqrt_a
    return ((liquidity << 96) * (sqrt_b - sqrt_a) // sqrt_b) // sqrt_a


def _amount1(liquidity: int, sqrt_a: int, sqrt_b: int) -> int:
    if sqrt_a > sqrt_b:
        sqrt_a, sqrt_b = sqrt_b, sqrt_a
    return liquidity * (sqrt_b - sqrt_a) // Q96


def principal_amounts(
    liquidity: int, sqrt_price_x96: int, tick_lower: int, tick_upper: int
) -> tuple[int, int]:
    if liquidity < 0 or sqrt_price_x96 <= 0 or tick_lower >= tick_upper:
        raise ValueError("invalid concentrated-liquidity inputs")
    sqrt_lower = get_sqrt_ratio_at_tick(tick_lower)
    sqrt_upper = get_sqrt_ratio_at_tick(tick_upper)
    if sqrt_price_x96 <= sqrt_lower:
        return _amount0(liquidity, sqrt_lower, sqrt_upper), 0
    if sqrt_price_x96 < sqrt_upper:
        return (
            _amount0(liquidity, sqrt_price_x96, sqrt_upper),
            _amount1(liquidity, sqrt_lower, sqrt_price_x96),
        )
    return 0, _amount1(liquidity, sqrt_lower, sqrt_upper)


def fee_growth_inside(
    current_tick: int,
    tick_lower: int,
    tick_upper: int,
    global_growth: int,
    lower_outside: int,
    upper_outside: int,
) -> int:
    below = lower_outside if current_tick >= tick_lower else global_growth - lower_outside
    above = upper_outside if current_tick < tick_upper else global_growth - upper_outside
    return (global_growth - below - above) % UINT256_MOD


def uncollected_fee(
    liquidity: int, growth_inside: int, growth_inside_last: int, tokens_owed: int
) -> int:
    growth_delta = (growth_inside - growth_inside_last) % UINT256_MOD
    return tokens_owed + (liquidity * growth_delta // Q128)


def resolve_token_id_at(
    position: PositionInput,
    activities: Iterable[ActivityInput],
    timestamp: datetime,
) -> str | None:
    if timestamp.tzinfo is None:
        raise ValueError("lineage timestamp must include a timezone")
    if position.active_from is not None and timestamp < position.active_from:
        return None
    if position.active_to is not None and timestamp >= position.active_to:
        return None
    manager = (position.nft_manager_address or position.position_id.split(":", 1)[0]).lower()
    manager_key = manager.removeprefix("0x")

    def canonical(value: str) -> str | None:
        if ":" not in value:
            return None
        raw_manager, token = value.rsplit(":", 1)
        if raw_manager.lower().removeprefix("0x") != manager_key or not token.isdecimal():
            return None
        return f"{manager_key}:{token}"

    root_value = position.position_root_token_id or position.token_id
    if root_value is None:
        return None
    root = canonical(root_value) if ":" in root_value else f"{manager_key}:{root_value}"
    if root is None or not root.rsplit(":", 1)[1].isdecimal():
        return None

    edges: dict[str, set[str]] = defaultdict(set)
    for activity in sorted(activities, key=lambda item: item.timestamp):
        if activity.chain_id != position.chain_id or activity.timestamp > timestamp:
            continue
        action = activity.action_type.strip().lower().replace("-", "_")
        if action not in {"rebalance", "rebalanced"}:
            continue
        recipient = canonical(activity.recipient_position_id or "")
        if recipient is None:
            continue
        for raw_source in activity.source_position_ids:
            source = canonical(raw_source)
            if source is not None:
                edges[source].add(recipient)

    current = root
    visited: set[str] = set()
    while current in edges:
        if current in visited or len(edges[current]) != 1:
            return None
        visited.add(current)
        current = next(iter(edges[current]))
    return current.rsplit(":", 1)[1]


def snapshot_nest_position(
    position: PositionInput,
    token_id: str,
    block: BlockRef,
    state: HistoricalStateClient,
) -> AssetExposurePoint:
    if position.chain_id != 999:
        raise ValueError("NEST exposure is supported only on HyperEVM")
    if not token_id.isdecimal():
        raise ValueError("token ID must be a decimal integer")
    manager = position.nft_manager_address
    metadata = position.metadata if isinstance(position.metadata, Mapping) else {}
    pool = metadata.get("poolAddress")
    underlying = metadata.get("underlying")
    if not isinstance(manager, str) or not ADDRESS.fullmatch(manager):
        raise ValueError("NEST NFT manager address is unavailable")
    if not isinstance(pool, str) or not ADDRESS.fullmatch(pool):
        raise ValueError("NEST pool address is unavailable")
    if not isinstance(underlying, list) or len(underlying) < 2:
        raise ValueError("NEST underlying token metadata is unavailable")

    position_state = _decode_position(
        state.eth_call(manager, POSITION_SELECTOR + _encode_uint256(int(token_id)), block)
    )
    global_state = _decode_global_state(state.eth_call(pool, GLOBAL_STATE_SELECTOR, block))
    principal0, principal1 = principal_amounts(
        position_state.liquidity,
        global_state.sqrt_price_x96,
        position_state.tick_lower,
        position_state.tick_upper,
    )

    metadata_by_address: dict[str, tuple[str | None, int]] = {}
    for item in underlying[:2]:
        if not isinstance(item, Mapping):
            raise ValueError("NEST underlying token metadata is malformed")
        address = str(item.get("address", "")).lower()
        decimals = item.get("decimals")
        symbol = item.get("symbol")
        if not ADDRESS.fullmatch(address) or not isinstance(decimals, int):
            raise ValueError("NEST underlying token metadata is malformed")
        metadata_by_address[address] = (str(symbol) if symbol is not None else None, decimals)
    for token in (position_state.token0, position_state.token1):
        if token not in metadata_by_address:
            raise ValueError("NEST position tokens do not match pool metadata")

    fee0: int | None = None
    fee1: int | None = None
    reasons: tuple[str, ...] = ()
    qualifier = "exact"
    status = "complete"
    try:
        lower = _decode_tick(
            state.eth_call(pool, TICKS_SELECTOR + _encode_int24(position_state.tick_lower), block)
        )
        upper = _decode_tick(
            state.eth_call(pool, TICKS_SELECTOR + _encode_int24(position_state.tick_upper), block)
        )
        growth0 = _decode_single_uint(
            state.eth_call(pool, TOTAL_FEE_GROWTH0_SELECTOR, block), "totalFeeGrowth0Token"
        )
        growth1 = _decode_single_uint(
            state.eth_call(pool, TOTAL_FEE_GROWTH1_SELECTOR, block), "totalFeeGrowth1Token"
        )
        inside0 = fee_growth_inside(
            global_state.tick, position_state.tick_lower, position_state.tick_upper,
            growth0, lower.outer_fee_growth0, upper.outer_fee_growth0,
        )
        inside1 = fee_growth_inside(
            global_state.tick, position_state.tick_lower, position_state.tick_upper,
            growth1, lower.outer_fee_growth1, upper.outer_fee_growth1,
        )
        fee0 = uncollected_fee(
            position_state.liquidity, inside0, position_state.fee_growth_inside0_last,
            position_state.tokens_owed0,
        )
        fee1 = uncollected_fee(
            position_state.liquidity, inside1, position_state.fee_growth_inside1_last,
            position_state.tokens_owed1,
        )
    except (RuntimeError, ValueError, OSError):
        qualifier = "lower_bound"
        status = "partial"
        reasons = ("uncollected_fees_unavailable",)

    components: list[AssetExposureComponent] = []
    for token, principal, fee in (
        (position_state.token0, principal0, fee0),
        (position_state.token1, principal1, fee1),
    ):
        symbol, decimals = metadata_by_address[token]
        components.append(
            AssetExposureComponent(
                token_address=token,
                symbol=symbol,
                decimals=decimals,
                principal_raw_amount=principal,
                fee_raw_amount=fee,
                raw_amount=principal + (fee or 0),
                amount_qualifier=qualifier,
                reasons=reasons,
            )
        )
    return AssetExposurePoint(
        position_id=position.position_id,
        chain_id=position.chain_id,
        timestamp=block.timestamp,
        block_number=block.number,
        block_hash=block.block_hash,
        status=status,
        components=tuple(components),
        reasons=reasons,
    )
