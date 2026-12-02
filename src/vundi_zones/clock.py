"""Time handling. Every timestamp inside the bot is naive UTC.

- Broker bars arrive in MT5 *server* time (UTC+2 in winter, UTC+3 in summer, switching on
  the EU or US daylight-saving dates); `server_to_utc` converts them.
- The trading day runs from New York 17:00 to New York 17:00 (the forex day and the
  broker's daily candle). A day is labelled by the date it ends on.
- EAT and China time are for display only.
- A candle may be used only once its close time is at or before "now" (`closed_only`).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

NEW_YORK = ZoneInfo("America/New_York")
_DST_ZONES = {"EU": ZoneInfo("Europe/Athens"), "US": NEW_YORK}
EAT = timedelta(hours=3)
CHINA = timedelta(hours=8)


def server_offset_hours(utc_ts: datetime, rule: str = "EU") -> int:
    """Server clock offset from UTC: 2 in winter, 3 while daylight saving is on."""
    local = utc_ts.replace(tzinfo=UTC).astimezone(_DST_ZONES[rule])
    hours = int(local.utcoffset().total_seconds() // 3600)
    return hours if rule == "EU" else hours + 7  # New York -5/-4 -> 2/3


def server_to_utc(index: pd.DatetimeIndex, rule: str = "EU") -> pd.DatetimeIndex:
    """Convert MT5 server timestamps to naive UTC (offset looked up per day)."""
    if len(index) == 0:
        return index
    approx_utc = index - pd.Timedelta(hours=2)
    days = approx_utc.normalize()
    offsets = {
        d: server_offset_hours((d + pd.Timedelta(hours=12)).to_pydatetime(), rule) for d in days.unique()
    }
    hours = np.array([offsets[d] for d in days], dtype="int64")
    return index - pd.to_timedelta(hours, unit="h")


def to_ny(ts: pd.Timestamp) -> pd.Timestamp:
    return ts.tz_localize("UTC").tz_convert(NEW_YORK)


def trading_day(ts_utc: pd.Timestamp) -> pd.Timestamp:
    """Date label of the forex day containing ts (a day ends at New York 17:00)."""
    ny = to_ny(ts_utc)
    return (ny + pd.Timedelta(hours=7)).tz_localize(None).normalize()


def day_start_utc(day: pd.Timestamp) -> pd.Timestamp:
    """UTC start of the forex day labelled `day` (New York 17:00 the evening before)."""
    ny_start = pd.Timestamp(day).normalize() - pd.Timedelta(days=1) + pd.Timedelta(hours=17)
    return ny_start.tz_localize(NEW_YORK).tz_convert("UTC").tz_localize(None)


def closed_only(df: pd.DataFrame, now_utc: pd.Timestamp) -> pd.DataFrame:
    """Rows whose candle has closed by now. Frames carry a `close_time` column."""
    return df[df["close_time"] <= now_utc]


def utc_now() -> pd.Timestamp:
    return pd.Timestamp(datetime.now(UTC)).tz_localize(None)


def fmt_local(ts_utc: pd.Timestamp) -> str:
    """'2026-12-03 07:30 UTC (10:30 EAT, 15:30 China)' for messages and reports."""
    return f"{ts_utc:%Y-%m-%d %H:%M} UTC ({ts_utc + EAT:%H:%M} EAT, {ts_utc + CHINA:%H:%M} China)"
