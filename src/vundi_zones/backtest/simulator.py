"""Fill simulation for one signal on base bars (M1, or M15 when M1 history is too short).

Bars are bid prices; a buy fills and a short exits at the ask (bid + bar spread x cost factor).
Fill rules adapted from Japheth's goldbot/zonereplay.py `sim_order` (see NOTICE.md):
- B limit fills when price trades at or through it; F stop when price trades through it.
- If B and F would both fill in the same M1 bar, F (the worse price) is assumed.
- Before a fill, the setup is cancelled if the target trades first or the orders expire.
- After a fill: if stop and target are both inside one M1 bar, the stop is assumed (no target
  on the fill bar if the stop is also hit there).
- Open trades are closed at the time exit (20:00 UTC, before the daily rollover) at the bar close.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..signals import Signal

TIME_EXIT_HOUR_UTC = 20


@dataclass
class Trade:
    instrument: str
    zone: str
    source: str
    side: str
    signal_time: pd.Timestamp
    kind: str  # "C" close entry, "B" limit, "F" stop order
    entry: float
    stop: float
    target: float
    fill_time: pd.Timestamp
    exit_time: pd.Timestamp
    exit: float
    exit_reason: str  # "target", "stop", "time"
    r: float  # result in R after spread, risk = |planned entry - stop|
    risk_price: float


def _bar_len(times: pd.DatetimeIndex) -> pd.Timedelta:
    if len(times) < 2:
        return pd.Timedelta(minutes=1)
    return pd.Timedelta(np.median(np.diff(times.values)))


def time_exit_after(t: pd.Timestamp) -> pd.Timestamp:
    ex = t.normalize() + pd.Timedelta(hours=TIME_EXIT_HOUR_UTC)
    return ex if ex > t else ex + pd.Timedelta(days=1)


def simulate(sig: Signal, m1: pd.DataFrame, cost: float = 1.0, default_spread: float = 0.0) -> Trade | None:
    """Return the trade the signal produced, or None (expired, cancelled, never filled)."""
    z = sig.zone
    d = z.d
    target = z.main
    if target is None:
        return None
    t_exit = time_exit_after(sig.time)
    seg = m1[(m1.index >= sig.time) & (m1.index < t_exit)]
    if seg.empty:
        return None
    hi, lo, cl = seg["high"].values, seg["low"].values, seg["close"].values
    spr = np.nan_to_num(seg["spread"].values, nan=default_spread) * cost
    times = seg.index
    stop = sig.stop
    if sig.mode == "close":
        entry = sig.bar_close + (spr[0] if d > 0 else 0.0)
        kind, fill_i = "C", 0
    else:
        fill_i = None
        for i in range(len(seg)):
            if times[i] >= sig.expiry:
                return None
            ask_hi, ask_lo = hi[i] + spr[i], lo[i] + spr[i]
            if (ask_lo <= target) if d < 0 else (hi[i] >= target):
                return None  # target traded before any fill
            if d < 0:
                b_hit = sig.b_ok and hi[i] >= sig.b_entry
                f_hit = sig.f_ok and lo[i] <= sig.f_entry
            else:
                b_hit = sig.b_ok and ask_lo <= sig.b_entry
                f_hit = sig.f_ok and ask_hi >= sig.f_entry
            if f_hit:
                kind, entry, fill_i = "F", sig.f_entry, i
            elif b_hit:
                kind, entry, fill_i = "B", sig.b_entry, i
            if fill_i is not None:
                break
        if fill_i is None:
            return None
    risk = abs(entry - stop)
    if risk <= 0:
        return None
    for i in range(fill_i, len(seg)):
        a_hi, a_lo = hi[i] + spr[i], lo[i] + spr[i]
        stop_hit = (a_hi >= stop) if d < 0 else (lo[i] <= stop)
        if stop_hit:
            return Trade(
                z.instrument,
                z.key,
                z.source,
                z.side,
                sig.time,
                kind,
                entry,
                stop,
                target,
                times[fill_i],
                times[i],
                stop,
                "stop",
                d * (stop - entry) / risk,
                risk,
            )
        if i == fill_i and kind != "C":
            continue  # no target on the fill bar
        tgt_hit = (a_lo <= target) if d < 0 else (hi[i] >= target)
        if tgt_hit:
            return Trade(
                z.instrument,
                z.key,
                z.source,
                z.side,
                sig.time,
                kind,
                entry,
                stop,
                target,
                times[fill_i],
                times[i],
                target,
                "target",
                d * (target - entry) / risk,
                risk,
            )
    last = len(seg) - 1
    exit_px = cl[last] + (spr[last] if d < 0 else 0.0)
    return Trade(
        z.instrument,
        z.key,
        z.source,
        z.side,
        sig.time,
        kind,
        entry,
        stop,
        target,
        times[fill_i],
        times[last] + _bar_len(times),
        exit_px,
        "time",
        d * (exit_px - entry) / risk,
        risk,
    )
