"""Order engine (stage 4, ADR 0004): London opening-range breakout on Bot 2's DEMO account.

Every new order passes, in this order: demo/account guard, stop file, signal checks (not blocked,
not stale, not already traded), risk gate (one position per symbol, no GBPUSD+EURUSD same
direction, day stop, losses in a row), price drift, sizing (never rounded up to the minimum lot),
broker `order_check`, then `order_send` with stop and target attached. With execution disabled the
same decisions are journaled and nothing is sent.

Open positions get server-side stop and target; the engine closes any still open at 20:00 UTC.
Journal: .artifacts/vzn-demo/exec/journal.jsonl (append-only).
"""

from __future__ import annotations

import json
import math
from datetime import UTC
from pathlib import Path

import pandas as pd

from .backtest.orb import TARGET_R, Setup, find_setups, prepare
from .backtest.simulator import time_exit_after
from .clock import day_start_utc, server_to_utc, trading_day
from .config import Settings
from .market_data import rates_to_frame
from .news import Calendar

DEMO = 0
DONE = 10009  # TRADE_RETCODE_DONE
CHECK_OK = 0
BREAKEVEN_R = 0.05
M15_BARS = 2500  # ~5 weeks: enough for D1 ATR(14)


def tag(day: pd.Timestamp, symbol: str) -> str:
    return f"vzn orb {pd.Timestamp(day):%Y%m%d} {symbol}"


class Executor:
    def __init__(
        self,
        mt5,
        settings: Settings,
        symbols: dict[str, str],
        journal_dir: str,
        stop_file: str,
        calendar: Calendar | None = None,
    ):
        self.mt5, self.s, self.symbols = mt5, settings, symbols
        self.journal = Path(journal_dir) / "journal.jsonl"
        self.stop_file = Path(stop_file)
        self.calendar = calendar
        self.rule = settings.server_dst_rule

    # ------------------------------------------------------------------ journal
    def log(self, event: str, **kw) -> dict:
        row = {"event": event, **kw}
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        with self.journal.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")
        return row

    def _journaled(self, event: str, key: str) -> bool:
        if not self.journal.exists():
            return False
        for line in self.journal.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get("event") == event and r.get("tag") == key:
                    return True
        return False

    # ------------------------------------------------------------------ guards and state
    def guard(self) -> str | None:
        """Reason to refuse any order, or None. Checked before every send."""
        a = self.s.account
        acc = self.mt5.account_info()
        if acc is None:
            return "terminal not logged in"
        if acc.login in a.forbidden_logins or acc.login != a.login:
            return f"wrong account {acc.login}"
        if acc.trade_mode != DEMO:
            return "not a demo account"
        term = self.mt5.terminal_info()
        if term is None or not getattr(term, "trade_allowed", False):
            return "Algo Trading is off in the terminal"
        return None

    def my_positions(self) -> list:
        return [p for p in (self.mt5.positions_get() or []) if p.magic == self.s.account.magic]

    def closed_results(self, now: pd.Timestamp) -> list[tuple[pd.Timestamp, float, str]]:
        """(close time UTC, result in R, comment) of today's closed positions, oldest first."""
        start = day_start_utc(trading_day(now))
        frm = (start - pd.Timedelta(days=1)).to_pydatetime().replace(tzinfo=UTC)
        to = (now + pd.Timedelta(days=1)).to_pydatetime().replace(tzinfo=UTC)
        deals = [d for d in (self.mt5.history_deals_get(frm, to) or []) if d.magic == self.s.account.magic]
        by_pos: dict[int, dict] = {}
        for d in deals:
            p = by_pos.setdefault(d.position_id, {"usd": 0.0, "closed": None, "comment": ""})
            p["usd"] += d.profit + getattr(d, "commission", 0.0) + getattr(d, "swap", 0.0)
            if d.entry == 0:  # DEAL_ENTRY_IN
                p["comment"] = d.comment
            else:
                p["closed"] = server_to_utc(pd.DatetimeIndex([pd.Timestamp(d.time, unit="s")]), self.rule)[0]
        rows = [
            (p["closed"], p["usd"] / self.s.risk.risk_per_trade_usd, p["comment"])
            for p in by_pos.values()
            if p["closed"] is not None and p["closed"] >= start
        ]
        return sorted(rows)

    def traded_today(self, day: pd.Timestamp, symbol: str, now: pd.Timestamp) -> bool:
        key = tag(day, symbol)
        if self._journaled("sent", key):
            return True
        if any(getattr(p, "comment", "").startswith(key) for p in self.my_positions()):
            return True
        return any(c.startswith(key) for _, _, c in self.closed_results(now))

    # ------------------------------------------------------------------ decision
    def decide(self, st: Setup, now: pd.Timestamp) -> dict:
        """Order request (dict) or a refusal {'refused': reason}."""
        sym = self.symbols[st.instrument]
        e = self.s.execution
        if st.blocked:
            return {"refused": st.blocked}
        if now - st.trigger_time > pd.Timedelta(minutes=e.max_entry_delay_min):
            return {"refused": f"signal older than {e.max_entry_delay_min:g} min"}
        if self.stop_file.exists():
            return {"refused": f"stop file {self.stop_file} present"}
        if self.traded_today(st.day, st.instrument, now):
            return {"refused": "already traded this symbol today"}
        mine = self.my_positions()
        names = {v: k for k, v in self.symbols.items()}
        open_logical = [(names.get(p.symbol, p.symbol), "long" if p.type == 0 else "short") for p in mine]
        if any(s == st.instrument for s, _ in open_logical):
            return {"refused": "position open on symbol"}
        if st.instrument in ("EURUSD", "GBPUSD") and any(
            s in ("EURUSD", "GBPUSD") and side == st.side for s, side in open_logical
        ):
            return {"refused": "GBPUSD/EURUSD same direction"}
        closed = self.closed_results(now)
        r = self.s.risk
        day_r = sum(x for _, x, _ in closed)
        if day_r * r.risk_per_trade_usd <= -r.daily_loss_stop_usd + 1e-9:
            return {"refused": f"day stop ({day_r:.2f}R today)"}
        run = 0
        for _, x, _ in closed:
            run = run + 1 if x < -BREAKEVEN_R else 0
        if run >= r.max_consecutive_losses:
            return {"refused": f"{run} losses in a row today"}
        tick, info = self.mt5.symbol_info_tick(sym), self.mt5.symbol_info(sym)
        if tick is None or info is None:
            return {"refused": "no price"}
        price = tick.ask if st.side == "long" else tick.bid
        stop = round(st.stop, info.digits)
        risk = abs(price - stop)
        if (st.side == "long" and price <= stop) or (st.side == "short" and price >= stop):
            return {"refused": "price already through the stop"}
        planned = abs(st.close - stop)
        if abs(price - st.close) > e.max_drift_risk * planned:
            return {"refused": f"price drifted {abs(price - st.close):.5g} from the signal close"}
        lots = r.risk_per_trade_usd / (risk * info.trade_contract_size)
        volume = math.floor(lots / info.volume_step + 1e-9) * info.volume_step
        if volume < info.volume_min:
            return {
                "refused": f"size below minimum lot (0.01 lot risks "
                f"${risk * info.trade_contract_size * info.volume_min:.2f} > ${r.risk_per_trade_usd:g})"
            }
        volume = round(min(volume, info.volume_max), 2)
        target = round(price + TARGET_R * risk if st.side == "long" else price - TARGET_R * risk, info.digits)
        filling = (
            self.mt5.ORDER_FILLING_FOK
            if info.filling_mode & 1
            else self.mt5.ORDER_FILLING_IOC
            if info.filling_mode & 2
            else self.mt5.ORDER_FILLING_RETURN
        )
        return {
            "action": self.mt5.TRADE_ACTION_DEAL,
            "symbol": sym,
            "volume": volume,
            "type": self.mt5.ORDER_TYPE_BUY if st.side == "long" else self.mt5.ORDER_TYPE_SELL,
            "price": price,
            "sl": stop,
            "tp": target,
            "deviation": 20,
            "magic": self.s.account.magic,
            "comment": tag(st.day, st.instrument),
            "type_time": self.mt5.ORDER_TIME_GTC,
            "type_filling": filling,
        }

    # ------------------------------------------------------------------ actions
    def place(self, st: Setup, now: pd.Timestamp) -> dict:
        key = tag(st.day, st.instrument)
        why = self.guard()
        if why:
            return self.log("refused", tag=key, time=now, reason=why)
        req = self.decide(st, now)
        if "refused" in req:
            return self.log("refused", tag=key, time=now, side=st.side, reason=req["refused"])
        chk = self.mt5.order_check(req)
        if chk is None or chk.retcode != CHECK_OK:
            return self.log(
                "refused",
                tag=key,
                time=now,
                reason=f"order_check: {getattr(chk, 'comment', chk)}",
                request=req,
            )
        if not self.s.execution.enabled:
            return self.log("dry_run", tag=key, time=now, side=st.side, request=req)
        res = self.mt5.order_send(req)
        if res is None or res.retcode != DONE:
            return self.log(
                "send_failed",
                tag=key,
                time=now,
                request=req,
                retcode=getattr(res, "retcode", None),
                comment=getattr(res, "comment", None),
            )
        return self.log(
            "sent",
            tag=key,
            time=now,
            side=st.side,
            request=req,
            order=res.order,
            price=getattr(res, "price", None),
            volume=getattr(res, "volume", None),
        )

    def time_exits(self, now: pd.Timestamp) -> list[dict]:
        out = []
        for p in self.my_positions():
            opened = server_to_utc(pd.DatetimeIndex([pd.Timestamp(p.time, unit="s")]), self.rule)[0]
            if now < time_exit_after(opened):
                continue
            if not self.s.execution.enabled:
                out.append(self.log("dry_run_close", tag=p.comment, time=now, ticket=p.ticket))
                continue
            tick = self.mt5.symbol_info_tick(p.symbol)
            info = self.mt5.symbol_info(p.symbol)
            long_ = p.type == 0
            req = {
                "action": self.mt5.TRADE_ACTION_DEAL,
                "symbol": p.symbol,
                "volume": p.volume,
                "type": self.mt5.ORDER_TYPE_SELL if long_ else self.mt5.ORDER_TYPE_BUY,
                "position": p.ticket,
                "price": tick.bid if long_ else tick.ask,
                "deviation": 20,
                "magic": self.s.account.magic,
                "comment": "vzn time exit",
                "type_time": self.mt5.ORDER_TIME_GTC,
                "type_filling": self.mt5.ORDER_FILLING_FOK
                if info.filling_mode & 1
                else self.mt5.ORDER_FILLING_IOC,
            }
            res = self.mt5.order_send(req)
            ok = res is not None and res.retcode == DONE
            out.append(
                self.log(
                    "time_exit" if ok else "time_exit_failed",
                    tag=p.comment,
                    time=now,
                    ticket=p.ticket,
                    retcode=getattr(res, "retcode", None),
                )
            )
        return out

    def step(self, now: pd.Timestamp) -> list[dict]:
        """One pass: time exits first, then today's new setups."""
        events = self.time_exits(now)
        today = trading_day(now)
        for logical, sym in self.symbols.items():
            rates = self.mt5.copy_rates_from_pos(sym, self.mt5.TIMEFRAME_M15, 0, M15_BARS)
            info = self.mt5.symbol_info(sym)
            bars = rates_to_frame(rates if rates is not None else [], self.rule, getattr(info, "point", 0.0))
            bars = bars[bars.index + pd.Timedelta(minutes=15) <= now]  # closed bars only
            if len(bars) < 300:
                continue
            m15, d1, d1_atr, _ = prepare(bars)
            for st in find_setups(logical, m15, d1, d1_atr, self.calendar, closed_by=now):
                if st.day != today:
                    continue
                key = tag(st.day, logical)
                if (
                    self._journaled("sent", key)
                    or self._journaled("refused", key)
                    or self._journaled("dry_run", key)
                ):
                    continue  # decided once per symbol per day
                events.append(self.place(st, now))
        return events
