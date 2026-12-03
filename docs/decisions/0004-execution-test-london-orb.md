# ADR 0004: automatic demo execution as an EXECUTION TEST (London ORB)

Status: accepted (John chose option B, 3 Dec 2026).

## Context

Three strategy families failed their pre-registered backtests (v0 -0.16R, v1 -0.17R, v2 London
opening-range breakout -0.08R; experiments/*/REPORT.md). John wants Bot 2 to find entries and place
orders on its own like Bot 1. The order engine is needed for any future strategy and live costs
can only be measured live.

## Decision

1. Bot 2 runs the **London opening-range breakout (v2)** automatically on its HFM **demo** account
   57576117 as an **execution test**. Its results are evidence about execution (fills, slippage,
   spread, reliability), **not** about the strategy, which is known to be negative (~-0.08R).
2. `vundi-zones run` uses the backtest's own setup code (`backtest/orb.py: find_setups`).
3. Every order passes: account/demo/Algo Trading guard; stop file `.artifacts/vzn-demo/STOP`;
   signal not blocked by news, not older than 5 min, not already traded that day; one position per
   symbol; no GBPUSD+EURUSD same direction; $30 day stop; 2 losses in a row; price drift <= 0.25 x
   planned risk; size from $10 risk, never rounded up to 0.01 lot; broker `order_check`. Then a market
   order with server-side stop (range midpoint) and target (2R from the fill price). Positions still
   open at 20:00 UTC are closed.
4. `[execution] enabled = false` by default (dry run); John switches it on in `config/bot.toml`.
5. Live money is out of scope (ADR 0002, protocol gates). A strategy that later passes its gates
   replaces v2 in this engine.

## Expected cost

About 1.8 trades per weekday x -0.08R x $10 ~ -$14 per week on the demo, with large variance.

## Review

After 40 executed trades: compare fills, slippage and spread with the backtest's assumptions
(cost factor 1.0 vs 1.5) and list every engine incident.
