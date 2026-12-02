# Stage 1 review: foundation (2 Dec 2026)

## Done and verified (cloud, Linux, Python 3.13)

| Item | Evidence |
| --- | --- |
| Repo, settings, secrets policy | `config/bot.example.toml`, `.gitignore`, `secrets/README.md` |
| Clock: server time to UTC, New York day | `tests/unit/test_clock_and_data.py` (EU/US rules, DST changeover) |
| Bars from M1, daily bars at NY close | same file; fixes Japheth's failing daily-bar test (ADR 0003) |
| Trigger engine ported from Japheth | `tests/unit/test_signals.py`: his engine cases pass with his 1.5R setting, plus 2.0R default |
| News blackouts (30 min before, 15 after) | `tests/unit/test_config_news_account.py` |
| Read-only account check 1-9 | same file, against a fake MT5: refuses Bot 1's login and terminal, live accounts |
| Unsafe settings refused | risk > 2%, day stop < one trade, min R < 1, Bot 1's login |

Results: 33 tests pass; `ruff check` and `ruff format --check` clean.

## Gate still open (John's PC)

- `uv run vundi-zones verify` against account 57576117 must pass checks 1-7 and 9.
  Check 8 (calendar) stays WARN until the stage 2 calendar exporter exists.
- The fake MT5 cannot prove real symbol names, filling modes or the server clock: verify does.

## Not built (by design)

Zone builders, targets, backtester (stage 2); live signal loop and alerts (stage 3);
execution (stage 4).

## Verify on John's PC (2 Dec 2026, 14:50 UTC)

Checks 1-4, 6, 7, 9 PASS; 8 WARN (no calendar yet, expected); 5 SKIP because EURUSD.Z was not in
Market Watch, so no tick arrived. Fixed in the follow-up commit: verify now selects each symbol
first, and a missing tick is a WARN. Findings: symbols EURUSD.Z, GBPUSD.Z, XAUUSDb; margin mode 2 =
**hedging** (the earlier "Netting" title was before login completed); order_check accepted 0.01 lot
on all three (margin $10.86 / $13.03 / $18.31). Re-run verify to close check 5.

## Re-run (2 Dec 2026, 14:53 UTC): stage 1 gate PASSED

Checks 1-7 and 9 PASS, 8 WARN (expected). Account confirmed hedging. Server clock UTC+2,
drift 0.1 min. Open point: in winter the EU and US rules both give UTC+2, so which daylight-saving
dates the server follows is not yet proven. Stage 2 checks it in history (the gold daily break
between the EU and US changeovers, late October and March) before the backtest uses summer data.

## Correction (2 Dec 2026, 15:05 UTC)

Check 6 passed wrongly: it only tested that *some* bars came back for the first week of 2022.
The first export returned bars from late August 2026 only (~98,500 per symbol, the default
"Max bars in chart" limit). Check 6 now requires the oldest returned bar to lie in that first
week, and the export adds a warning when history starts more than 7 days late.
`vundi-zones dst` on the exported gold data: EU rule (4 of 4 votes, Oct-Nov 2026 gap weeks).
