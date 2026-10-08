# VFAT Daily Base-Asset Exposure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a reproducible daily table that sums each NEST pool base token across all selected positions and reports both the token amount and historical USD value.

**Architecture:** A dedicated collector resolves UTC snapshot blocks, reads immutable historical NEST NFT/pool state, and stores normalized `assetExposurePoints` in the input JSON. The existing report runner values and aggregates those points by token address, emits `assetExposureDays`, reconciles them diagnostically against VFAT capital history, and renders a separate HTML table.

**Tech Stack:** Python 3 standard library, JSON-RPC, Algebra Integral/Uniswap V3 fixed-point math, `Decimal`, existing DefiLlama price client, `unittest`, self-contained HTML.

**Spec:** `docs/superpowers/specs/2026-10-08-vfat-daily-asset-exposure-design.md`

## Global Constraints

- First implementation supports only adapter key `999:nest`; other adapters retain existing behavior.
- Completed snapshots use the final block strictly before the next UTC midnight; the current day uses `dataThrough`.
- Aggregate identities are `(chainId, tokenAddress)`, never symbols.
- Include NFT principal and exactly supported uncollected base-token fees; exclude rewards, Sickle dust, and wallet balances.
- A missing fee component creates a visible lower bound; a missing/stale price leaves USD null.
- Existing schema `1.0` inputs without exposure points remain valid.
- Historical quotes retain the existing 15-minute freshness limit.
- Every chain operation is read-only; no transaction is prepared, signed, or broadcast.

## Review Focus

- Signed negative ticks must be decoded and encoded correctly; pin with negative NEST/USDC fixture tests in Task 3.
- Fee-growth subtraction must wrap modulo `2^256`; pin an overflow case in Task 3.
- A partial position must contribute known principal instead of disappearing; pin lower-bound aggregation in Task 5.
- Two contracts with the same symbol must remain separate assets; pin address-identity aggregation in Task 5.
- A cached timestamp-to-block result must be rejected after a block-hash mismatch; pin reorg invalidation in Task 2.

---

### Task 1: Normalized Exposure Contracts and History Merge

**Files:**
- Modify: `skill-work-vfat-position-report/scripts/vfat_report/contracts.py:68-160,188-305,382-435`
- Create: `skill-work-vfat-position-report/tests/test_asset_exposure_contract.py`
- Modify: `skill-work-vfat-position-report/tests/test_history_merge.py`

**Interfaces:**
- Produces: `AssetExposureComponent`, `AssetExposurePoint`, `AssetExposureAsset`, and `AssetExposureDay` frozen dataclasses.
- Produces: `ReportInput.asset_exposure_points: tuple[AssetExposurePoint, ...]` and `Report.asset_exposure_days: tuple[AssetExposureDay, ...]` with empty-tuple defaults.
- Consumes: existing `_timestamp`, `_address`, deterministic dataclass JSON serialization, and history compatibility identity.

- [ ] **Step 1: Write failing contract tests** for exact/lower-bound components, invalid raw integer strings, conflicting metadata, legacy omission, and deterministic serialization.
- [ ] **Step 2: Run** `python -m unittest tests.test_asset_exposure_contract -v`; expect import/field failures.
- [ ] **Step 3: Implement the dataclasses and parser**. Validate lowercase 20-byte addresses, non-negative decimal integer strings, `exact|lower_bound`, UTC timestamps, 32-byte block hashes, and point/component status consistency.
- [ ] **Step 4: Write failing history tests** asserting deduplication by `(positionId, timestamp)`, primary-input precedence, and preservation of non-duplicate older points.
- [ ] **Step 5: Extend `_merge_history_payloads`** to merge `assetExposurePoints` without changing legacy inputs.
- [ ] **Step 6: Run** `python -m unittest tests.test_asset_exposure_contract tests.test_history_merge -v`; expect all tests to pass.
- [ ] **Step 7: Commit** with `git commit -m "feat: add asset exposure data contract"` after staging only Task 1 files.

### Task 2: Historical Block Resolution and Immutable RPC Cache

**Files:**
- Create: `skill-work-vfat-position-report/scripts/vfat_report/historical_state.py`
- Modify: `skill-work-vfat-position-report/scripts/vfat_report/cache.py:93-169`
- Create: `skill-work-vfat-position-report/tests/test_historical_state.py`

**Interfaces:**
- Produces: `BlockRef(number: int, block_hash: str, timestamp: datetime)`.
- Produces: `HistoricalStateClient(rpc: JsonRpcClient, cache: ReportCache)`.
- Produces: `resolve_block_at_or_before(target: datetime, *, refresh: bool = False) -> BlockRef` and `eth_call(to: str, data: str, block: BlockRef) -> str`.
- Consumes: `JsonRpcClient.call`, `ReportCache.get_snapshot`, and `ReportCache.put_snapshot`.

- [ ] **Step 1: Write failing tests** using a fake RPC for exact timestamps, between-block boundaries, pre-genesis failure, cache hits, endpoint failure, and cached block-hash mismatch.
- [ ] **Step 2: Run** `python -m unittest tests.test_historical_state -v`; expect missing-module failure.
- [ ] **Step 3: Implement binary-search block resolution** using `eth_blockNumber` and `eth_getBlockByNumber`; reject naive datetimes and malformed/null blocks.
- [ ] **Step 4: Implement immutable call caching** keyed by chain, block hash, contract address, and SHA-256 of calldata; validate cached block hashes before reuse.
- [ ] **Step 5: Run** `python -m unittest tests.test_historical_state tests.test_cache_rpc -v`; expect all tests to pass.
- [ ] **Step 6: Commit** with `git commit -m "feat: add cached historical RPC state"`.

### Task 3: NEST Concentrated-Liquidity Snapshot Reader

**Files:**
- Create: `skill-work-vfat-position-report/scripts/vfat_report/adapters/hyperevm_nest_exposure.py`
- Create: `skill-work-vfat-position-report/tests/test_hyperevm_nest_exposure.py`
- Create: `skill-work-vfat-position-report/tests/fixtures/hyperevm-nest-exposure/position-91811-2026-10-07.json`
- Create: `skill-work-vfat-position-report/tests/fixtures/hyperevm-nest-exposure/position-93271-negative-ticks.json`

**Interfaces:**
- Produces: `resolve_token_id_at(position: PositionInput, activities: Iterable[ActivityInput], timestamp: datetime) -> str | None`.
- Produces: `principal_amounts(liquidity: int, sqrt_price_x96: int, tick_lower: int, tick_upper: int) -> tuple[int, int]`.
- Produces: `snapshot_nest_position(position: PositionInput, token_id: str, block: BlockRef, state: HistoricalStateClient) -> AssetExposurePoint`.
- Consumes: Position Manager selector `0x99fbab88`; Algebra selectors `globalState=0xe76c01e4`, `ticks=0xf30dba93`, `totalFeeGrowth0Token=0x6378ae44`, and `totalFeeGrowth1Token=0xecdecf42`.

- [ ] **Step 1: Freeze the successful historical probe** as minimal RPC response fixtures, including the exact block metadata and raw return bytes; do not store unrelated wallet data.
- [ ] **Step 2: Write failing ABI tests** for the 11-word Algebra NFT position response, six-word `globalState`, negative signed `int24`, tick state, unlocked-state validation, and malformed lengths.
- [ ] **Step 3: Implement strict ABI helpers** for uint/address/signed-int decoding and signed `int24` calldata encoding.
- [ ] **Step 4: Write failing math tests** for below/inside/above-range principal, zero liquidity, boundary ticks, negative ticks, and contract-compatible rounding.
- [ ] **Step 5: Implement integer TickMath and liquidity amount math** using Q64.96 constants; do not use floating point.
- [ ] **Step 6: Write failing fee tests** for fee-growth-inside calculation, tokens owed, current-tick branches, and modulo-`2^256` overflow.
- [ ] **Step 7: Implement exact Algebra fee reconstruction** from global/tick fee growth plus Position Manager checkpoints; on any unverified interface or call, retain principal and return `lower_bound` with a reason.
- [ ] **Step 8: Write and implement lineage tests** selecting a token ID from root/current position IDs and rebalance source/recipient IDs; return unavailable rather than guessing an ambiguous lineage.
- [ ] **Step 9: Run** `python -m unittest tests.test_hyperevm_nest_exposure -v`; expect all tests to pass.
- [ ] **Step 10: Commit** with `git commit -m "feat: reconstruct historical NEST exposure"`.

### Task 4: Exposure Collection CLI and Audit Provenance

**Files:**
- Create: `skill-work-vfat-position-report/scripts/vfat_report/exposure_collection.py`
- Create: `skill-work-vfat-position-report/scripts/vfat_report/exposure_cli.py`
- Create: `skill-work-vfat-position-report/scripts/vfat_asset_exposure.py`
- Create: `skill-work-vfat-position-report/tests/test_exposure_collection.py`
- Create: `skill-work-vfat-position-report/tests/test_exposure_cli.py`

**Interfaces:**
- Produces: `snapshot_boundaries(report_input: ReportInput, data_through: datetime) -> tuple[datetime, ...]`.
- Produces: `collect_exposure_points(report_input: ReportInput, state: HistoricalStateClient, *, data_through: datetime, refresh: bool = False) -> tuple[AssetExposurePoint, ...]`.
- Produces CLI options `--input`, `--output`, `--history-root`, `--cache-dir`, repeated `--rpc`, `--now`, and `--refresh`.
- Consumes: Task 2 historical client and Task 3 NEST snapshot reader.

- [ ] **Step 1: Write failing boundary tests** for completed days, current partial day, pre-open/closed positions, and maximum merged-history start.
- [ ] **Step 2: Implement boundary and active-position selection** with UTC-only timestamps and one snapshot per active position/day.
- [ ] **Step 3: Write failing collector tests** for successful points, partial per-position failures, unsupported adapters, deterministic ordering, and refresh of only the partial day.
- [ ] **Step 4: Implement collection orchestration** with bounded sequential RPC calls and explicit reasons; unsupported adapters preserve existing behavior and collect no points.
- [ ] **Step 5: Write failing CLI tests** asserting atomic output, unchanged non-exposure fields, history-root coverage, and `source.assetExposureAudit` contents.
- [ ] **Step 6: Implement the CLI**. When input and output are the same path, write a temporary sibling then replace it; never partially overwrite the normalized input.
- [ ] **Step 7: Run** `python -m unittest tests.test_exposure_collection tests.test_exposure_cli -v`; expect all tests to pass.
- [ ] **Step 8: Commit** with `git commit -m "feat: collect daily asset exposure"`.

### Task 5: Asset Aggregation, Historical Pricing, and Report JSON

**Files:**
- Create: `skill-work-vfat-position-report/scripts/vfat_report/asset_exposure.py`
- Modify: `skill-work-vfat-position-report/scripts/vfat_report/prices.py:155-257`
- Modify: `skill-work-vfat-position-report/scripts/vfat_report/aggregate.py:72-110`
- Modify: `skill-work-vfat-position-report/scripts/vfat_report/runner.py:35-135`
- Create: `skill-work-vfat-position-report/tests/test_asset_exposure.py`
- Modify: `skill-work-vfat-position-report/tests/test_runner_adapters.py`

**Interfaces:**
- Produces: `collect_asset_price_requests(points: Iterable[AssetExposurePoint], price_token_resolver: Callable[[str], str]) -> tuple[tuple[str, datetime], ...]`.
- Produces: `build_asset_exposure_days(points: Iterable[AssetExposurePoint], quotes: Mapping[tuple[str, int], PriceQuote], *, price_token_resolver: Callable[[str], str]) -> tuple[AssetExposureDay, ...]`.
- Changes: `build_report(..., asset_exposure_days: Iterable[AssetExposureDay] = ()) -> Report`.
- Consumes: existing `DefiLlamaPriceClient.get_quotes` and adapter price-token normalization.

- [ ] **Step 1: Write failing aggregation tests** for WHYPE summed across three positions/two pairs, rewards excluded, same-symbol/different-address separation, deterministic ordering, and per-day contributing position IDs.
- [ ] **Step 2: Write failing availability tests** proving a partial point contributes known principal as `lower_bound`, a missing quote retains amount with null USD, and daily total is null only when a price is missing.
- [ ] **Step 3: Implement aggregation and valuation** entirely with `Decimal`, propagating exact/lower-bound qualifiers and reasons.
- [ ] **Step 4: Extend runner pricing orchestration** so exposure requests share the existing batch client/cache and still run when there are no priceable transactions.
- [ ] **Step 5: Extend `build_report` and serialization** to emit `assetExposureDays` without changing legacy golden output when the tuple is empty.
- [ ] **Step 6: Run** `python -m unittest tests.test_asset_exposure tests.test_prices tests.test_runner_adapters tests.test_contracts -v`; expect all tests to pass.
- [ ] **Step 7: Commit** with `git commit -m "feat: aggregate and value daily asset exposure"`.

### Task 6: Reconciliation Diagnostics and HTML Table

**Files:**
- Modify: `skill-work-vfat-position-report/scripts/vfat_report/asset_exposure.py`
- Modify: `skill-work-vfat-position-report/scripts/vfat_report/runner.py:100-135`
- Modify: `skill-work-vfat-position-report/scripts/vfat_report/html_report.py:23-220`
- Create: `skill-work-vfat-position-report/tests/test_asset_exposure_html.py`
- Modify: `skill-work-vfat-position-report/tests/test_html_cli.py`

**Interfaces:**
- Produces: `reconcile_asset_exposure(days: Iterable[AssetExposureDay], capital_points: Iterable[CapitalPoint]) -> tuple[str, ...]`.
- Consumes: Task 5 report fields and existing diagnostics warning collection.

- [ ] **Step 1: Write failing reconciliation tests** for selecting each position's latest capital point at or before the snapshot within 65 minutes, skipping a day when any active position lacks a fresh point, the joint `>$1` and `>1%` mismatch threshold, partial evidence, and proof that diagnostics never mutate amounts.
- [ ] **Step 2: Implement reconciliation warnings** with `asset_exposure_value_mismatch:<day>:<difference>` and no forced balancing.
- [ ] **Step 3: Write failing HTML tests** for the Russian section title, columns `Дата UTC / Актив / Количество / Оценка USD`, newest-first grouping, `≥` lower bounds, unavailable USD, current-day `неполный`, and per-day total rows.
- [ ] **Step 4: Implement the self-contained table** below the daily summary using escaped symbols and locale-independent serialized numeric values.
- [ ] **Step 5: Run** `python -m unittest tests.test_asset_exposure_html tests.test_html_cli tests.test_asset_exposure -v`; expect all tests to pass.
- [ ] **Step 6: Commit** with `git commit -m "feat: render daily asset exposure table"`.

### Task 7: Documentation, Skill Deployment, and Current NEST Report

**Files:**
- Modify: `skill-work-vfat-position-report/SKILL.md`
- Modify: `skill-work-vfat-position-report/references/data-contract.md`
- Modify: `skill-work-vfat-position-report/references/calculation-rules.md`
- Modify: `docs/vfat-position-report.md`
- Modify: `reports/vfat-positions-nest-update-2026-10-08/input.json`
- Regenerate: `reports/vfat-positions-nest-update-2026-10-08/output/report.json`
- Regenerate: `reports/vfat-positions-nest-update-2026-10-08/output/report.html`
- Deploy matching changed skill files to `C:/Users/petri/.codex/skills/vfat-position-report/`.

**Interfaces:**
- Consumes: all prior tasks' CLIs and output contract.
- Produces: an installed skill and current report containing the reviewed table.

- [ ] **Step 1: Update documentation** with archive-RPC provenance, amount/price qualifiers, exclusions, aggregation by token address, Graph/Substreams deferral, and the collector command.
- [ ] **Step 2: Run the collector** against the current input with `--history-root reports`, the report cache, fixed `--now 2026-10-08T08:05:21Z`, and the configured HyperEVM RPC endpoints.
- [ ] **Step 3: Rebuild the report** with the same deterministic timestamp and maximum compatible history.
- [ ] **Step 4: Verify the original regression**: 340 unique transactions remain, transaction `0x2779178840cf5e6d9825a90bf2da838808ec9bf51a08b5f32dacec6dbc686004` remains present, and activity audit counts remain equal.
- [ ] **Step 5: Verify exposure output**: WHYPE has one row per day whose `sourcePositionIds` include every active WHYPE/DRV and WHYPE/USDC position; DRV, USDC, USD₮0, and base-position NEST are separate; reward-only NEST is excluded.
- [ ] **Step 6: Run the complete project suite** with `python -m unittest discover -s tests -v`; expect zero failures.
- [ ] **Step 7: Deploy the verified skill files**, then rerun `python -m unittest discover -s tests -v` from the installed skill directory; expect zero failures.
- [ ] **Step 8: Open and inspect the generated HTML** for overflow, grouping, lower-bound markers, and current-day labeling.
- [ ] **Step 9: Commit** project code, docs, and report artifacts with `git commit -m "feat: add daily VFAT asset exposure"`; do not commit cache files.
