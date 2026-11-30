# Project Instructions

## VFAT

- Always use the VFAT MCP server (`mcp__vfat__*` tools) for VFAT data, discovery, analytics, status checks, quotes, and transaction preparation.
- Do not access VFAT through ad-hoc HTTP requests or scrape VFAT websites when an equivalent VFAT MCP tool is available.
- Prefer VFAT discovery tools before quote or transaction-preparation tools.
- Treat transaction data returned by VFAT MCP as unsigned: never request private keys or seed phrases, and never claim to sign or broadcast transactions.

## Pool APR updates

- Re-read the entire last UTC calendar day of the previous report on every update: the last day may have been incomplete. Start at 00:00 UTC of that date, not the next date or the previous report's cutoff time.
- Bypass cached activity responses for the overlapping day and newer dates. Replace the overlapping history rather than adding previously counted fees again; identify events by transaction hash and log index.
- Recalculate affected daily and rolling APRs, and explicitly label the newest incomplete day with its actual cutoff time.
