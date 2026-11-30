# VFAT Multi-Chain Report Adapters Design

## Purpose

Extend `vfat-position-report` from its current HyperEVM/NEST-only transaction decoder to support the wallet's Ethereum Uniswap V4 `CL300-ETH/DRV` lineage while preserving existing HyperEVM/NEST behavior. The architecture must let a future Base/Aerodrome implementation arrive as a new adapter rather than edits to existing protocol modules.

The canonical implementation tree is `skill-work-vfat-position-report/`. The installed copy under the user's Codex skills directory is updated only after the workspace copy passes the complete regression suite and the skill scenarios.

## Confirmed First Position

- Chain: Ethereum mainnet, `chainId = 1`
- Protocol: Uniswap V4
- Display pair: `CL300-ETH/DRV`
- Current token ID: `413473`
- Lineage root token ID: `413470`
- Position manager / farm address: `0xbd216513d74c8cf14cf4747e6aaa6420ff64ee9e`
- Pool manager: `0x000000000004444c5dc75cb358380d2e3de08a90`
- Pool ID: `0x20ae5557f7d6ce39a6e5370c331106a87a80ea5c1bec686361bde2d9f5e82631`
- Underlying assets: native ETH and DRV

VFAT MCP already supplies hourly history and lineage-aware activity for this position. The missing capability is chain- and protocol-specific receipt decoding and valuation inside the local report runner.

## Goals

1. Generate the existing daily capital, PnL, claim, compound, cost, and APR report for a single Ethereum Uniswap V4 lineage.
2. Select a report adapter from normalized position metadata instead of loading the HyperEVM profile directly.
3. Preserve the existing normalized input schema version and accept all existing HyperEVM inputs unchanged.
4. Keep chain profiles, receipt decoders, price normalization, and RPC defaults isolated by adapter.
5. Make a future Base/Aerodrome adapter additive: new files plus one registry entry, with no edits to HyperEVM or Ethereum decoder files.
6. Fail closed: unsupported or ambiguous adapters leave transaction-derived USD metrics unavailable with explicit reasons and never substitute zero.

## Non-Goals

- Base/Aerodrome receipt decoding in this release.
- Mixed-chain or mixed-adapter reports in one invocation.
- Changes to VFAT MCP collection behavior or direct VFAT HTTP access.
- Signing, submitting, or preparing transactions.
- Replacing the existing capital, PnL, aggregation, HTML, cache, or historical-price rules.

## Architecture

### Adapter key and registry

Each report resolves exactly one `AdapterKey(chain_id: int, protocol_type: str)`. The first registry entries are:

- `(999, "nest") -> HyperEvmNestAdapter`
- `(1, "uniswap_v4") -> EthereumUniswapV4Adapter`

The registry owns lookup only. Adapter implementations do not import or modify each other. A future `(8453, "aerodrome")` registration adds a new module and registry entry.

### Adapter interface

Each adapter exposes one immutable `ReportAdapter` value with:

- `key: AdapterKey`
- `chain_profile: ChainProfile`
- `default_rpc_endpoints: tuple[str, ...]`
- `price_chain_slug: str`
- `normalize_price_token(token_address: str) -> str`
- `supports_position(position: PositionInput) -> bool`
- `decode_receipt(activity, receipt, positions) -> DecodedTransaction`

The runner remains responsible for cache access, RPC orchestration, price batching, capital aggregation, portfolio aggregation, JSON output, and HTML output. It delegates only chain/protocol decisions to the selected adapter.

### Module layout

New code lives under `scripts/vfat_report/adapters/`:

- `base.py`: adapter key, protocol, shared immutable types, and unsupported-adapter errors.
- `registry.py`: adapter registration and single-adapter resolution.
- `hyperevm_nest.py`: wrapper around the current profile and decoder behavior.
- `ethereum_uniswap_v4.py`: Ethereum profile, price normalization, and V4 receipt decoder.

Existing generic event helpers such as ERC-20 transfer parsing and log deduplication move to a small shared module only when both adapters use them. Protocol-specific topic interpretation stays inside the adapter module.

## Input Contract

`schemaVersion` remains `"1.0"`. Position metadata gains optional, backward-compatible fields:

```json
{
  "protocolType": "uniswap_v4",
  "poolId": "0x20ae...2631",
  "poolManagerAddress": "0x000000000004444c5dc75cb358380d2e3de08a90"
}
```

Existing fields `poolAddress` and `underlying` remain required for report decoding. For Uniswap V4, `poolAddress` is the PoolManager address. The first two `underlying` entries retain their existing address, symbol, and decimals contract.

Legacy HyperEVM/NEST inputs do not require `protocolType`: the registry infers `"nest"` from `filters.protocols == ["nest"]` and `chainId == 999`. New non-legacy inputs must provide `protocolType` explicitly. Ambiguous inputs are rejected before any RPC request.

Single-position report collection selects the full lineage by `positionRootTokenId`, not by the current token ID alone. Activity records preserve the source and recipient position IDs across the `413470 -> 413473` rebalance.

## Adapter Resolution and Runner Flow

1. Load and validate normalized input.
2. Derive an adapter key for every position.
3. Require all positions to resolve to the same key; otherwise stop with `mixed_report_adapters_unsupported` before RPC access.
4. Resolve the adapter from the registry. If none exists, continue capital/PnL generation but mark every transaction-derived metric unavailable with `chain_protocol_unsupported`.
5. Create a cache namespace from chain ID, adapter key, and wallet so identical hashes or token addresses on different networks cannot collide.
6. Fetch receipts through CLI-provided RPC endpoints or the selected adapter defaults.
7. Decode receipts through the adapter.
8. Normalize price-token addresses through the adapter and request historical quotes using its price-chain slug.
9. Run the existing capital, aggregation, JSON, and HTML pipeline unchanged.

## HyperEVM/NEST Compatibility

The current `hyperevm-nest.json`, event topics, claim-source rules, automation fee recipient, gas-account debit event, expected 1.8% fee comparison, and HyperEVM RPC defaults remain unchanged.

Before refactoring, current fixture reports become golden baselines. After extraction into `HyperEvmNestAdapter`, normalized transaction output, daily rows, diagnostics, and relevant rendered HTML values must match those baselines. Cache paths may gain the adapter key only through a compatibility migration that still reads the existing chain/wallet cache location.

## Ethereum/Uniswap V4 Behavior

### Network and valuation

- Chain ID is `1`; native gas token is ETH with 18 decimals.
- Native ETH and the `0xeeee...eeee` placeholder normalize to WETH `0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2` for historical USD pricing.
- DRV uses `0xb1d1eae60eea9525032a6dcb4c1ce336a1de71be` with 18 decimals.
- Historical requests use the DefiLlama `ethereum` namespace and retain the existing 15-minute freshness limit.
- Network gas remains informational. It is not charged to portfolio APR unless a separately decoded gas-account debit proves the portfolio paid it.

### Receipt decoding

The V4 adapter must decode only events belonging to the selected Sickle lineage and pool ID.

- Gross claim is the aggregate reward-token transfer from the configured claim source to the tracked Sickle.
- Automation fee is the aggregate reward-token transfer from the tracked Sickle to the configured automation fee recipient.
- LP additions are the positive ETH/WETH and DRV amounts committed to the selected V4 pool during the compound. They are derived from the PositionManager/PoolManager liquidity-change and settlement sequence, validated against the selected pool ID; the V3 `Mint` topic is not used.
- Manual compounds may have no automation fee and must produce a confirmed zero fee only when the receipt contains no matching fee transfer.
- Rebalance activity may change token ID but must not split the lineage or double-count a receipt.
- Unknown token transfers and unrelated pool events are ignored and surfaced as transaction warnings when they prevent a complete valuation.

The implementation stores reviewed real receipt fixtures for a manual compound, automated fee compound, and the `413470 -> 413473` rebalance. Exact V4 event layouts are pinned by those fixtures and their official ABI signatures rather than heuristic word offsets.

## Unsupported and Failure Behavior

- No adapter: capital and VFAT economic PnL remain available; claim, compound, automation-cost, and realized-APR values are `null` with `chain_protocol_unsupported`.
- Mixed adapters: input validation stops before any RPC call with `mixed_report_adapters_unsupported`.
- Missing receipt: the transaction is retained as unavailable and diagnostics include `receipt_unavailable:<hash>`.
- Missing or stale price: token-native amounts remain available; USD and dependent APR remain `null` with the existing reason codes.
- Pool ID mismatch: decoding stops for that transaction with `pool_identity_mismatch`; no other pool's amounts are used.
- Unknown token metadata: raw transfers are preserved where possible and USD valuation is unavailable.
- No fallback current price, assumed stablecoin peg, inferred 1.8% fee, or zero substitution is permitted.

## CLI and Backward Compatibility

The existing command remains valid:

```text
python scripts/vfat_position_report.py --input <input.json> --output-dir <output>
```

Adapter selection is automatic. An optional `--adapter <chain-id>:<protocol-type>` override exists only for diagnostics and tests; it must match all input positions or fail before RPC access. Existing `--rpc`, `--history-root`, `--cache-dir`, `--refresh`, `--price-api-base`, `--no-prices`, and `--now` behavior remains unchanged.

## Testing Strategy

1. Golden regression tests pin the current HyperEVM/NEST JSON transaction output, daily rows, diagnostics, and key HTML values before and after extraction.
2. Registry tests cover legacy inference, explicit Ethereum resolution, unknown adapters, override mismatch, and mixed-adapter rejection before RPC calls.
3. Ethereum fixture tests cover manual compound, automated fee compound, selected-pool LP additions, unrelated-pool exclusion, native ETH/WETH normalization, network gas, missing prices, and lineage-preserving rebalance.
4. Cache tests prove that chain and adapter namespaces do not collide and that existing HyperEVM cache entries remain readable.
5. End-to-end runner tests build a 14-day single-lineage Ethereum report from normalized VFAT input plus stored receipts and deterministic historical quotes; they assert non-null claim, compound, fee, PnL, and APR fields.
6. Skill scenario documentation includes the `CL300-ETH/DRV` collection flow and explicitly states that Base/Aerodrome is unsupported until its adapter exists.

No test performs live VFAT HTTP access. VFAT discovery remains MCP-only; unit and integration tests use normalized fixtures.

## Acceptance Criteria

- A 14-day report for Ethereum lineage `413470`/current token `413473` is generated with 14 UTC rows and clean diagnostics from complete fixtures.
- Claim, automation fee, LP additions, network gas, historical USD valuation, net claim, and realized APR are populated according to the existing calculation rules.
- The existing HyperEVM/NEST test suite and golden reports remain unchanged.
- Existing normalized inputs without the new metadata still run successfully.
- Unsupported or mixed adapters fail closed as specified and never use another chain's RPC or decoder.
- Adding a later Base/Aerodrome adapter requires a new adapter module, profile/fixtures, tests, and one registry entry; it does not require edits to HyperEVM/NEST or Ethereum/V4 adapter implementations.
