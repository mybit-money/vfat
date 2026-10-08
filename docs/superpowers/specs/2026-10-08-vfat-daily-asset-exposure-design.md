# Daily Base-Asset Exposure for VFAT NEST Reports

## Goal

Add a separate daily table to the HyperEVM/NEST position report that shows, for every unique pool base asset:

- the aggregate token amount across all selected positions; and
- the historical USD/USDC-equivalent value of that aggregate amount.

For example, WHYPE held by both WHYPE/DRV positions and the WHYPE/USDC position is one WHYPE row per day. DRV and USDC are separate rows. Aggregation uses `(chainId, tokenAddress)`, never the display symbol.

The table covers the report's maximum retained history. Completed days use a UTC end-of-day snapshot; the current day uses the report's `dataThrough` boundary and is marked partial.

## Scope

The first implementation supports the existing `999:nest` adapter and its concentrated-liquidity NFT positions. It is designed behind an adapter interface so another chain/protocol can add its own snapshot reader later.

Included exposure:

- principal token0 and token1 represented by the NFT liquidity at the snapshot block;
- uncollected token0/token1 fees only when the pool's historical fee-growth evidence is complete.

Excluded exposure:

- incentive and farm rewards, even when the reward token is also a base asset in another pool;
- unrelated token balances or dust held by the Sickle account;
- wallet balances outside the selected positions.

The existing capital, PnL, claim, compound, and APR calculations do not change.

## Feasibility Evidence

VFAT MCP identifies the five selected HyperEVM positions as NEST `UNISWAP_V3` concentrated-liquidity NFTs and provides current principal components for reconciliation. VFAT performance history provides position-level USD value and PnL, but not historical token0/token1 quantities.

A read-only probe against the configured HyperEVM RPC successfully resolved block `47943352` at `2026-10-07T23:00:00Z` and returned both:

- Position Manager `positions(91811)` state; and
- pool `globalState()` for `0x34a4539f9527d20985e3d14e81d8b473015acf9c`.

This establishes that historical state reconstruction is viable through archive `eth_call`. A custom The Graph deployment is not required for the initial implementation. HyperEVM Graph/Substreams remains a possible future data-source adapter if report volume grows.

## Snapshot Boundary

For each report day:

1. A completed day's target boundary is the final chain block whose timestamp is strictly before the next UTC midnight.
2. The current partial day's target boundary is the final block at or before the input `dataThrough` timestamp.
3. Timestamp-to-block resolution uses binary search over `eth_getBlockByNumber` and caches the resolved block number, hash, and timestamp.
4. A position contributes only if its verified active interval includes the snapshot timestamp.
5. When a lineage rebalance replaces the NFT, the activity history selects the token ID active at the snapshot block. The stable root-derived `positionId` remains unchanged.

Block hash is saved with every snapshot. A cached snapshot whose block hash no longer matches is invalidated.

## Historical Position Reconstruction

The `999:nest` snapshot reader obtains, at one block tag:

1. `positions(tokenId)` from the NEST Position Manager for token addresses, lower/upper ticks, liquidity, fee-growth checkpoints, and tokens owed.
2. `globalState()` from the pool for `sqrtPriceX96` and current tick.
3. Pool tick and fee-growth state when the pool interface has been positively identified and exact fee reconstruction is supported.

Principal token amounts use canonical concentrated-liquidity math with integer rounding matching the contracts:

- below the range: token0 only;
- inside the range: token0 and token1;
- above the range: token1 only.

No amount is inferred from the position's total USD value. Unsupported pool state, a missing historical block, a failed historical call, or an unverified fee-growth layout produces an explicit unavailable/partial reason instead of zero.

## Normalized Input Contract

Add the optional compatible array `assetExposurePoints` to schema `1.0`. Each point represents one position at one snapshot:

```json
{
  "positionId": "0xeaf58788a405f3253814b4559391a22be8616250:91811",
  "chainId": 999,
  "timestamp": "2026-10-07T23:00:00Z",
  "blockNumber": "47943352",
  "blockHash": "0x1111111111111111111111111111111111111111111111111111111111111111",
  "status": "complete",
  "components": [
    {
      "tokenAddress": "0x5555555555555555555555555555555555555555",
      "symbol": "WHYPE",
      "decimals": 18,
      "principalRawAmount": "1234000000000000000",
      "feeRawAmount": "0",
      "rawAmount": "1234000000000000000",
      "amountQualifier": "exact"
    }
  ],
  "reasons": []
}
```

Rules:

- raw amounts are decimal integer strings;
- `rawAmount` is principal plus every fee component supported by complete evidence;
- `amountQualifier` is `exact` only when all included components are complete;
- unavailable fees retain the known principal, make `amountQualifier` `lower_bound`, and make the point `partial`; they are not silently replaced by zero;
- duplicate points merge by `(positionId, timestamp)`, with the primary input winning;
- token metadata must agree for a given `(chainId, tokenAddress)` or the run fails;
- legacy inputs without `assetExposurePoints` remain valid and produce no asset-exposure table.

Collection provenance is stored under `source.assetExposureAudit`, including RPC endpoints, requested boundaries, resolved blocks, successful position IDs, and unavailable reasons.

## Pricing and Aggregation

For each day and unique `(chainId, tokenAddress)`:

1. Sum known `rawAmount` across every contributing position, including principal from partial points.
2. Preserve the contributing `positionId` set for auditability.
3. Request one historical USD quote for the aggregate asset at the snapshot timestamp through the existing price client and cache.
4. Accept only a quote within the existing 15-minute freshness limit.
5. Compute `amount = rawAmount / 10^decimals` and `usdValue = amount * priceUsd` using `Decimal`.

Stablecoins are priced from historical evidence; they are not forced to exactly `$1`. Missing or stale price evidence leaves the token amount visible and the USD value `null` with a reason.

The report output gains `assetExposureDays`, ordered newest first:

```json
{
  "day": "2026-10-07",
  "status": "complete",
  "snapshotTimestamp": "2026-10-07T23:00:00Z",
  "assets": [
    {
      "chainId": 999,
      "tokenAddress": "0x5555555555555555555555555555555555555555",
      "symbol": "WHYPE",
      "decimals": 18,
      "rawAmount": "24200000000000000000",
      "amount": "24.2",
      "amountQualifier": "exact",
      "priceUsd": "87.33",
      "usdValue": "2113.386",
      "sourcePositionIds": [
        "0xeaf58788a405f3253814b4559391a22be8616250:90822",
        "0xeaf58788a405f3253814b4559391a22be8616250:91811",
        "0xeaf58788a405f3253814b4559391a22be8616250:92156"
      ],
      "reasons": []
    }
  ],
  "totalUsd": "5021.77",
  "totalUsdQualifier": "exact",
  "reasons": []
}
```

An asset or daily total is marked `lower_bound` when known principal is valued but some fee evidence is unavailable. `totalUsd` is `null` when a required historical price is unavailable. Heterogeneous token amounts are never added into a total amount.

## HTML Table

Add a separate section titled `Базовые активы по дням` below the existing daily summary. It uses a long-form table so the number of assets can grow without creating excessively wide columns:

| Дата UTC | Актив | Количество | Оценка USD |
|---|---|---:|---:|

Rows are grouped by day, days are newest first, and assets within a day are ordered by descending USD value with unpriced assets last. Each day ends with `Итого USD`. The current day is labelled `неполный`. A lower-bound amount or valuation is prefixed with `≥` and exposes its reason; a missing price is shown as unavailable. Neither case is displayed as an exact zero.

## Reconciliation

For each position, compare reconstructed base-asset USD with the latest VFAT `currentBalanceUsd` observation at or before the snapshot and no more than 65 minutes old. If any active position lacks such an observation, skip the portfolio-level comparison for that day. The comparison is diagnostic only: do not modify reconstructed amounts to force equality. Differences may legitimately arise from excluded rewards, Sickle dust, quote timing, or incomplete fee evidence.

Emit `asset_exposure_value_mismatch` when the absolute difference exceeds both `$1` and `1%` of VFAT position value. Store both totals and the difference in diagnostics.

## Failure Behaviour

- Archive RPC unavailable: retain the rest of the report; omit affected exposure rows and record `historical_state_unavailable`.
- Position or pool interface mismatch: fail that position snapshot closed with `asset_snapshot_interface_unverified`.
- Fee-growth evidence unavailable: retain principal amounts, mark the amount and valuation as lower bounds, and do not claim an exact total.
- Historical price missing/stale: show amount, leave USD null, and make daily `totalUsd` null.
- Conflicting token metadata: stop the run with `asset_metadata_mismatch`.
- No exposure points in a legacy input: render the existing report unchanged.

## Cache and Performance

Cache immutable historical results by `(chainId, blockHash, contractAddress, calldata)` and daily timestamp-to-block resolutions by `(chainId, targetTimestamp)`. Completed-day snapshots are immutable unless their block hash changes. Refresh only the current partial day by default.

For five positions, calls are bounded by the number of day/position snapshots and are issued with the existing rate limiter and endpoint failover. No transaction is prepared, signed, or broadcast.

## Testing

Add offline fixture-based tests for:

- timestamp-to-block boundary selection;
- concentrated-liquidity token math below, inside, and above the range;
- the verified NEST Position Manager and Algebra-style `globalState()` layouts;
- aggregation of WHYPE across multiple WHYPE/DRV and WHYPE/USDC positions;
- separation of identical symbols at different token addresses;
- exclusion of rewards and unrelated Sickle balances;
- partial fee evidence and missing/stale USD prices;
- history merging and legacy-input compatibility;
- deterministic JSON serialization and the new HTML table;
- reconciliation diagnostics without mutating exposure values.

The current live probe is recorded as design evidence only. Automated tests use frozen RPC fixtures and do not depend on live services.

## Documentation and Skill Update

Update the normalized data contract, calculation rules, operator guide, and installed `vfat-position-report` skill. The workflow must state that asset exposure is reconstructed from historical chain state, not derived by allocating VFAT's aggregate USD position value across tokens.
