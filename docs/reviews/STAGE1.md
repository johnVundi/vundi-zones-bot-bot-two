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
