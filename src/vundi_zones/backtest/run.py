"""Backtest runner: zones -> M30 trigger -> M1 fills -> portfolio limits -> metrics.

The development period is the first 70% of the data by time; the held-out period is the rest.
A development run never loads bars after the split. The held-out run is used once (protocol).
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ..indicators import atr
from ..market_data import load_m1_csv, resample
from ..news import Calendar
from ..signals import SignalRules, ZoneTrigger
from ..zone_builder import TargetFinder, asia_range_zones, daily_levels, swing_zones, value_area_zones
from .metrics import breakdown, summarise
from .orb import orb_trades
from .portfolio import Limits, apply_limits
from .simulator import simulate

DEV_FRACTION = 0.70
SPREAD_CAP_MEDIAN = 1.5


def load_symbol(data_dir: str, logical: str, rule: str, timeframe: str = "M1") -> pd.DataFrame:
    """Base bars (M1 or M15) in UTC. Everything else is built from them."""
    meta = json.loads((Path(data_dir) / f"{logical}_{timeframe}.json").read_text())
    return load_m1_csv(
        str(Path(data_dir) / f"{logical}_{timeframe}.csv"), "server", rule, point=meta["point"]
    )


def split_time(frames: dict[str, pd.DataFrame]) -> pd.Timestamp:
    start = max(f.index[0] for f in frames.values())
    end = min(f.index[-1] for f in frames.values())
    return (start + (end - start) * DEV_FRACTION).normalize()


def signals_for(
    instrument: str,
    m1: pd.DataFrame,
    calendar: Calendar | None,
    rules: SignalRules,
    strategy: str = "v0",
    plan_zones: list | None = None,
    closed_by: pd.Timestamp | None = None,
):
    m30, h1, d1 = resample(m1, "M30"), resample(m1, "H1"), resample(m1, "D")
    h1_atr, d1_atr = atr(h1, 14), atr(d1, 14)
    if strategy == "plan":  # zones written by a person; each carries its target
        levels = []
        zones = [z for z in (plan_zones or []) if z.instrument == instrument]
    elif strategy == "asia_fade":
        levels = []
        zones = asia_range_zones(instrument, m1, h1, h1_atr, d1, d1_atr)
    elif strategy == "v0":
        levels = daily_levels(m1, d1)
        zones = value_area_zones(instrument, levels, m1, h1, h1_atr) + swing_zones(
            instrument, h1, h1_atr, d1, d1_atr
        )
    else:
        raise ValueError(f"unknown strategy {strategy}")
    pending = sorted(zones, key=lambda z: z.valid_from)
    cap = SPREAD_CAP_MEDIAN * float(m1["spread"].median())
    ask_hi = (m1["high"] + m1["spread"].clip(upper=cap).fillna(0)).resample("30min").max()
    trig = ZoneTrigger(instrument, [], rules, calendar)
    if strategy == "v0":  # v1 zones carry their own target
        trig.target_fn = TargetFinder(levels, trig.zones)
    h1_close = h1["close_time"].values
    atr_vals = h1_atr.values
    out, k, j = [], 0, -1
    if closed_by is not None:
        m30 = m30[m30["close_time"] <= closed_by]
    for t_open, bar in m30.iterrows():
        t = bar.close_time
        while k < len(pending) and pending[k].valid_from < t:
            trig.zones.append(pending[k])
            k += 1
        trig.zones[:] = [
            z
            for z in trig.zones
            if z.dead_at is None and not z.spent and (z.valid_to is None or z.valid_to >= t)
        ]
        while j + 1 < len(h1_close) and h1_close[j + 1] <= t:
            j += 1
        a = atr_vals[j] if j >= 0 else float("nan")
        if a != a:
            continue
        out += trig.on_m30(t, bar.high, bar.low, bar.close, float(a), float(ask_hi.get(t_open, float("nan"))))
    return [s for s in out if s.tradable]


def run(
    data_dir: str,
    symbols: list[str],
    period: str,
    rule: str = "EU",
    calendar_path: str | None = None,
    cost: float = 1.0,
    rules: SignalRules | None = None,
    out_dir: str | None = None,
    timeframe: str = "M1",
    strategy: str = "v0",
) -> dict:
    rules = rules or SignalRules()
    calendar = Calendar.from_csv(calendar_path) if calendar_path else None
    frames = {s: load_symbol(data_dir, s, rule, timeframe) for s in symbols}
    split = split_time(frames)
    trades = []
    for s, m1 in frames.items():
        if period == "dev":
            m1 = m1[m1.index < split]
        if strategy == "orb":
            produced = orb_trades(s, m1, calendar, cost)
        else:
            produced = [
                tr
                for sig in signals_for(s, m1, calendar, rules, strategy)
                if (tr := simulate(sig, m1, cost=cost)) is not None
            ]
        trades += [tr for tr in produced if period == "dev" or tr.signal_time >= split]
    decisions = apply_limits(trades, Limits())
    taken = [d.trade for d in decisions if d.taken]
    refused: dict[str, int] = {}
    for d in decisions:
        if not d.taken:
            refused[d.reason] = refused.get(d.reason, 0) + 1
    lo = min(f.index[0] for f in frames.values()) if period == "dev" else split
    hi = split if period == "dev" else min(f.index[-1] for f in frames.values())
    weekdays = int(pd.bdate_range(lo, hi).size)
    result = {
        "period": period,
        "from": str(lo),
        "to": str(hi),
        "split": str(split),
        "cost_factor": cost,
        "rule": rule,
        "base_timeframe": timeframe,
        "strategy": strategy,
        "min_r": rules.min_r,
        "candidates": len(trades),
        "refused": refused,
        "all": summarise(taken, weekdays),
        "by_symbol": breakdown(taken, lambda t: t.instrument),
        "by_source": breakdown(taken, lambda t: t.source),
        "by_year": breakdown(taken, lambda t: t.fill_time.year),
    }
    if out_dir:
        p = Path(out_dir)
        p.mkdir(parents=True, exist_ok=True)
        (p / f"{strategy}-{period}-{timeframe}-cost{cost:g}.json").write_text(
            json.dumps(result, indent=2, default=str)
        )
        pd.DataFrame([t.__dict__ for t in taken]).to_csv(
            p / f"{strategy}-{period}-{timeframe}-cost{cost:g}-trades.csv", index=False
        )
    return result
