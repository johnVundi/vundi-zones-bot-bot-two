"""Bars: loading, conversion to UTC, timeframe building and the MT5 bar source.

Frames are indexed by candle OPEN time (naive UTC) and carry a `close_time` column.
Columns: open, high, low, close, volume (tick volume), spread (price units).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .clock import NEW_YORK, server_to_utc

TF_MINUTES = {"M1": 1, "M15": 15, "M30": 30, "H1": 60, "H4": 240}
COLUMNS = ["open", "high", "low", "close", "volume", "spread"]
_AGG = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum", "spread": "mean"}


def _normalise(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="first")]
    if "tick_volume" in df and "volume" not in df:
        df = df.rename(columns={"tick_volume": "volume"})
    if "volume" not in df:
        df["volume"] = 1.0
    if "spread" not in df:
        df["spread"] = np.nan
    df.index.name = "time"
    return df[COLUMNS].astype(float)


def load_m1_csv(
    path: str, clock: str = "server", rule: str = "EU", point: float | None = None
) -> pd.DataFrame:
    """Load M1 bars (columns time, open, high, low, close[, tick_volume, spread]).

    clock: "server" (MT5 server time) or "utc". If `point` is given, a spread column in
    points (as MT5 stores it) is converted to price units.
    """
    df = pd.read_csv(path)
    df["time"] = pd.to_datetime(df["time"])
    df = df.set_index("time")
    if clock == "server":
        df.index = server_to_utc(df.index, rule)
    elif clock != "utc":
        raise ValueError("clock must be 'server' or 'utc'")
    if point is not None and "spread" in df:
        df["spread"] = df["spread"] * point
    return _normalise(df)


def _ny_day_labels(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    ny = index.tz_localize("UTC").tz_convert(NEW_YORK)
    return (ny + pd.Timedelta(hours=7)).tz_localize(None).normalize()


def _ny_day_start(labels: pd.DatetimeIndex) -> pd.DatetimeIndex:
    start = labels - pd.Timedelta(days=1) + pd.Timedelta(hours=17)
    return start.tz_localize(NEW_YORK).tz_convert("UTC").tz_localize(None)


def resample(m1: pd.DataFrame, tf: str) -> pd.DataFrame:
    """Build a timeframe from M1 bars. "D" is the forex day (New York 17:00 to 17:00);
    its index is the day's UTC start and `day` holds the label."""
    if tf == "M1":
        out = m1.copy()
        out["close_time"] = out.index + pd.Timedelta(minutes=1)
        return out
    if tf == "D":
        labels = _ny_day_labels(m1.index)
        out = m1.groupby(labels).agg(_AGG).dropna(subset=["open"])
        days = pd.DatetimeIndex(out.index)
        out.index = _ny_day_start(days)
        out.index.name = "time"
        out["close_time"] = _ny_day_start(days + pd.Timedelta(days=1))
        out["day"] = days
        return out
    minutes = TF_MINUTES[tf]
    out = m1.resample(f"{minutes}min", label="left", closed="left").agg(_AGG).dropna(subset=["open"])
    out["close_time"] = out.index + pd.Timedelta(minutes=minutes)
    return out


def rates_to_frame(rates, rule: str = "EU", point: float = 0.0) -> pd.DataFrame:
    """Convert an MT5 `copy_rates_*` array (server time in seconds) to a UTC frame."""
    df = pd.DataFrame(rates)
    if df.empty:
        return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([], name="time"))
    df["time"] = pd.to_datetime(df["time"], unit="s")
    df = df.set_index("time")
    df.index = server_to_utc(df.index, rule)
    if "spread" in df:
        df["spread"] = df["spread"].astype(float) * point
    return _normalise(df)


class MT5Bars:
    """Read-only bar source over an attached MT5 gateway (the MetaTrader5 module or a fake)."""

    def __init__(self, mt5, rule: str = "EU"):
        self.mt5, self.rule = mt5, rule

    def m1_range(self, symbol: str, start_utc: pd.Timestamp, end_utc: pd.Timestamp) -> pd.DataFrame:
        info = self.mt5.symbol_info(symbol)
        point = getattr(info, "point", 0.0) if info else 0.0
        # MT5 takes server-time datetimes; widen by 3 h each side, then trim in UTC
        rates = self.mt5.copy_rates_range(
            symbol,
            self.mt5.TIMEFRAME_M1,
            (start_utc + pd.Timedelta(hours=-1)).to_pydatetime(),
            (end_utc + pd.Timedelta(hours=4)).to_pydatetime(),
        )
        df = rates_to_frame(rates if rates is not None else [], self.rule, point)
        return df[(df.index >= start_utc) & (df.index < end_utc)]
