"""Strategy v2: London opening-range breakout (experiments/london_orb_v2/PROTOCOL.md).

Adapted from the opening-range breakout in day-trader-skill (github.com/Jakeschincariol/
day-trader-skill, MIT): enter on the first close beyond the opening range, stop at the range
midpoint, flat by a fixed time. Target 2R (not the original 1R).
"""

from __future__ import annotations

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


def orb_trades(
    instrument: str, bars: pd.DataFrame, calendar: Calendar | None = None, cost: float = 1.0
) -> list[Trade]:
    """All v2 trades for one instrument, before portfolio limits. `bars` are base bars (M15 or M1)."""
    if bars.empty:
        return []
    bar_len = (
        pd.Timedelta(np.median(np.diff(bars.index.values))) if len(bars) > 1 else pd.Timedelta(minutes=15)
    )
    m15 = resample(bars, "M15") if bar_len < pd.Timedelta(minutes=15) else bars.copy()
    if "close_time" not in m15:
        m15["close_time"] = m15.index + bar_len
    d1 = resample(bars, "D")
    d1_atr = atr(d1, 14)
    spread = np.nan_to_num(m15["spread"].values, nan=0.0) * cost
    out = []
    for day_start, row in d1.iterrows():
        day = pd.Timestamp(row["day"])
        if day.day_of_week >= 5:
            continue
        r0, r1, by = london_utc(day, RANGE_START), london_utc(day, RANGE_END), london_utc(day, TRIGGER_BY)
        rng = m15[(m15.index >= r0) & (m15.index < r1)]
        if len(rng) == 0 or rng["close_time"].iloc[-1] > r1:
            continue
        hi, lo = float(rng["high"].max()), float(rng["low"].min())
        datr = value_at(d1_atr, d1["close_time"], day_start)
        if datr != datr or (hi - lo) < MIN_WIDTH_D1_ATR * datr:
            continue
        mid = (hi + lo) / 2
        after = m15[(m15.index >= r1) & (m15["close_time"] <= by)]
        for t_open, bar in after.iterrows():
            side = "long" if bar.close > hi else "short" if bar.close < lo else None
            if side is None:
                continue
            t = bar.close_time
            if calendar is not None and calendar.blackout_at(instrument, t) is not None:
                break  # no trade that day for this symbol
            i = m15.index.get_loc(t_open)
            entry = float(bar.close) + (spread[i] if side == "long" else 0.0)
            risk = abs(entry - mid)
            if risk <= 0 or (side == "long" and entry <= mid) or (side == "short" and entry >= mid):
                break
            target = entry + TARGET_R * risk if side == "long" else entry - TARGET_R * risk
            tr = _manage(
                instrument, side, t, entry, mid, target, m15.iloc[i + 1 :], spread[i + 1 :], t, bar_len
            )
            if tr is not None:
                out.append(tr)
            break  # first close beyond the range only
    return out
