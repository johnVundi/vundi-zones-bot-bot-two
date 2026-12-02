"""M30 rejection trigger engine.

Ported from Japheth's gold-zone-bot (`goldbot/zonebot.py`, `ZoneTrigger.on_m30`, commit
23f2eb1) with his permission (2 Dec 2026); see NOTICE.md. Kept: zone death, the rejection
condition with the spread-aware touch for shorts, B limit / F stop orders, the strong-close
entry, one entry per setup, order validity cut short by the cutoff and news. Changed:
times are UTC (his were naive EAT), the default minimum is 2.0R (his 1.5R), and the plan
grading, DXY item 9, trend check and message formatting are not ported (stage 2 tests some
of them as pre-registered variants).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time

import pandas as pd

from .news import Calendar
from .zones import Zone


@dataclass(frozen=True)
class SignalRules:
    order_valid_min: int = 120
    stop_atr: float = 0.10  # stop buffer beyond the far edge, x H1 ATR
    death_atr: float = 0.25  # one close beyond the far edge by more than this kills the zone
    death_closes: int = 2  # ... or this many closes in a row beyond it
    min_r: float = 2.0  # target must be at least this many R from the entry
    strong_atr: float = 0.30  # close this far beyond the near edge -> enter at the close
    window_start_utc: time = time(23, 0)  # 02:00 EAT
    cutoff_utc: time = time(19, 0)  # 22:00 EAT: no new entries, orders cut here
    spread_touch: bool = True
    f_offset: dict = field(default_factory=lambda: {"XAUUSD": 0.10, "GBPUSD": 0.00002, "EURUSD": 0.00002})
    digits: dict = field(default_factory=lambda: {"XAUUSD": 2, "GBPUSD": 5, "EURUSD": 5})


def r_to(entry: float, stop: float, price: float | None, d: int) -> float | None:
    """Reward in R from entry to price for direction d (-1 short, +1 long)."""
    if price is None:
        return None
    risk = abs(entry - stop)
    return None if risk <= 0 else d * (price - entry) / risk


@dataclass
class Signal:
    zone: Zone
    time: pd.Timestamp  # M30 close time, UTC
    bar_high: float
    bar_low: float
    bar_close: float
    h1_atr: float
    stop: float
    b_entry: float  # limit at the near edge
    f_entry: float  # stop order beyond the rejection candle
    expiry: pd.Timestamp
    b_r: float | None
    f_r: float | None
    b_ok: bool
    f_ok: bool
    expiry_reason: str = ""
    blocked: str | None = None  # guard reason: logged, never traded
    notes: list = field(default_factory=list)
    strong_price: float | None = None
    strong: bool = False
    c_r: float | None = None
    c_ok: bool = False

    @property
    def mode(self) -> str:
        """'close' = enter at the M30 close; 'limit' = B limit with F as the alternative."""
        return "close" if self.strong and self.c_ok else "limit"

    @property
    def tradable(self) -> bool:
        if self.blocked is not None:
            return False
        return self.c_ok if self.mode == "close" else (self.b_ok or self.f_ok)


class ZoneTrigger:
    """Feed closed M30 candles of one instrument in time order."""

    def __init__(
        self,
        instrument: str,
        zones: list[Zone],
        rules: SignalRules | None = None,
        calendar: Calendar | None = None,
        target_fn=None,
    ):
        self.instrument = instrument.upper()
        self.rules = rules or SignalRules()
        self.calendar = calendar
        self.zones = [z for z in zones if z.instrument.upper() == self.instrument]
        # target_fn(zone, t) -> target price or None; when set, it replaces zone.main at the trigger
        self.target_fn = target_fn
        self.log: list[dict] = []

    def add_zones(self, zones: list[Zone]) -> None:
        known = {z.key for z in self.zones}
        self.zones += [z for z in zones if z.instrument.upper() == self.instrument and z.key not in known]

    # ---- guards
    def in_window(self, t: pd.Timestamp) -> bool:
        """Entry window crosses midnight UTC: from window_start to cutoff."""
        tod, a, b = t.time(), self.rules.window_start_utc, self.rules.cutoff_utc
        return (a <= tod or tod <= b) if a > b else (a <= tod <= b)

    def _cutoff_after(self, t: pd.Timestamp) -> pd.Timestamp:
        c = self.rules.cutoff_utc
        cut = t.normalize() + pd.Timedelta(hours=c.hour, minutes=c.minute)
        return cut if cut >= t else cut + pd.Timedelta(days=1)

    def blackout_reason(self, t: pd.Timestamp) -> str | None:
        if self.calendar is not None:
            ev = self.calendar.blackout_at(self.instrument, t)
            if ev is not None:
                return f"news blackout ({ev.currency} {ev.title} {ev.time:%H:%M} UTC)"
        return None

    def _expiry(self, t: pd.Timestamp) -> tuple[pd.Timestamp, str]:
        cands = [
            (t + pd.Timedelta(minutes=self.rules.order_valid_min), ""),
            (self._cutoff_after(t), "cutoff"),
        ]
        if self.calendar is not None:
            nb = self.calendar.next_blackout_start(self.instrument, t)
            if nb is not None:
                cands.append((nb, "news blackout"))
        return min(cands, key=lambda c: c[0])

    # ---- main step
    def on_m30(
        self,
        t: pd.Timestamp,
        high: float,
        low: float,
        close: float,
        h1_atr: float,
        ask_high: float | None = None,
    ) -> list[Signal]:
        """t = the candle's close time (UTC). ask_high = the bar's highest ask; a short zone
        also counts as tested when the ask reaches its near edge."""
        out: list[Signal] = []
        r = self.rules
        nd = r.digits.get(self.instrument, 5)
        for z in self.zones:
            if z.dead_at is not None or z.spent:
                continue
            if z.valid_from is not None and t <= z.valid_from:
                continue
            if z.valid_to is not None and t > z.valid_to:
                continue
            d = z.d
            past_far = -d * (close - z.far)  # > 0 when the close is beyond the far edge
            if past_far > 0:
                z.beyond_run += 1
                if z.beyond_run >= r.death_closes or past_far > r.death_atr * h1_atr:
                    z.dead_at = t
                    self.log.append(dict(time=t, zone=z.key, event="dead", close=close))
                else:
                    self.log.append(dict(time=t, zone=z.key, event="pierce", close=close))
                continue
            z.beyond_run = 0
            tested = high >= z.near if d < 0 else low <= z.near
            ask_only = d < 0 and not tested and r.spread_touch and ask_high is not None and ask_high >= z.near
            rejected = d * (close - z.near) > 0
            if not ((tested or ask_only) and rejected):
                continue
            if z.live_until is not None and t < z.live_until:
                self.log.append(dict(time=t, zone=z.key, event="repeat"))
                continue
            if self.target_fn is not None:
                z.main = self.target_fn(z, t)
            stop = z.stop if z.stop is not None else round(z.far - d * r.stop_atr * h1_atr, nd)
            b = z.near
            off = r.f_offset.get(self.instrument, 0.0)
            f = round(low - off if d < 0 else high + off, nd)
            rb, rf = r_to(b, stop, z.main, d), r_to(f, stop, z.main, d)
            b_ok = rb is not None and rb >= r.min_r
            f_ok = rf is not None and rf >= r.min_r and d * (stop - f) < 0
            expiry, why = self._expiry(t)
            sig = Signal(
                z, t, high, low, close, h1_atr, stop, b, f, expiry, rb, rf, b_ok, f_ok, expiry_reason=why
            )
            if ask_only:
                sig.notes.append(
                    f"touched on ask only: bid high {high} under near edge {z.near}, ask ~{ask_high}"
                )
            if h1_atr == h1_atr and h1_atr > 0:
                sig.strong_price = round(z.near + d * r.strong_atr * h1_atr, nd)
                sig.strong = d * (close - sig.strong_price) >= 0
            if sig.strong:
                sig.c_r = r_to(close, stop, z.main, d)
                sig.c_ok = sig.c_r is not None and sig.c_r >= r.min_r and d * (stop - close) < 0
                if not sig.c_ok:
                    sig.notes.append(f"strong close, but target under {r.min_r}R from the close: B/F instead")
            if z.main is None:
                sig.notes.append("zone has no target")
            if not self.in_window(t):
                sig.blocked = "outside the entry window"
            else:
                sig.blocked = self.blackout_reason(t)
            if sig.blocked is None and not (b_ok or f_ok) and sig.mode == "limit":
                sig.notes.append(f"target under {r.min_r}R from both B and F")
            if sig.tradable:
                if sig.mode == "close":
                    z.spent = True
                else:
                    z.live_until = sig.expiry
            self.log.append(
                dict(
                    time=t,
                    zone=z.key,
                    event="signal" if sig.tradable else "no-signal",
                    detail=sig.blocked or "; ".join(sig.notes) or sig.mode,
                )
            )
            out.append(sig)
        return out

    def filled(self, z: Zone) -> None:
        """An order of this setup filled: the zone is used."""
        z.spent, z.live_until = True, None
