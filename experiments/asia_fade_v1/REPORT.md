# Strategy v1 (Asia range fade): result (2 Dec 2026)

Pre-registered in PROTOCOL.md (commit 5073d75); code committed before the run (d665552). Same
M15 data, EU clock rule and split (2025-09-14) as v0. The held-out period was not run.

## Gate A (development, cost 1.0): FAIL

| Metric | Result | Bar | |
| --- | --- | --- | --- |
| Trades | 1,428 | >= 100 | pass |
| Expectancy | -0.166R | > 0 | **fail** |
| 90% bootstrap range | -0.251R to -0.080R | lower > -0.10R | **fail** |
| Profit factor | 0.80 | >= 1.15 | **fail** |
| Max drawdown | 264R | <= 15R | **fail** |

Win rate 16.9%, average win +3.92R, 1.9 trades per weekday, 31 losses in a row.
Stress (spread x 1.5): -0.251R, PF 0.70.

| Breakdown | n | Win | Expectancy | PF |
| --- | --- | --- | --- | --- |
| EURUSD | 526 | 18.6% | -0.094R | 0.88 |
| GBPUSD | 462 | 13.4% | -0.382R | 0.56 |
| XAUUSD | 440 | 18.6% | -0.025R | 0.97 |
| 2023 / 2024 / 2025 | 521 / 505 / 335 | | -0.07 / -0.40 / +0.03R | |

All order types lose (B -0.17R, close entry -0.18R, F -0.14R). Exits: 1,185 stops, 226 targets, 17 time.

## Decision (protocol)

Gate A fails: no held-out run, no variants on this data. As pre-registered, Bot 2 **stops strategy
research on this data set**. Two families (zone reaction, range fade) built on the same M30
rejection trigger both lose about 0.16R per trade after spread: the rejection entry itself shows
no edge on HFM M15 data 2022-2025. The next candidate needs new evidence, decided with John.
