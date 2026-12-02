"""Performance statistics in R."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..clock import trading_day


def summarise(trades: list, days_in_period: int | None = None, seed: int = 7) -> dict:
    if not trades:
        return {"n": 0}
    r = np.array([t.r for t in trades])
    wins, losses = r[r > 0], r[r < 0]
    eq = np.cumsum(r)
    dd = float(np.max(np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq))
    by_day = pd.Series(r, index=[trading_day(t.fill_time) for t in trades]).groupby(level=0).sum()
    streak = best = 0
    for x in r:
        streak = streak + 1 if x < 0 else 0
        best = max(best, streak)
    rng = np.random.default_rng(seed)
    boots = rng.choice(r, size=(5000, len(r)), replace=True).mean(axis=1)
    out = {
        "n": int(len(r)),
        "win_rate": float((r > 0).mean()),
        "expectancy_r": float(r.mean()),
        "ci90": [float(np.percentile(boots, 5)), float(np.percentile(boots, 95))],
        "profit_factor": float(wins.sum() / -losses.sum())
        if len(losses) and losses.sum() < 0
        else float("inf"),
        "avg_win_r": float(wins.mean()) if len(wins) else 0.0,
        "total_r": float(r.sum()),
        "max_drawdown_r": dd,
        "worst_day_r": float(by_day.min()),
        "max_losses_in_row": int(best),
    }
    if days_in_period:
        out["trades_per_day"] = len(r) / days_in_period
    return out


def breakdown(trades: list, key) -> dict:
    groups: dict = {}
    for t in trades:
        groups.setdefault(key(t), []).append(t)
    return {k: summarise(v) for k, v in sorted(groups.items())}
