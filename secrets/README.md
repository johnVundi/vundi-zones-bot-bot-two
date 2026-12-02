# secrets/

Private files only. Everything in this folder except this README is gitignored.

Bot 2 does **not** need the MT5 password: it attaches to the already logged-in
terminal at `C:\MT5\VundiZones\terminal64.exe` (password saved in that terminal)
and checks that the logged-in account is the one in `config/bot.toml`.

Later stages put alert tokens here (for example `alerts.toml`).
