# sAERO realized rewards analysis

Goal: execute the user's specified TypeScript analysis of wallet 0x330d2a845d2df4e329034d72719c7c53f9c1f87a on Base from 2026-10-22 UTC.

Architecture: discover deployed contracts and verified ABI; enumerate owned NFTs at a fixed block; reconstruct principal changes and claim payouts from logs and receipts. Cache raw evidence. Value rewards at historical prices. APR = reward USD / integrated historical principal USD-seconds * 365 days. Report missing coverage explicitly.

Files: reports/saero-2026-10-30/{analyze.ts,math.ts,math.test.ts,package.json,README.md,output/,cache/}.

- [x] Discover contract addresses, ABI, events, and available read methods.
- [x] Test changes in capital, missing prices, duplicated payout evidence, and time normalization before implementing calculations.
- [x] Implement public RPC collection, receipt reconciliation, historical valuation, and separate pending rewards.
- [x] Execute analysis at a pinned block, verify ownership/count and payout totals, deliver JSON/CSV and a readable report.

Executed complete pipeline successfully. Six tests passed. Verified six owned NFTs, 48 token payouts in 16 payment transactions, $216.456847 in historical USD rewards, exact principal reconciliation, and continuous Base/Arc event coverage. Gross portfolio rewards APR: 16.141483%; pending rewards: $0.206645 at the pinned snapshot.

Constraints: VFAT data only through MCP. No transaction signing or sending. Never treat unavailable data as zero. Do not infer NFT attribution from recipient alone. Preserve existing workspace edits.
