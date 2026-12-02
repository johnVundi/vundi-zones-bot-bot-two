# Pre-registered protocol: strategy v1, Asia range fade

Written and pushed **before any v1 code was run on data** (2 Dec 2026). v0 failed gate A
(experiments/baseline_v0/REPORT.md); under the kill rule Bot 2 moves to the range-reversion family.

## Idea

Overnight (Asia) ranges are often quiet. When London or early New York pushes through the Asia
high or low and the M30 then closes back inside, fade the false break toward the other side of
the range. It trades a different regime from v0 (a fixed overnight range, not value edges or
swings) and from Bot 1 (trend pullbacks).

## Rules (every number fixed here)

| Rule | Definition |
| --- | --- |
| Instruments | EURUSD, GBPUSD, XAUUSD |
| Asia range | High and low of all bars from the forex-day start (New York 17:00) to **06:00 UTC** |
| Quiet filter | Range width between **0.15 and 0.60 x D1 ATR(14)** (D1 ATR as of the day start); otherwise no zones that day |
| Zones | Short: near = Asia high, far = Asia high + **0.25 x H1 ATR** (ATR at 06:00 UTC). Long: near = Asia low, far = Asia low - 0.25 x H1 ATR |
| Valid | **06:00 to 15:00 UTC** the same day; each zone trades at most once |
| Trigger | Japheth's M30 rejection engine unchanged: tested (shorts may use the capped ask) and closed back inside |
| Orders | Unchanged: B limit at near edge + F stop beyond the trigger candle, 2 h; strong close (>= 0.3 x H1 ATR inside) = market at close |
| Stop | Far edge + 0.1 x H1 ATR |
| Target | The **opposite Asia extreme**. Skip if under **2.0R** from the entry |
| Exit | Target, stop, or 20:00 UTC |
| News, limits | Unchanged from v0: USD blackouts 30 min before / 15 after; $10 risk, no rounding up to the minimum lot, one position per symbol, no GBPUSD+EURUSD same direction, 3R day stop, stop after 2 losses in a row |

## Data, periods, runs, gates

Identical to experiments/baseline_v0/PROTOCOL.md with addendum A: HFM account 57576117 M15
export (SHA-256 daf2842d / a25ed631 / 299fafae...), EU clock rule, development = first 70%
(split 2025-09-14), held-out = the rest, run once only if gate A passes.

1. `vundi-zones backtest --strategy asia_fade --period dev --cost 1.0`
2. same with `--cost 1.5` (stress, reported)
3. only if gate A passes: `--period holdout --cost 1.0`

Gate A (dev): trades >= 100; expectancy > 0R; profit factor >= 1.15; max drawdown <= 15R;
90% bootstrap lower bound > -0.10R. Gate B (held-out): expectancy >= 0R; max drawdown <= 15R;
dev + held-out trades >= 150.

## Multiple testing

This is the **second strategy family tried on the same development data**. A pass on development
alone is weaker evidence than for a first try; the held-out period, still unseen, is the decisive
test. No v1 variant is tried on the development data before the held-out run.

## If it fails

No held-out run. Bot 2 stops strategy research on this data; the next candidate needs new
evidence (the forward demo, Japheth's archived plans and outcomes, or new data), decided with John.
