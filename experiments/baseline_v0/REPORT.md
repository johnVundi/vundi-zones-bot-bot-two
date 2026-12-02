# Strategy v0 baseline: result (2 Dec 2026)

Pre-registered in PROTOCOL.md (commit d237bff) with addendum A (commit fa0fa74), both pushed
before any run. Code at commit b2bb3bf. Data: HFM account 57576117, M15, EURUSD.Z 2022-11-11,
GBPUSD.Z 2022-11-15, XAUUSDb 2022-10-19, all to 2026-12-01 (SHA-256 checked against the export
JSON). Server clock rule: EU (51 votes to 0). Split at 2025-09-14; the held-out period was not run.

## Gate A (development, cost 1.0): FAIL

| Metric | Result | Bar | |
| --- | --- | --- | --- |
| Trades | 2,194 | >= 100 | pass |
| Expectancy | -0.161R | > 0 | **fail** |
| 90% bootstrap range | -0.222R to -0.099R | lower > -0.10R | **fail** |
| Profit factor | 0.79 | >= 1.15 | **fail** |
| Max drawdown | 369R | <= 15R | **fail** |

Win rate 22.8%, average win +2.66R, 2.9 trades per weekday, worst day -3.9R, 26 losses in a row.
Stress (spread x 1.5): -0.269R, PF 0.66, drawdown 581R.

| Breakdown | n | Win | Expectancy | PF |
| --- | --- | --- | --- | --- |
| EURUSD | 806 | 19.7% | -0.265R | 0.67 |
| GBPUSD | 739 | 22.6% | -0.214R | 0.72 |
| XAUUSD | 649 | 26.8% | +0.029R | 1.04 |
| Swing zones | 1,452 | 21.9% | -0.213R | 0.72 |
| Value-area zones | 742 | 24.5% | -0.057R | 0.92 |
| 2023 / 2024 / 2025 | 786 / 781 / 528 | | -0.19 / -0.14 / -0.14R | |

Refused by limits: losses in a row 2,454; symbol busy 436; day stop 169; GBPUSD/EURUSD same
direction 149; below minimum lot 17.

## Fill-model check

28% of trades are stopped in the M15 bar they filled in (582 of 1,841 B limits). For a B limit
the stop lies beyond the far edge, so price must pass the limit before it can reach the stop: the
15-minute bar cannot reverse that order, and these are real losses. Excluding them would be
survivorship bias, so the result stands. (F 15 and C 21 such cases are too few to matter.)

## Decision (protocol and ADR 0001)

Gate A fails: **no held-out run, no tuning of v0 on this data.** The kill rule applies: Bot 2
changes strategy family. Gold (+0.03R) and value-area zones (-0.06R) were the least bad; that is
not evidence of an edge and is not a reason to re-test v0 variants on the same data.
