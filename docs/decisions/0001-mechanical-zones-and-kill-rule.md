# ADR 0001: mechanical zones and a kill rule

Status: accepted (John, 2 Dec 2026). 

## Context

Japheth's bot applies fixed entry rules to zones chosen by analysis plans written outside its
repository. Those zones cannot be backtested, the bot cannot trade on its own, and an MQL5
product could not depend on them. His README reports that his v1 mechanical zones showed no
edge, and three of his ideas tested on Bot 1's zones on 2 Dec 2026 did not improve it.

## Decision

1. Bot 2 computes its zones in code: yesterday's value-area edges and H1 swing levels.
2. Kill rule: if the stage 2 backtest fails its pre-registered gate (n >= 150, expectancy > 0R
   after costs, profit factor >= 1.15, held-out period not negative, max drawdown <= 15R), Bot 2
   changes strategy (range reversion is next) instead of being tuned until it passes.

## Consequences

Bot 2 can be backtested and run unattended. Japheth's discretionary plan quality is not
captured; his archived plan files, if shared, are the only baseline for comparing the two.

## Outcome (2 Dec 2026)

The v0 baseline failed gate A (-0.16R, PF 0.79; experiments/baseline_v0/REPORT.md). The kill
rule applies: Bot 2 moves to the next strategy family. Stage 1 infrastructure (clock, data,
trigger engine, verify, export, simulator, limits) is kept and reused.
