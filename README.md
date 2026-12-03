# Vundi Zones (Bot 2)

A mechanical **zone-reaction** bot for EURUSD, GBPUSD and XAUUSD on an HFM MT5 **demo**
account. It fades price at yesterday's value-area edges and fresh H1 swing levels, only
after an M30 candle tests a level and closes back away from it. The entry engine is ported
from Japheth's gold-zone-bot (see [NOTICE.md](NOTICE.md)); the zones are computed by code.

**Status: stage 4 (execution test) + stage 3 (shadow).** The mechanical strategies v0 and v1 failed their
pre-registered backtests (experiments/*/REPORT.md). Bot 2 now records live signals and paper
outcomes for John's own plan zones and for v0 as a control. It cannot place, modify or cancel orders.

| | |
| --- | --- |
| Account | HFM Demo Premium 57576117, server HFMarketsKE-Demo2, hedging (MT5 margin mode 2), USD, 1:100 |
| Terminal | `C:\MT5\VundiZones\terminal64.exe` (portable copy; never Bot 1's terminal) |
| Risk | $10 per trade (1% of a $1,000 sizing balance), $30 day stop, stop after 2 losses in a row, minimum 2R |
| Magic number | 2612001 |
| Plan | [docs/STRATEGY.md](docs/STRATEGY.md), decisions in [docs/decisions](docs/decisions) |

## Setup (Windows PC)

```powershell
cd "C:\Users\Vundi\Vundi FX"
git clone https://github.com/johnVundi/vundi-zones-bot-bot-two
cd vundi-zones-bot-bot-two
uv sync --extra mt5
Copy-Item config\bot.example.toml config\bot.toml
```

The MT5 password is **not** needed: the bot attaches to the logged-in terminal at
`C:\MT5\VundiZones\` and checks it is account 57576117. Keep "Save password" ticked there.

## Commands

```powershell
uv run vundi-zones config      # print the effective settings
uv run vundi-zones verify      # read-only checks 1-9 of the account and terminal
uv run pytest -q               # tests (any OS)
uv run ruff check .            # lint
```

`verify` saves its report to `.artifacts/vzn-demo/reports/`.

### Background running (ADR 0005), like Bot 1

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\install-autostart.ps1   # once
powershell -File scripts\windows\watch-bot.ps1            # follow the order engine log
powershell -File scripts\windows\watch-bot.ps1 shadow     # follow the shadow log
powershell -File scripts\windows\stop-bot.ps1             # stop both (Bot 1 untouched)
powershell -File scripts\windows\start-bot.ps1            # start again
```

### Order engine (stage 4, execution test, ADR 0004)

Places London opening-range breakout orders on the demo account, automatically. The strategy is
known to be slightly negative in backtest; this tests execution, not the strategy.

```powershell
uv run vundi-zones run --once        # one pass (dry run unless [execution] enabled = true)
uv run vundi-zones run               # keep running; Ctrl+C stops
New-Item .artifacts\vzn-demo\STOP     # stop NEW orders at once (delete the file to resume)
```

Turn orders on in `config/bot.toml`: `[execution]` `enabled = true`. Journal:
`.artifacts/vzn-demo/exec/journal.jsonl`.

### Shadow test (stage 3)

```powershell
uv run vundi-zones shadow --once     # one pass: check it works
uv run vundi-zones shadow            # keep running; checks after every M30 close; Ctrl+C stops
uv run vundi-zones shadow-report     # paper results per source
```

Write the day's zones in `plans/YYYY-MM-DD.json` (see `plans/README.md`). Journal files:
`.artifacts/vzn-demo/shadow/signals.jsonl` and `outcomes.jsonl`.

## Rules for every change

1. Demo only. Live money needs John's explicit approval after stage 5.
2. Never connect to Bot 1's terminal or account (57482159). The code refuses it.
3. Times are UTC inside the bot; EAT and China time only in messages.
4. Every rule change needs a test and, if it changes behaviour, an ADR.
5. No secrets, logs, data or databases in git.
6. Japheth's repository is never pushed to.
