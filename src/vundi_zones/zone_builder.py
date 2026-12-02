"""Mechanical zones (strategy v0, docs/STRATEGY.md) and targets.

Zone A, value edges: the previous forex day's volume profile (70% value area). At the start of
day D, a value edge above the open is a short zone, one below is a long zone. Width 0.25 x H1 ATR
beyond the edge. Valid for day D only.

Zone B, H1 swing levels: a swing high/low with 2 bars on each side, usable from the close of the
2nd bar to its right, if it lies within 1 x D1 ATR of that close. A swing high is a short zone:
far = wick tip, near = body top, width capped at 0.5 x H1 ATR and at least 0.05 x H1 ATR.
Swing lows mirror it. Valid for 5 forex days.

Targets: the nearest of the previous day's POC/VAH/VAL and the near edges of live opposite-side
zones that lies beyond the entry in the trade direction.

`value_profile` is adapted from Japheth's goldbot/blocks.py `frvp` (see NOTICE.md).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .indicators import value_at
from .zones import Zone

PROFILE_ROWS = 40
VALUE_AREA = 0.70
VA_WIDTH_ATR = 0.25
SWING_N = 2
SWING_MAX_DIST_D1_ATR = 1.0
SWING_MAX_WIDTH_ATR = 0.5
SWING_MIN_WIDTH_ATR = 0.05
SWING_MAX_AGE_DAYS = 5


def value_profile(m1: pd.DataFrame, rows: int = PROFILE_ROWS, va: float = VALUE_AREA) -> dict | None:
    """Volume profile from M1 tick volume spread evenly over each bar's range: POC, VAH, VAL."""
    if m1.empty:
        return None
    lo, hi = float(m1["low"].min()), float(m1["high"].max())
    if hi <= lo:
        return None
    edges = np.linspace(lo, hi, rows + 1)
    vol = np.zeros(rows)
    for bl, bh, v in zip(m1["low"].values, m1["high"].values, m1["volume"].values, strict=True):
        if bh <= bl:
            vol[min(int((bl - lo) / (hi - lo) * rows), rows - 1)] += v
            continue
        ov = np.clip(np.minimum(edges[1:], bh) - np.maximum(edges[:-1], bl), 0, None)
        vol += v * ov / (bh - bl)
    poc = int(np.argmax(vol))
    total, acc, a, b = vol.sum(), vol[poc], poc, poc
    while acc < va * total and (a > 0 or b < rows - 1):
        up = vol[b + 1] if b < rows - 1 else -1
        dn = vol[a - 1] if a > 0 else -1
        if up >= dn:
            b += 1
            acc += vol[b]
        else:
            a -= 1
            acc += vol[a]
    return {
        "poc": float((edges[poc] + edges[poc + 1]) / 2),
        "vah": float(edges[b + 1]),
        "val": float(edges[a]),
    }


@dataclass
class DayLevels:
    day: pd.Timestamp  # forex day the levels are used on
    start: pd.Timestamp  # UTC start of that day
    end: pd.Timestamp
    poc: float
    vah: float
    val: float


def daily_levels(m1: pd.DataFrame, d1: pd.DataFrame) -> list[DayLevels]:
    """Value levels of each forex day, applied to the next one."""
    out = []
    rows = list(d1.itertuples())
    for prev, cur in zip(rows[:-1], rows[1:], strict=True):
        seg = m1[(m1.index >= prev.Index) & (m1.index < prev.close_time)]
        prof = value_profile(seg)
        if prof:
            out.append(DayLevels(cur.day, cur.Index, cur.close_time, prof["poc"], prof["vah"], prof["val"]))
    return out


def _side_zone(zid, instrument, level, above: bool, width, start, end, source) -> Zone:
    if above:
        return Zone(zid, instrument, "short", level, level + width, source, valid_from=start, valid_to=end)
    return Zone(zid, instrument, "long", level, level - width, source, valid_from=start, valid_to=end)


def value_area_zones(
    instrument: str, levels: list[DayLevels], m1: pd.DataFrame, h1: pd.DataFrame, h1_atr: pd.Series
) -> list[Zone]:
    zones = []
    for lv in levels:
        atr = value_at(h1_atr, h1["close_time"], lv.start)
        first = m1[m1.index >= lv.start]
        if atr != atr or atr <= 0 or first.empty:
            continue
        open_px = float(first["open"].iloc[0])
        for name, level in (("VAH", lv.vah), ("VAL", lv.val)):
            if level == open_px:
                continue
            zid = f"{lv.day:%Y%m%d}-{name}"
            zones.append(
                _side_zone(
                    zid,
                    instrument,
                    level,
                    level > open_px,
                    VA_WIDTH_ATR * atr,
                    lv.start,
                    lv.end,
                    "value_area",
                )
            )
    return zones


def swing_zones(
    instrument: str, h1: pd.DataFrame, h1_atr: pd.Series, d1: pd.DataFrame, d1_atr: pd.Series
) -> list[Zone]:
    n = SWING_N
    hi, lo = h1["high"].values, h1["low"].values
    op, cl = h1["open"].values, h1["close"].values
    ct = h1["close_time"].values
    atr = h1_atr.values
    zones = []
    for i in range(n, len(h1) - n):
        confirmed = pd.Timestamp(ct[i + n])
        a = atr[i + n]
        if a != a or a <= 0:
            continue
        datr = value_at(d1_atr, d1["close_time"], confirmed)
        if datr != datr:
            continue
        ref = cl[i + n]
        lo_w, hi_w = SWING_MIN_WIDTH_ATR * a, SWING_MAX_WIDTH_ATR * a
        end = confirmed + pd.Timedelta(days=SWING_MAX_AGE_DAYS)
        if (
            hi[i] > hi[i - n : i].max()
            and hi[i] >= hi[i + 1 : i + n + 1].max()
            and hi[i] - ref <= SWING_MAX_DIST_D1_ATR * datr
        ):
            width = min(max(hi[i] - max(op[i], cl[i]), lo_w), hi_w)
            zones.append(
                Zone(
                    f"{pd.Timestamp(h1.index[i]):%Y%m%d%H}-SH",
                    instrument,
                    "short",
                    hi[i] - width,
                    hi[i],
                    "swing",
                    valid_from=confirmed,
                    valid_to=end,
                )
            )
        if (
            lo[i] < lo[i - n : i].min()
            and lo[i] <= lo[i + 1 : i + n + 1].min()
            and ref - lo[i] <= SWING_MAX_DIST_D1_ATR * datr
        ):
            width = min(max(min(op[i], cl[i]) - lo[i], lo_w), hi_w)
            zones.append(
                Zone(
                    f"{pd.Timestamp(h1.index[i]):%Y%m%d%H}-SL",
                    instrument,
                    "long",
                    lo[i] + width,
                    lo[i],
                    "swing",
                    valid_from=confirmed,
                    valid_to=end,
                )
            )
    return zones


class TargetFinder:
    """target(zone, t): nearest opposing level beyond the zone's near edge in the trade direction."""

    def __init__(self, levels: list[DayLevels], zones: list[Zone]):
        self.levels = levels
        self.zones = zones

    def _day(self, t: pd.Timestamp) -> DayLevels | None:
        for lv in self.levels:
            if lv.start <= t < lv.end:
                return lv
        return None

    def __call__(self, z: Zone, t: pd.Timestamp) -> float | None:
        d = z.d
        cands = []
        lv = self._day(t)
        if lv is not None:
            cands += [lv.poc, lv.vah, lv.val]
        for o in self.zones:
            if o is z or o.d == d or o.dead_at is not None or o.spent:
                continue
            if (o.valid_from is not None and o.valid_from >= t) or (
                o.valid_to is not None and o.valid_to < t
            ):
                continue
            cands.append(o.near)
        beyond = [c for c in cands if d * (c - z.near) > 0]
        if not beyond:
            return None
        return min(beyond, key=lambda c: abs(c - z.near))


# ---------------------------------------------------------------- strategy v1: Asia range fade
ASIA_END_HOUR_UTC = 6
ASIA_VALID_TO_HOUR_UTC = 15
ASIA_MIN_D1_ATR = 0.15
ASIA_MAX_D1_ATR = 0.60
ASIA_WIDTH_ATR = 0.25


def asia_range_zones(
    instrument: str,
    bars: pd.DataFrame,
    h1: pd.DataFrame,
    h1_atr: pd.Series,
    d1: pd.DataFrame,
    d1_atr: pd.Series,
) -> list[Zone]:
    """experiments/asia_fade_v1/PROTOCOL.md: fade false breaks of the overnight range.
    Each zone carries its own target (the opposite Asia extreme)."""
    zones = []
    for day_start, row in d1.iterrows():
        asia_end = pd.Timestamp(row["day"]).normalize() + pd.Timedelta(hours=ASIA_END_HOUR_UTC)
        if asia_end <= day_start:
            continue
        seg = bars[(bars.index >= day_start) & (bars.index < asia_end)]
        if len(seg) < 4:
            continue
        hi, lo = float(seg["high"].max()), float(seg["low"].min())
        datr = value_at(d1_atr, d1["close_time"], day_start)
        atr = value_at(h1_atr, h1["close_time"], asia_end)
        if datr != datr or atr != atr or atr <= 0:
            continue
        width = hi - lo
        if not (ASIA_MIN_D1_ATR * datr <= width <= ASIA_MAX_D1_ATR * datr):
            continue
        valid_to = pd.Timestamp(row["day"]).normalize() + pd.Timedelta(hours=ASIA_VALID_TO_HOUR_UTC)
        tag = f"{pd.Timestamp(row['day']):%Y%m%d}"
        w = ASIA_WIDTH_ATR * atr
        zones.append(
            Zone(
                f"{tag}-AH",
                instrument,
                "short",
                hi,
                hi + w,
                "asia_range",
                main=lo,
                valid_from=asia_end,
                valid_to=valid_to,
            )
        )
        zones.append(
            Zone(
                f"{tag}-AL",
                instrument,
                "long",
                lo,
                lo - w,
                "asia_range",
                main=hi,
                valid_from=asia_end,
                valid_to=valid_to,
            )
        )
    return zones
