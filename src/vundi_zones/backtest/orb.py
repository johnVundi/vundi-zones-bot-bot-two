"""Strategy v2: London opening-range breakout (experiments/london_orb_v2/PROTOCOL.md).

Adapted from the opening-range breakout in day-trader-skill (github.com/Jakeschincariol/
day-trader-skill, MIT): enter on the first close beyond the opening range, stop at the range
midpoint, flat by a fixed time. Target 2R (not the original 1R).
"""

from __future__ import annotations

from dataclasses import dataclass
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..indicators import atr, value_at
from ..market_data import resample
from ..news import Calendar
from .simulator import Trade, time_exit_after

LONDON = ZoneInfo("Europe/London")
RANGE_START = (8, 0)
RANGE_END = (8, 30)
TRIGGER_BY = (11, 0)
MIN_WIDTH_D1_ATR = 0.10
TARGET_R = 2.0


def london_utc(day: pd.Timestamp, hm: tuple[int, int]) -> pd.Timestamp:
    local = pd.Timestamp(day).normalize() + pd.Timedelta(hours=hm[0], minutes=hm[1])
    return local.tz_localize(LONDON).tz_convert("UTC").tz_localize(None)


def _manage(instrument, side, kind_time, entry, stop, target, bars_after, spr_after, sig_time, bar_len):
    """Walk bars after the entry bar: stop first if both are hit in one bar; time exit at 20:00 UTC."""
    d = 1 if side == "long" else -1
    risk = abs(entry - stop)
    t_exit = time_exit_after(sig_time)
    seg = bars_after[bars_after.index < t_exit]
    hi, lo, cl = seg["high"].values, seg["low"].values, seg["close"].values
    sp = spr_after[: len(seg)]
    times = seg.index
    for i in range(len(seg)):
        if d > 0:
            stop_hit, tgt_hit = lo[i] <= stop, hi[i] >= target
        else:
            stop_hit, tgt_hit = hi[i] + sp[i] >= stop, lo[i] + sp[i] <= target
        if stop_hit:
            return Trade(
                instrument,
                f"orb:{sig_time:%Y%m%d}",
                "orb",
                side,
                sig_time,
                "C",
                entry,
                stop,
                target,
                kind_time,
                times[i],
                stop,
                "stop",
                d * (stop - entry) / risk,
                risk,
            )
        if tgt_hit:
            return Trade(
                instrument,
                f"orb:{sig_time:%Y%m%d}",
                "orb",
                side,
                sig_time,
                "C",
                entry,
                stop,
                target,
                kind_time,
                times[i],
                target,
                "target",
                d * (target - entry) / risk,
                risk,
            )
    if len(seg) == 0:
        return None
    exit_px = cl[-1] + (sp[-1] if d < 0 else 0.0)
    return Trade(
        instrument,
        f"orb:{sig_time:%Y%m%d}",
        "orb",
        side,
        sig_time,
        "C",
        entry,
        stop,
        target,
        kind_time,
        times[-1] + bar_len,
        exit_px,
        "time",
        d * (exit_px - entry) / risk,
        risk,
    )


@dataclass
class Setup:
    """One day's opening-range breakout for one instrument (shared by backtest and live)."""

    instrument: str
    day: pd.Timestamp
    side: str  # "long" or "short"
    trigger_open: pd.Timestamp
    trigger_time: pd.Timestamp  # close time of the first M15 close beyond the range
    close: float
    range_high: float
    range_low: float
    blocked: str | None = None

    @property
    def stop(self) -> float:
        return (self.range_high + self.range_low) / 2


def prepare(bars: pd.DataFrame):
    bar_len = (
        pd.Timedelta(np.median(np.diff(bars.index.values))) if len(bars) > 1 else pd.Timedelta(minutes=15)
    )
    m15 = resample(bars, "M15") if bar_len < pd.Timedelta(minutes=15) else bars.copy()
    if "close_time" not in m15:
        m15["close_time"] = m15.index + max(bar_len, pd.Timedelta(minutes=15))
    d1 = resample(bars, "D")
    return m15, d1, atr(d1, 14), bar_len


def find_setups(
    instrument: str,
    m15: pd.DataFrame,
    d1: pd.DataFrame,
    d1_atr: pd.Series,
    calendar: Calendar | None = None,
    closed_by: pd.Timestamp | None = None,
) -> list[Setup]:
    """The protocol's trigger for every weekday; with closed_by, only bars closed by then are used."""
    if closed_by is not None:
        m15 = m15[m15["close_time"] <= closed_by]
    out = []
    for day_start, row in d1.iterrows():
        day = pd.Timestamp(row["day"])
        if day.day_of_week >= 5:
            continue
        r0, r1, by = london_utc(day, RANGE_START), london_utc(day, RANGE_END), london_utc(day, TRIGGER_BY)
        rng = m15[(m15.index >= r0) & (m15.index < r1)]
        if len(rng) == 0 or rng["close_time"].iloc[-1] > r1 or rng.index[-1] + pd.Timedelta(minutes=15) < r1:
            continue
        hi, lo = float(rng["high"].max()), float(rng["low"].min())
        datr = value_at(d1_atr, d1["close_time"], day_start)
        if datr != datr or (hi - lo) < MIN_WIDTH_D1_ATR * datr:
            continue
        after = m15[(m15.index >= r1) & (m15["close_time"] <= by)]
        for t_open, bar in after.iterrows():
            side = "long" if bar.close > hi else "short" if bar.close < lo else None
            if side is None:
                continue
            t = bar.close_time
            blocked = None
            if calendar is not None:
                ev = calendar.blackout_at(instrument, t)
                if ev is not None:
                    blocked = f"news blackout ({ev.title})"
            out.append(Setup(instrument, day, side, t_open, t, float(bar.close), hi, lo, blocked))
            break  # first close beyond the range only
    return out


def orb_trades(
    instrument: str, bars: pd.DataFrame, calendar: Calendar | None = None, cost: float = 1.0
) -> list[Trade]:
    """All v2 trades for one instrument, before portfolio limits. `bars` are base bars (M15 or M1)."""
    if bars.empty:
        return []
    m15, d1, d1_atr, bar_len = prepare(bars)
    spread = np.nan_to_num(m15["spread"].values, nan=0.0) * cost
    out = []
    for st in find_setups(instrument, m15, d1, d1_atr, calendar):
        if st.blocked:
            continue
        i = m15.index.get_loc(st.trigger_open)
        entry = st.close + (spread[i] if st.side == "long" else 0.0)
        mid = st.stop
        risk = abs(entry - mid)
        if risk <= 0 or (st.side == "long" and entry <= mid) or (st.side == "short" and entry >= mid):
            continue
        target = entry + TARGET_R * risk if st.side == "long" else entry - TARGET_R * risk
        t = st.trigger_time
        tr = _manage(
            instrument,
            st.side,
            t,
            entry,
            mid,
            target,
            m15.iloc[i + 1 :],
            spread[i + 1 :],
            t,
            max(bar_len, pd.Timedelta(minutes=15)),
        )
        if tr is not None:
            out.append(tr)
    return out
