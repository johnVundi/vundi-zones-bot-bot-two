# Pre-registered protocol: strategy v0 baseline backtest

Written and pushed **before any HFM history was loaded** (2 Dec 2026). Changing anything here after
seeing results needs a dated addendum that says why; it never re-uses the held-out period.

## What is tested

Strategy v0 exactly as coded at this commit (`docs/STRATEGY.md`, `src/vundi_zones`): value-area
zones (40-row profile, 70% value area) and H1 swing zones (2 bars each side, within 1 x D1 ATR,
width 0.05-0.5 x H1 ATR, valid 5 days); Japheth's M30 trigger with a 2.0R minimum; target = nearest
opposing level; time exit 20:00 UTC; USD news blackouts (30 min before, 15 after); portfolio limits
($10 risk, 0.01-lot minimum never rounded up, one position per symbol, no GBPUSD+EURUSD same
direction, 3R day stop, stop after 2 losses in a row).

## Data

- HFM Demo Premium account 57576117 (HFMarketsKE-Demo2), M1 bars for EURUSD.Z, GBPUSD.Z, XAUUSDb
  from 2022-01-01 to the export date, exported by `vundi-zones export` (SHA-256 in the JSON files).
- Server clock rule from `vundi-zones dst` (gold break in the EU/US changeover gap weeks). If it
  returns `unknown`, the run uses EU and the report says so.
- Spreads: M1 bar spread (the narrowest in each minute). Commission 0 (Premium).

## Periods

- **Development:** the first 70% of the common date range (split date printed by the run).
  Development runs never load bars after the split.
- **Held-out:** the remaining 30%. Run **once**, only if development passes, at cost factor 1.0.

## Runs, in this order

1. `vundi-zones backtest --period dev --cost 1.0`
2. `vundi-zones backtest --period dev --cost 1.5` (stress: spread x 1.5, reported, not gated)
3. Only if run 1 passes gate A: `vundi-zones backtest --period holdout --cost 1.0`

## Gate A (development, cost 1.0): all must hold

| Metric | Bar |
| --- | --- |
| Trades taken | >= 100 |
| Expectancy | > 0.00R |
| Profit factor | >= 1.15 |
| Max drawdown | <= 15R |
| 90% bootstrap range of expectancy | lower bound > -0.10R |

## Gate B (held-out, cost 1.0): all must hold

| Metric | Bar |
| --- | --- |
| Expectancy | >= 0.00R |
| Max drawdown | <= 15R |
| Development + held-out trades | >= 150 |

## Decision

- Gate A fails -> **no held-out run**. Kill rule (ADR 0001): Bot 2 changes strategy family
  (range reversion is next). No tuning of v0 on this data.
- Gate A passes, gate B fails -> same as above.
- Both pass -> stage 3 (shadow forward test). Variants (trend check, DXY, 1.5R, 24 h exit,
  day type) may then be tested one at a time on development data only, each needing >= +0.05R.

## Also reported (not gated)

By symbol, by zone source (value area vs swing), by year; trades per weekday; refusals by reason
(size below minimum lot, day stop, losses in a row, symbol busy, same-direction GBPUSD/EURUSD).

## Known limitations

- News calendar is USD only (CPI, NFP, retail sales, FOMC); EUR/GBP events are not blacked out.
- M1 fill model: B/F in one bar -> F; stop and target in one bar -> stop; no slippage beyond spread.
- Value areas use HFM tick volume, not exchange volume.
- One broker, three USD-related symbols; results are not independent across symbols.
