# ADR 0005: run in the background at log on, like Bot 1

Status: accepted (John, 3 Dec 2026: "run automatic without terminal like the first bot").

## Decision

Copy Bot 1's ADR 0068 design: a Startup-folder shortcut (`install-autostart.ps1`) runs
`launch.ps1` at log on, which starts two hidden supervisors (`supervise.ps1 -Name run|shadow`).
Each keeps one process alive (`.venv\Scripts\python.exe -m vundi_zones.app run|shadow`), restarts
it after an exit (30 s doubling to 15 min), writes logs to `.artifacts\vzn-demo\logs\`, and starts
Bot 2's own MT5 (`C:\MT5\VundiZones\terminal64.exe /portable`, matched by path) if it is not
running. `stop-bot.ps1` writes `supervisor.stop` and ends only Vundi Zones processes; `start-bot.ps1`
clears it. The order-level stop file `.artifacts\vzn-demo\STOP` (new orders only) is unchanged.

## Consequences

- Bot 1, its supervisors and its terminal are never touched.
- Bot 1's own supervisor treats *any* running `terminal64.exe` as "MT5 is running"; with Bot 2's
  terminal open it would not restart a closed Bot 1 terminal. That is a Bot 1 backlog item
  (match its terminal by path), not changed here.
- No `uv sync` in the supervisor: after a `git pull` that changes dependencies, run
  `uv sync --extra mt5` by hand (network in China is unreliable).
