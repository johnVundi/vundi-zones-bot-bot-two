# Pre-registered protocol: strategy v2, London opening-range breakout

Written and pushed **before any v2 code existed** (3 Dec 2026). John asked for Bot 2 to trade on its
own like Bot 1, once a strategy is clear and properly backtested, borrowing from the
day-trader-skill pack (github.com/Jakeschincariol/day-trader-skill, MIT): its opening-range
breakout (enter on the first close beyond the range, stop at the range midpoint, flat by a set
time). Its 1R target is not used (its own replay was "close to a coin flip"; Bot 2's minimum is 2R).

## Rules (every number fixed here)

| Rule | Definition |
| --- | --- |
| Instruments | EURUSD, GBPUSD, XAUUSD |
| Opening range | High and low of the first 30 minutes of London: **08:00-08:30 Europe/London** (07:00 or 08:00 UTC by season) |
| Range filter | Range width **>= 0.10 x D1 ATR(14)** (ATR known at the forex-day start); otherwise no trade that day |
| Trigger | The **first M15 close** outside the range, with close time by **11:00 Europe/London** |
| Direction | Close above the high: long. Close below the low: short. One trade per symbol per day, no reversal |
| Entry | At the trigger bar's close (longs pay the spread) |
| Stop | Range midpoint |
| Target | **2.0R** from the entry |
| Exit | Target, stop (stop assumed first if both fall in one bar), or **20:00 UTC** at the bar close (shorts pay the spread) |
| News | If the trigger bar closes inside a USD blackout (30 min before to 15 min after CPI, NFP, retail sales, FOMC), no trade that day for that symbol |
| Limits | Unchanged: $10 risk, no rounding up to 0.01 lot, one position per symbol, no GBPUSD+EURUSD same direction, 3R day stop, stop after 2 losses in a row |

## Data, split, runs

Same as v0/v1: HFM 57576117 M15 export (SHA-256 checked), EU clock rule, development = first 70%
(split 2025-09-14), held-out = the rest, never run so far.

1. `vundi-zones backtest --strategy orb --period dev --cost 1.0`
2. same at `--cost 1.5` (stress, reported)
3. only if gate A passes: `--period holdout --cost 1.0`

## Gates (stricter than v0/v1: third family on this data)

Gate A (development, cost 1.0), all of: trades >= 100; expectancy **> +0.05R**; profit factor
**>= 1.20**; max drawdown <= 15R; 90% bootstrap lower bound **> -0.05R**; expectancy at cost 1.5
**> 0R**.

Gate B (held-out, cost 1.0), all of: expectancy >= 0R; max drawdown <= 15R; dev + held-out
trades >= 150.

## Decision

- Pass A and B: shadow on Bot 2's terminal for 2 weeks (live signals must match replay), then
  automatic demo execution like Bot 1 (stage 4) and the six-month demo clock.
- Fail A or B: no variants on this data. Bot 2 waits for the plan-zone shadow evidence.

## Known limitations

M15 bars (the 5-minute trigger of the original becomes 15 minutes); USD-only news calendar;
the opening range is two M15 bars, so its high/low are exact but intrabar order is not.
