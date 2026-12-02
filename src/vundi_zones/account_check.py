"""Read-only checks of Bot 2's HFM demo account and terminal (checks 1-9).

Nothing here sends, modifies or cancels an order. `order_check` asks the broker whether a
0.01-lot order *would* be accepted; it does not place it. The gateway is the MetaTrader5
module on Windows, or a fake in tests.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PureWindowsPath

import pandas as pd

from .clock import server_offset_hours
from .config import Settings

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"
DEMO_TRADE_MODE = 0  # mt5.ACCOUNT_TRADE_MODE_DEMO
FULL_ACCESS = 4  # mt5.SYMBOL_TRADE_MODE_FULL
MARGIN_MODES = {0: "netting", 1: "exchange", 2: "hedging"}  # mt5.ACCOUNT_MARGIN_MODE_*


@dataclass
class CheckResult:
    number: int
    name: str
    status: str
    detail: str

    def line(self) -> str:
        return f"{self.number:>2}. {self.status:<4} {self.name}: {self.detail}"


class AccountCheck:
    def __init__(self, mt5, settings: Settings, now_utc: pd.Timestamp, history_from: str = "2022-01-01"):
        self.mt5, self.s, self.now = mt5, settings, now_utc
        self.history_from = pd.Timestamp(history_from)
        self.results: list[CheckResult] = []
        self.resolved: dict[str, str] = {}

    def _add(self, n, name, status, detail):
        self.results.append(CheckResult(n, name, status, detail))
        return status

    # 1-2: refuse anything that is not Bot 2's own terminal and demo account
    def connect(self) -> bool:
        a = self.s.account
        if not self.mt5.initialize(path=a.terminal_path):
            self._add(1, "Connectivity", FAIL, f"cannot attach to {a.terminal_path}: {self.mt5.last_error()}")
            return False
        term = self.mt5.terminal_info()
        tpath = str(PureWindowsPath(getattr(term, "path", ""))).lower()
        want = str(PureWindowsPath(a.terminal_path).parent).lower()
        if tpath != want:
            self._add(1, "Connectivity", FAIL, f"attached to {term.path}, expected {want}")
            return False
        self._add(1, "Connectivity", PASS, f"attached to {term.path}")
        acc = self.mt5.account_info()
        if acc is None:
            self._add(2, "Account", FAIL, "terminal is not logged in")
            return False
        if acc.login in a.forbidden_logins:
            self._add(2, "Account", FAIL, f"logged in to {acc.login}, another bot's account: stopping")
            return False
        problems = []
        if acc.login != a.login:
            problems.append(f"login {acc.login} != {a.login}")
        if acc.server != a.server:
            problems.append(f"server {acc.server} != {a.server}")
        if acc.trade_mode != DEMO_TRADE_MODE:
            problems.append("not a demo account")
        if problems:
            self._add(2, "Account", FAIL, "; ".join(problems))
            return False
        self._add(
            2,
            "Account",
            PASS,
            f"{acc.login} on {acc.server}, demo, {acc.currency} "
            f"{acc.balance:,.2f}, leverage 1:{acc.leverage}, "
            f"{MARGIN_MODES.get(acc.margin_mode, f'margin mode {acc.margin_mode}')}",
        )
        return True

    # 3-4
    def symbols(self) -> None:
        found, missing = [], []
        for logical, candidates in self.s.symbols.items():
            pick = None
            for c in candidates:
                info = self.mt5.symbol_info(c)
                if info is not None and info.trade_mode == FULL_ACCESS:
                    pick = c
                    # live ticks arrive only for symbols in Market Watch (Bot 2's own terminal)
                    self.mt5.symbol_select(c, True)
                    break
            if pick is None:
                missing.append(f"{logical} (tried {', '.join(candidates)})")
            else:
                self.resolved[logical] = pick
                found.append(f"{logical}->{pick}")
        status = FAIL if missing else PASS
        detail = ", ".join(found) + (f"; not tradeable: {', '.join(missing)}" if missing else "")
        self._add(3, "Symbols", status, detail)
        specs = []
        for sym in self.resolved.values():
            i = self.mt5.symbol_info(sym)
            specs.append(
                f"{sym}: contract {i.trade_contract_size:g}, digits {i.digits}, lots "
                f"{i.volume_min:g}-{i.volume_max:g} step {i.volume_step:g}, stops level "
                f"{i.trade_stops_level}, freeze {i.trade_freeze_level}, swap {i.swap_long:g}/"
                f"{i.swap_short:g}"
            )
        self._add(4, "Specifications", PASS if specs else SKIP, " | ".join(specs) or "no tradeable symbols")

    # 5
    def server_clock(self) -> None:
        sym = next(iter(self.resolved.values()), None)
        tick = self.mt5.symbol_info_tick(sym) if sym else None
        if tick is None:
            self._add(5, "Server clock", WARN, "no tick to read: run verify again while the market is open")
            return
        server = pd.Timestamp(tick.time, unit="s")
        offset_h = (server - self.now).total_seconds() / 3600
        expected = server_offset_hours(self.now.to_pydatetime(), self.s.server_dst_rule)
        drift_min = abs(offset_h - expected) * 60
        if self.now - (server - pd.Timedelta(hours=expected)) > pd.Timedelta(minutes=30):
            self._add(
                5,
                "Server clock",
                WARN,
                f"last tick is old ({server:%Y-%m-%d %H:%M} server); measure again while the market is open",
            )
        elif drift_min <= 5:
            self._add(
                5,
                "Server clock",
                PASS,
                f"server = UTC+{expected} ({self.s.server_dst_rule} rule), drift {drift_min:.1f} min",
            )
        else:
            self._add(5, "Server clock", FAIL, f"measured UTC{offset_h:+.2f} h, expected UTC+{expected}")

    # 6-7
    def history_and_live(self) -> None:
        """M1 bars must reach back to history_from: the oldest bar returned for its first week
        must lie in that week (MT5 returns only what the terminal holds, up to Max bars)."""
        tf = self.mt5.TIMEFRAME_M1
        first, stale, short = [], [], []
        week_end = self.history_from + pd.Timedelta(days=7)
        for sym in self.resolved.values():
            rates = self.mt5.copy_rates_range(
                sym, tf, self.history_from.to_pydatetime(), week_end.to_pydatetime()
            )
            oldest = None
            if rates is not None and len(rates):
                try:
                    oldest = pd.Timestamp(int(rates[0]["time"]), unit="s")
                except (TypeError, IndexError, KeyError, ValueError):
                    oldest = None
            if oldest is None or oldest >= week_end:
                short.append(sym)
                first.append(f"{sym}: no M1 bars in the week from {self.history_from.date()}")
            else:
                first.append(f"{sym}: from {oldest:%Y-%m-%d}")
            recent = self.mt5.copy_rates_from_pos(sym, tf, 0, 1)
            if recent is None or not len(recent):
                stale.append(f"{sym}: no bars")
        hint = " (set Tools > Options > Charts > Max bars in chart = Unlimited and restart MT5)"
        self._add(6, "History", WARN if short else PASS, "; ".join(first) + (hint if short else ""))
        self._add(7, "Live data", FAIL if stale else PASS, "; ".join(stale) or "latest M1 bar available")

    # 8
    def calendar(self, calendar_path: str | None) -> None:
        if calendar_path is None:
            self._add(8, "Calendar", WARN, "no calendar CSV configured yet (stage 2 adds the exporter)")
        else:
            self._add(8, "Calendar", PASS, f"loaded {calendar_path}")

    def _filling(self, info):
        """Filling type the symbol allows (bit 1 = FOK, bit 2 = IOC, else RETURN)."""
        mode = getattr(info, "filling_mode", 0)
        if mode & 1:
            return self.mt5.ORDER_FILLING_FOK
        if mode & 2:
            return self.mt5.ORDER_FILLING_IOC
        return self.mt5.ORDER_FILLING_RETURN

    # 9: would a 0.01-lot order with stop and target be accepted? (no order is sent)
    def order_check(self) -> None:
        notes, failed = [], False
        for sym in self.resolved.values():
            info, tick = self.mt5.symbol_info(sym), self.mt5.symbol_info_tick(sym)
            if info is None or tick is None:
                notes.append(f"{sym}: no price")
                failed = True
                continue
            dist = max(info.trade_stops_level, 10) * info.point * 30
            req = {
                "action": self.mt5.TRADE_ACTION_DEAL,
                "symbol": sym,
                "volume": info.volume_min,
                "type": self.mt5.ORDER_TYPE_BUY,
                "price": tick.ask,
                "sl": round(tick.ask - dist, info.digits),
                "tp": round(tick.ask + 2 * dist, info.digits),
                "magic": self.s.account.magic,
                "comment": "vzn order_check",
                "type_filling": self._filling(info),
                "type_time": self.mt5.ORDER_TIME_GTC,
            }
            res = self.mt5.order_check(req)
            ok = res is not None and res.retcode == 0
            failed |= not ok
            notes.append(
                f"{sym}: {'accepted' if ok else 'refused ' + str(getattr(res, 'comment', res))}"
                + (f", margin {res.margin:.2f}" if ok else "")
            )
        self._add(9, "Order check (no send)", FAIL if failed else PASS, "; ".join(notes) or "no symbols")

    def run(self, calendar_path: str | None = None) -> list[CheckResult]:
        try:
            if self.connect():
                self.symbols()
                self.server_clock()
                self.history_and_live()
                self.calendar(calendar_path)
                self.order_check()
        finally:
            self.mt5.shutdown()
        return self.results
