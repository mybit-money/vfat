# sAERO position reports

Read-only analysis for wallet `0x330d2a845d2df4e329034d72719c7c53f9c1f87a`.
The NFT contract is on Base; supported reward payouts include Base, Arc,
Arbitrum and Robinhood. These are direct Aero positions, separate from VFAT.

`latest.json` identifies the latest verified chain snapshot. Each dated folder
contains the analysis scripts and the corresponding `output/` artifacts.
Paths in manifests reflect the owner's Windows workspace. Raw RPC responses
and installed dependencies are local caches and are excluded from Git.

Important outputs:

- `report.md` / `report.json`: positions, claims, pending and portfolio APR.
- `payouts.csv`: actual token payouts, with historical USD prices and transfer
  evidence; dispatch events are not counted as payments.
- `acquisitions.json`: actual NFT purchase payments, fees and ownership dates.
- `capital-history.json`: physical stake changes; `economic-capital-history.json`
  describes capital attributable to this wallet's ownership period.
- `apr-basis-comparison.json`: historical-cost APR and the reference APR using
  the snapshot AERO price across actual holding intervals.
- `daily-income.csv`: Moscow-calendar-day claimed income, zero-payment days,
  rolling 7/30-day metrics, coverage flags and clipped-window contributions.
- `daily-income-by-token.csv`: exact daily token quantities and claim-time USD.
- `today-claims.md` / `today-claims-by-token.csv`: today's actual payouts by token.
- `verification.json`, `apr-bases-verification.json`,
  `income-ledger-verification.json`: verification evidence.

Daily income means paid/claimed rewards. It does not reconstruct daily accrual
between claims. Pending is separate. USD capital gains and gas are excluded.
The current-AERO-value APR is a reference calculation, not a forward forecast.

The latest engine's tests cover capital-time weighting, ownership and NFT
purchases, sentinel split mints, virtual CHAIN0, APR bases, Moscow day boundaries,
exact rolling windows and missing data. Install its pinned dependencies with
`npm ci --ignore-scripts --no-audit --no-fund`, then run its `*.test.ts` files
with Node.js 24+. The small committed `cache/` JSON inputs are public onchain
fixtures for ownership tests, not credentials.

Full network collection belongs in a new snapshot. Derived annotations can be
regenerated from saved outputs using `add-apr-bases.ts` and
`add-income-ledger.ts` in the latest snapshot folder.
