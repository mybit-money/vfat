# VFAT position report operator guide

VFAT discovery, position metadata, activity, capital, and PnL must come from VFAT MCP. Public RPC is used only for receipts and immutable historical contract state; transaction payloads remain unsigned.

## NEST base-asset history

Normalize positions with `nftManagerAddress`, `metadata.poolAddress`, and both `metadata.underlying` tokens, then run the exposure collector before the report:

```text
python scripts/vfat_asset_exposure.py --input report/input.json --output report/input.json --history-root reports --cache-dir report/cache --now 2026-10-08T08:05:21Z
python scripts/vfat_position_report.py --input report/input.json --output-dir report/output --history-root reports --cache-dir report/cache --now 2026-10-08T08:05:21Z
```

The collector selects one immutable block per UTC boundary and one NFT snapshot per active position. It stores principal and reconstructed uncollected base fees in `assetExposurePoints`, plus RPC/block provenance in `source.assetExposureAudit`. Repeated runs use the block-hash-bound cache; only the current partial day needs refresh.

The report groups components by token address, so WHYPE from every WHYPE/DRV and WHYPE/USDC NFT is summed into one daily WHYPE row. DRV, USDC, USD₮0, and NEST used as an LP base asset remain separate. Reward-only NEST, wallet balances, and Sickle dust are excluded.

`exact` means principal and fees were reconstructed. `lower_bound` is rendered with `≥` and means principal is known while some fee evidence is unavailable. Missing historical price leaves the quantity visible and USD unavailable; stablecoins are never forced to parity.

## Validation checklist

- Transaction count and `(chainId, transactionHash)` coverage match the audited merged input.
- `assetExposureDays` is newest first and current day is `partial`.
- Each asset row lists all contributing position IDs; same-symbol different-address assets remain separate.
- Diagnostics are reviewed. `asset_exposure_value_mismatch` is a comparison with fresh VFAT capital history, not an instruction to alter on-chain reconstructed amounts.
- The generated HTML is self-contained and the daily base-asset table shows quantity, USD estimate, qualifiers, and totals.

A custom Graph/Substreams indexer is a possible future source after its NEST/Algebra state model is independently verified. The current implementation deliberately uses archive RPC because no ready-made verified NEST position-snapshot subgraph is assumed.
