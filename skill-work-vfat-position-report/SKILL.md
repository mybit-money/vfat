---
name: vfat-position-report
description: Use when building a reproducible daily VFAT position report for HyperEVM NEST or Ethereum Uniswap V4, reconciling claims and compounds, calculating realized APR and automation costs, or charting capital and PnL.
---

# VFAT Position Report

Use VFAT MCP for every VFAT discovery and data request. The bundled Python code may read public chain receipts through RPC, but must never call or scrape VFAT HTTP endpoints.

## Defaults

- Wallet: `0x330d2a845d2df4e329034d72719c7c53f9c1f87a`
- Period: seven UTC calendar days, including the current partial day
- Scope: every NEST position on HyperEVM (`chainId` 999) unless the user selects another supported chain/protocol
- Output: daily rows newest first plus interactive capital/APR, portfolio result, and net-claim charts

Override any default the user states explicitly.

## Workflow

1. Discover all wallet positions with `mcp__vfat__get_position_performance` before requesting detail.
2. Keep every position matching the requested network, protocol, and reward filters. Group normalized inputs by the exact `(chainId, metadata.protocolType)` adapter key; one run accepts one key. The registered decoders are `999:nest` and `1:uniswap_v4`. A broad VFAT protocol label such as `uniswap` is a filter, not the V4 discriminator. Set `metadata.protocolType` from verified evidence for every non-NEST position; only the exact legacy HyperEVM/NEST input may omit it. Base/Aerodrome is not yet decoded. Do not assume one fixed compound recipient.
3. For each relevant position, request hourly capital/PnL history with `mcp__vfat__get_position_performance_history` from one hour before the UTC period (the PnL baseline) through the period end. Use `mcp__vfat__get_position_activity` for in-period activity and enough preceding history to verify predecessor/root lineage. Consume the complete MCP `structuredContent.data` programmatically. Never reconstruct activities from rendered tool text, previews, or copied output because those views may be truncated. Query VFAT MCP activity before period.from when the root is unverified; in the reviewed Ethereum V4 example, the September 23 rebalance establishes the root before a September 24 report start. Preserve that pre-window evidence in source metadata, but include only transactions inside the requested UTC period in normalized `activities` and report-day income. Resolve each unique pool through VFAT MCP and include its address plus both underlying token addresses, symbols, and decimals in position metadata. For Ethereum V4, preserve reviewed manager, PoolManager, pool ID, and zero-hooks PoolKey evidence as described in [references/data-contract.md](references/data-contract.md). Use bounded concurrency; on MCP rate limiting, retry sequentially with a short backoff.
4. Normalize `currentBalanceUsd` and `totalPnlUsd` from every history point into the input contract. Keep a stable root-derived `positionId` and `positionRootTokenId` across NFT rebalance; `tokenId` is the current NFT. Populate `activeFrom` from verified opening activity when available; do not invent it. Preserve source metadata, include every position, and deduplicate activities only by `(chainId, transactionHash)`. Before transforming activity records, derive the complete in-window set of `chainId:transactionHash` keys from all raw per-position responses. Store it in `source.activityAudit.expectedTransactionKeys`, together with per-position fetch provenance and counts. The runner validates each audited input before history merge and fails closed on any missing or unexpected normalized activity. Treat maximum-history activity as append-only: compare every fresh per-position `rawCount` with the highest count in compatible saved inputs before replacing cached evidence. If a fresh count decreases, or an open position with prior activity returns an empty response, retry that position sequentially with a short backoff. If the retry still regresses, preserve the cached maximum for diagnosis and stop the build with `activity_history_regressed`; never publish a complete report from the regressed response. Record the previous count, fresh count, request ID, and retry result in the audit metadata. Legacy saved inputs without an audit remain readable.
5. Run:

   For HyperEVM/NEST base-asset history, first collect immutable daily on-chain snapshots:

   `python scripts/vfat_asset_exposure.py --input <normalized.json> --output <normalized.json> --history-root <reports-directory> --cache-dir <cache> --now <UTC timestamp>`

   The collector resolves the final block strictly before each completed UTC midnight and the latest block at or before `dataThrough` for the current partial day. It reads public archive RPC state only; VFAT discovery, positions, performance, and activity still come exclusively from VFAT MCP. A failed fee interface retains principal as a `lower_bound` instead of inventing zero fees.

   `python scripts/vfat_position_report.py --input <normalized.json> --output-dir <output>`

   When updating from previously saved normalized reports, add `--history-root <reports-directory>`. The runner recursively merges only compatible `input.json` files (same schema, wallet, chains, protocols, and reward-token filters), preserves the earliest period, prefers the primary input for duplicate capital points, and unions duplicate transaction sources. Do not treat the receipt/price cache as VFAT performance history; only normalized inputs preserve that history.

6. The runner values transaction-time amounts through the free DefiLlama historical endpoint by default and caches accepted quotes. Use [references/price-sources.md](references/price-sources.md) for provider rules and failure behavior.
7. Inspect `report.json` diagnostics before presenting `report.html`. Confirm that the runner completed its final one-to-one transaction coverage check; `activity_audit_mismatch` or `report_transaction_mismatch` is a hard failure, not a warning to suppress. For NEST exposure, verify one row per unique token address/day, contributing position IDs, `exact|lower_bound`, and the `asset_exposure_value_mismatch` diagnostics without force-balancing them. State any missing valuation, insufficient capital coverage, unavailable receipt, or unsupported adapter clearly; never replace an unknown amount with zero. For Ethereum V4 compounds, the runner fetches and caches `trace_transaction` evidence. Validate the receipt/trace identity, complete successful call tree, reviewed PoolKey and NFT lineage. Decode LP principal from `callerDelta - feesAccrued`; net settlement transfers are not LP principal. Traces recover native claims and fee transfers without requiring a selected-pool Swap log. Without valid traces, preserve partial receipt evidence. Unknown gross claim or fee blocks their USD totals and net claim, but does not block LP APR when net-compound USD, gas-account debit and capital are known. Deposits and rebalances remain conservatively partial.

Use [references/calculation-rules.md](references/calculation-rules.md) when explaining or reconciling numbers. The longer operator guide is at `docs/vfat-position-report.md` in the project that ships this skill.

## Interpretation guardrails

- Daily boundaries are UTC. Current-day APR is prorated by elapsed UTC time.
- Claims are the aggregate across all selected positions; transaction counts are unique on-chain transactions.
- Automation fee is decoded from observed evidence and compared with the expected 1.8%, not fabricated from that percentage. An Ethereum opaque native-fee event is evidence of a fee, not evidence of its amount; a manual action label does not erase an observed fee.
- A gas-account debit and network gas are separate costs. Attribute only a confirmed gas-account debit to portfolio APR; show network gas separately.
- Capital uses time-weighted last-observation-carried-forward history. Daily position-value change is the raw close-to-close change and therefore includes deposits, withdrawals, compounds, and market movement.
- Cumulative PnL uses VFAT `totalPnlUsd`; daily economic PnL is its change from the prior UTC close and must not add claims or compounds again. A verified new position may use a synthetic `PnL = 0` point at `activeFrom` and interpolate to its first VFAT point; backfill its opening value from that first point. Mark every affected value as estimated. Without verified `activeFrom`, leave the value unavailable.
- Net claim is `gross claim - automation fee - confirmed gas-account debit`. It is a separate cash-flow metric; average net claim includes completed zero-claim UTC days.
- Below 75% daily capital coverage, capital and APR are unreliable.
- Historical quotes within 15 minutes of the transaction are exact. If none exists, accept the nearest quote only when it is no more than 60 minutes away, mark every dependent USD value as estimated (`≈`, yellow in HTML), and preserve the quote-time distance in provenance. Quotes farther than 60 minutes remain unavailable. Do not interpolate without verified bracketing observations and never substitute net compound for gross claim. Ethereum native ETH uses the Ethereum WETH price address; DRV uses its Ethereum token address. Missing or stale prices leave dependent USD totals and APR null with a reason; token-native amounts remain available.
- The base-asset table includes NFT principal plus exact reconstructed uncollected base fees, grouped by `(chainId, tokenAddress)` across every position. It excludes reward claims, wallet balances, and Sickle dust. Stablecoins use historical quotes rather than an assumed $1 peg. A custom Graph/Substreams indexer may replace archive RPC later, but no verified ready-made NEST snapshot subgraph is assumed.
- Transaction data is unsigned. Never ask for keys, sign, or claim to broadcast a transaction.

The bundled adapters decode the reviewed HyperEVM/NEST and Ethereum/Uniswap V4 profiles. Other chain/protocol pairs remain discoverable through VFAT MCP; without a registered adapter their transaction metrics carry `chain_protocol_unsupported` while supported capital/PnL remains available. Transaction data remains unsigned; the skill never signs or submits transactions.
