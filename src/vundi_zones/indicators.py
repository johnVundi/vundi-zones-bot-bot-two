"""Technical indicators. Only what the strategy uses."""

from __future__ import annotations

import pandas as pd


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Wilder average true range (same formula as Japheth's goldbot.blocks.atr)."""
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def value_at(series: pd.Series, close_times: pd.Series, t: pd.Timestamp) -> float:
    """Value of `series` for the last bar whose close time is <= t (NaN if none)."""
    ok = close_times <= t
    if not ok.any():
        return float("nan")
    return float(series[ok].iloc[-1])
