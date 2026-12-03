# Strategy v2 (London opening-range breakout): result (3 Dec 2026)

Pre-registered in PROTOCOL.md (d8c9ad8); code and tests committed before the run (96925a6).
Same M15 data, EU clock rule and split (2025-09-14). The held-out period was not run.

## Gate A (development): FAIL

| Metric | Result | Bar | |
| --- | --- | --- | --- |
| Trades | 1,338 | >= 100 | pass |
| Expectancy (cost 1.0) | -0.077R | > +0.05R | **fail** |
| Profit factor | 0.89 | >= 1.20 | **fail** |
| Max drawdown | 112R | <= 15R | **fail** |
| 90% bootstrap range | -0.139R to -0.014R | lower > -0.05R | **fail** |
| Expectancy at cost 1.5 | -0.140R | > 0R | **fail** |

Win rate 31.4% against the 33.3% a 2R target needs to break even before costs. Exits: 909 stops,
397 targets, 32 time. Longs -0.074R, shorts -0.080R.

| Breakdown | n | Win | Expectancy | PF |
| --- | --- | --- | --- | --- |
| EURUSD | 528 | 33.1% | -0.046R | 0.93 |
| GBPUSD | 336 | 28.9% | -0.145R | 0.80 |
| XAUUSD | 474 | 31.2% | -0.063R | 0.91 |
| 2023 / 2024 / 2025 | 496 / 464 / 327 | | -0.05 / -0.07 / -0.10R | |

## Decision (protocol)

Gate A fails: no held-out run, no variants on this data. Bot 2 waits for the plan-zone shadow
evidence. Three families (zone fade, range fade, range breakout) all lose after spread on HFM
2022-2025; the breakout is the least bad and is close to break-even before costs, which is what
a market without an exploitable intraday pattern at this resolution looks like.
