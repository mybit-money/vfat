# Normalized data contract

The runner consumes UTF-8 JSON with `schemaVersion: "1.0"`. This boundary deliberately separates VFAT MCP collection from deterministic local calculation.

## Input

```json
{
  "schemaVersion": "1.0",
  "wallet": "0x...",
  "period": {"from": "2026-09-27T00:00:00Z", "to": "2026-10-03T12:00:00Z"},
  "filters": {"chainIds": [999], "protocols": ["nest"], "rewardTokens": []},
  "positions": [{
    "positionId": "manager:tokenId",
    "chainId": 999,
    "protocol": "nest",
    "positionType": "nft",
    "sickleAddress": "0x...",
    "tokenId": "91811",
    "nftManagerAddress": "0x...",
    "activeFrom": null,
    "activeTo": null,
    "metadata": {
      "protocolType": "nest",
      "poolAddress": "0x...",
      "underlying": [
        {"address": "0x...", "symbol": "TOKEN0", "decimals": 18},
        {"address": "0x...", "symbol": "TOKEN1", "decimals": 6}
      ]
    }
  }],
  "activities": [{
    "chainId": 999,
    "transactionHash": "0x...",
    "timestamp": "2026-10-03T10:00:00Z",
    "actionType": "compound",
    "sourcePositionIds": ["manager:tokenId"],
    "recipientPositionId": "manager:otherTokenId",
    "isAutomation": true,
    "automationPaymentMethod": "gas-account"
  }],
  "capitalPoints": [{
    "positionId": "manager:tokenId",
    "timestamp": "2026-10-03T09:00:00Z",
    "currentBalanceUsd": "2476.12",
    "totalPnlUsd": "176.54"
  }],
  "assetExposurePoints": [{
    "positionId": "manager:tokenId",
    "chainId": 999,
    "timestamp": "2026-10-03T23:59:59Z",
    "blockNumber": 123456,
    "blockHash": "0x...",
    "status": "complete",
    "components": [{
      "tokenAddress": "0x...",
      "symbol": "WHYPE",
      "decimals": 18,
      "principalRawAmount": "1000000000000000000",
      "feeRawAmount": "1000000000000000",
      "rawAmount": "1001000000000000000",
      "amountQualifier": "exact",
      "reasons": []
    }],
    "reasons": []
  }],
  "source": {
    "provider": "vfat-mcp",
    "collectedAt": "2026-10-03T12:01:00Z",
    "activityAudit": {
      "expectedTransactionKeys": ["999:0x..."],
      "positionFetches": [{
        "positionId": "manager:tokenId",
        "requestId": "vfat-request-id",
        "asOf": "2026-10-03T12:01:00Z",
        "rawCount": 12,
        "inWindowCount": 1
      }]
    },
    "assetExposureAudit": {
      "dataThrough": "2026-10-03T12:01:00Z",
      "rpcEndpoints": ["https://rpc.example"],
      "requestedBoundaries": ["2026-10-02T23:59:59.999999Z"],
      "resolvedBlocks": [{"number": 123456, "hash": "0x...", "timestamp": "2026-10-02T23:59:59Z"}],
      "successfulPositionIds": ["manager:tokenId"],
      "unavailableReasons": {},
      "pointCount": 1
    }
  }
}
```

Resolve each unique pool with VFAT MCP and populate `metadata.poolAddress` plus the first two entries of `metadata.underlying`; for HyperEVM/NEST these fields let the decoder support newly discovered pools without code changes. Transform VFAT `blockTimestamp` to `timestamp`. Attach a stable `positionId` to every history point. Preserve the hourly `totalPnlUsd` beside `currentBalanceUsd`, including at least one point immediately before `period.from` for every already-active position; this baseline makes the first daily PnL computable. Store source and recipient relationships when known; absence is `null`/an empty array, not a guessed position.

## Activity completeness audit

For every newly collected input, consume the full `structuredContent.data` returned by each VFAT MCP activity request. Do not copy from a rendered response or truncated preview. From the unmodified per-position responses, filter the exact UTC `[period.from, period.to)` interval, form lowercase `chainId:transactionHash` keys, and deduplicate only by that key. The resulting complete set goes in `source.activityAudit.expectedTransactionKeys`; `activities` must contain exactly the same set.

Record one `positionFetches` item per requested position with `positionId`, MCP `requestId` and `asOf` when supplied, `rawCount` before the period filter, and `inWindowCount` after it. These fields are provenance for audits; the expected-key equality is the fail-closed boundary. The runner validates the primary input and every compatible historical input before merging. It then verifies that normalized input activities and emitted report transactions have identical key sets. A mismatch raises `activity_audit_mismatch` or `report_transaction_mismatch` and produces no report. Inputs created before this compatible field existed remain accepted when `activityAudit` is absent.

## Adapter identity and Ethereum V4 lineage

`positionRootTokenId` accepts a string or `null`; numeric, object, list, and boolean values are rejected before RPC access. Omission retains the legacy meaning.

The runner derives the adapter from each position's `chainId` and `metadata.protocolType`. Registered keys are `999:nest` and `1:uniswap_v4`. The only missing-discriminator compatibility rule is chain 999 with `filters.protocols` exactly `["nest"]`; other positions require an explicit `protocolType`. The display/filter `protocol` may remain `uniswap` while the exact type is `uniswap_v4`. Split mixed keys into separate inputs and runs. Missing type yields `adapter_protocol_type_required`, mixed keys yield `mixed_report_adapters_unsupported`, and unsupported keys such as `8453:aerodrome` retain capital/PnL but mark transactions `chain_protocol_unsupported`. The optional CLI `--adapter <chain-id>:<protocol-type>` is an assertion; a mismatch fails rather than selecting another decoder.

For the reviewed Ethereum CL300-ETH/DRV V4 position, `positionId` and `positionRootTokenId` are both `bd216513d74c8cf14cf4747e6aaa6420ff64ee9e:413470`, while `tokenId` is the current NFT `413473`. Query VFAT MCP for the predecessor rebalance before the report period to establish the root, and preserve its provenance in `source`; keep that pre-window transaction out of normalized period `activities` and report-day income. Keep all in-window capital points and activities on the root-derived `positionId` across rebalance; principal reopened by the predecessor event is not report-day compound income. The normalized position uses `chainId: 1`, `protocol: "uniswap"`, `metadata.protocolType: "uniswap_v4"`, the reviewed Ethereum PositionManager and PoolManager, `metadata.poolAddress` equal to the PoolManager, `metadata.poolId`, and two underlying tokens: native ETH (zero address, 18 decimals) and DRV (Ethereum address, 18 decimals). The reviewed PoolKey is `fee=15000`, `tickSpacing=300`, zero hooks; verify its pool ID before decoding. See `profiles/ethereum-uniswap-v4.json` and `tests/fixtures/ethereum-uniswap-v4/input-14d.json` for exact addresses and an offline example. Do not infer pool or adapter identity from a broad label or a different chain's profile.

Addresses and transaction hashes are lowercase hexadecimal. Timestamps include `Z` and are UTC. Decimal values are strings; raw token amounts remain integers. Include positions that were active for any part of the requested period, including closed or migrated lineage when VFAT returns it.

Exposure raw amounts are also decimal integer strings. `exact` requires `feeRawAmount` and `rawAmount = principalRawAmount + feeRawAmount`. `lower_bound` permits an unavailable fee while preserving the proven principal. History merge deduplicates exposure points by `(positionId, timestamp)` with the primary input winning; reporting then selects the latest point per position/day to prevent double counting repeated partial-day runs.

## Output

`report.json` contains:

- `inputSummary`: requested `from`/`to` plus `historyFrom`/`historyTo` for all saved capital and activity observations and `pnlFrom`/`pnlTo` for observations with VFAT `totalPnlUsd`;
- `days`: descending UTC rows with status, average capital, end-of-day position value, raw daily position-value change, cumulative/daily economic PnL, net claim, estimate flags, coverage, gross claims, net compound, automation fee, gas-account debit, realized APR, unique claim transaction count, token-native rewards, and reason codes;
- `transactions`: decoded, deduplicated chain transactions with all source/recipient position IDs, token amounts, valuation provenance, gas-account debit, network gas, and warnings;
- `assetExposureDays`: newest-first daily base-asset rows grouped by chain and token address. Each asset contains raw/decimal amount, `exact|lower_bound`, historical price/USD value when available, contributing position IDs, and reasons. Same symbols at different addresses remain separate; a missing quote leaves amount visible and USD `null` and makes the daily total `null`;
- `diagnostics`: cache/RPC/receipt warnings and endpoints used;

An unavailable USD valuation is `null` plus a reason code. Zero means a confirmed economic zero only.

The compatible daily fields added for portfolio analysis are:

- `position_value_usd`: closing marked value of active positions;
- `daily_position_value_change_usd`: raw close-to-close value change, including capital flows;
- `net_claim_usd`: gross claim less observed automation fee and confirmed gas-account debit;
- `pnl_is_estimated`: compatible summary indicating that at least one reported PnL metric uses the verified-opening interpolation rule;
- `cumulative_pnl_is_estimated`: the closing cumulative PnL is interpolated;
- `daily_pnl_is_estimated`: either boundary used by daily economic PnL is interpolated;
- `position_value_is_estimated`: the closing position value uses first-point backfill;
- `daily_position_value_change_is_estimated`: either boundary used by raw daily value change uses first-point backfill.

## Integration stability

Adapter authors mark incomplete amount evidence with `Valuation(None, reason=<opaque reason>, evidence_complete=False)`. The default `evidence_complete=True` permits historical pricing, including retry after a missing quote. Pricing cannot turn partial evidence into a complete USD total. The runner propagates blocked metrics and reasons only for transaction timestamps in the exact UTC `[from, to)` interval, including saved activity merged through `--history-root`. `evidence_complete` is an internal Python contract and is omitted from schema `1.0` JSON; existing USD/source/reason fields and raw evidence remain visible.

This JSON is the interchange contract for a future `mybit-folio` database adapter. Keep field meaning and schema version stable, retain fixture-based golden examples, and add fields compatibly before introducing a new major schema version.

### Ethereum compound execution evidence

Ethereum V4 decoded transactions add `amount_evidence_source` and `lp_fee_credits`. The latter stores fees accrued during LP additions: they are included once in `gross_claims` and explain why settlement transfers differ from LP principal. Verified traces are cached in snapshots with key `execution_trace_v1_<transactionHash>`; immutable receipts remain unchanged. Each dependent valuation keeps its own completeness. Invalid or unavailable traces preserve receipt-only partial amounts and explicit diagnostics.
