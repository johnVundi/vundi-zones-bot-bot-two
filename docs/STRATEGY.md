# Vundi Zones strategy v0 (baseline to test, not to trade)

Fade price at yesterday's value-area edges and at fresh H1 swing levels, only after an M30
candle tests the level and closes back away from it. Approved by John on 2 Dec 2026, with the
changes in ADR 0002 and ADR 0003. The stage 2 backtest decides whether it trades at all
(kill rule, ADR 0001).

| Rule | Testable definition | Built in |
| --- | --- | --- |
| Instruments | XAUUSD, GBPUSD, EURUSD (HFM demo data and prices) | config |
| Clock | All rules in UTC. A candle is used only once its close time <= now. The forex day ends at New York 17:00 | stage 1 |
| Zone A: value edges | Previous forex day's volume profile from M1 tick volume, 70% value area. Short: near = VAH, far = VAH + 0.25 x H1 ATR(14). Long: near = VAL, far = VAL - 0.25 x H1 ATR | stage 2 |
| Zone B: swing levels | Last untouched H1 swing high/low (2 bars each side) within 1 x D1 ATR of price. Near = swing candle's body edge, far = wick tip, width capped at 0.5 x H1 ATR | stage 2 |
| Side | Zones above price are shorts, below are longs | stage 2 |
| Trigger | Closed M30 tests the near edge (short: high >= near, or ask high with spread capped at 1.5 x median; long: low <= near) **and** closes back out | stage 1 |
| Orders | One-cancels-other: limit at near edge (B) and stop beyond the trigger candle (F), valid 2 h. Close >= 0.3 x H1 ATR beyond near edge: market at close | stage 1 |
| Stop | Far edge + 0.1 x H1 ATR | stage 1 |
| Target | Nearest opposing zone or the previous day's POC, whichever is closer. Skip if under 2.0R | stage 2 |
| Zone death | 2 M30 closes beyond far edge, or 1 close beyond by > 0.25 x H1 ATR. A zone trades once | stage 1 |
| Time | Entries 23:00-19:00 UTC (02:00-22:00 EAT). Open trades closed at 20:00 UTC | stage 1 / 4 |
| News | No entries 30 min before to 15 min after high-impact USD (all), EUR (EURUSD), GBP (GBPUSD) events | stage 1 |
| Risk | $10 per trade on a $1,000 sizing balance; never rounded up to the minimum lot (refused) | stage 4 |
| Limits | $30 day stop; stop after 2 losses in a row (+/-0.05R does not count); one position per symbol (enforced in code; account is hedging); never GBPUSD and EURUSD in the same direction | stage 4 |

**Pre-registered variants** (one at a time, after the baseline): trend check on the previous
day's value side; DXY filter; 1.5R minimum; 24 h exit; day-type rule. Each is kept only if it
beats the baseline by >= 0.05R out of sample.

**Left out on purpose:** extra indicators (RSI, MACD, moving averages). None is part of
Japheth's method and none has evidence here.
