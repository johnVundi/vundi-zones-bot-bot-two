# Pre-registered protocol: shadow forward test (stage 3)

Written 3 Dec 2026, before the shadow runner produced any live signal. John chose to proceed
without Japheth for now; his plan files can be added later as a third source.

## What runs

`vundi-zones shadow` on Bot 2's terminal (account 57576117), signals only, no orders. After each
closed M30 bar it records new signals and their paper outcomes (same simulator as the backtest,
M1 bars, spread included, no portfolio limits) for two sources:

| Source | Zones | Question |
| --- | --- | --- |
| plan | John's daily plan files (`plans/YYYY-MM-DD.json`) | Do John's discretionary zones have an edge with Japheth's entry rules? |
| v0 | Mechanical v0 zones (the failed backtest strategy) | Does live behaviour match the backtest? (control) |

## Judging (no decision before these sample sizes)

| Source | Minimum | Pass | Fail |
| --- | --- | --- | --- |
| plan | 40 plan trades and >= 4 weeks | expectancy > +0.10R and profit factor >= 1.2 | expectancy <= 0 after 40 trades |
| v0 | 60 trades | live expectancy inside the backtest's 90% range (-0.22R to -0.10R, M15) or above it | below -0.30R: investigate the live data path before trusting the backtester |

Between 0 and +0.10R after 40 plan trades: continue to 80 trades, then decide.

## Rules for John's plan files

- Written before the zone's valid_from (default: the start of the forex day). The runner records
  `seen_at` for every signal; a plan file changed after a zone has already triggered does not
  re-score that signal (signals are journaled once).
- No editing past days' files. Mistakes are fixed in the next day's file.

## Not part of this test

Orders, portfolio limits, alerts. Stage 4 (execution) needs a pass here first.
