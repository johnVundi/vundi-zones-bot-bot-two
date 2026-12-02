"""Which daylight-saving dates does the broker's server clock follow?

Gold trades 23 h a day with a 1 h break at New York 17:00. In weeks when the US and EU changes
disagree (between the 2nd Sunday of March and the last Sunday of March; between the last Sunday
of October and the 1st Sunday of November), that break sits at server 00:00 if the server follows
the US dates and at 23:00 (spring: 01:00) if it follows the EU dates. Input: gold M1 bars in
server time (index), as exported (M1 or M15).
"""

from __future__ import annotations

import pandas as pd

from .clock import NEW_YORK, server_offset_hours


def _gap_weekdays(year: int) -> list[pd.Timestamp]:
    days = []
    for a, b in ((f"{year}-03-08", f"{year}-03-31"), (f"{year}-10-24", f"{year}-11-08")):
        for d in pd.date_range(a, b, freq="D"):
            noon = d + pd.Timedelta(hours=16)  # ~ New York noon in UTC
            if d.day_of_week < 4 and server_offset_hours(noon.to_pydatetime(), "EU") != server_offset_hours(
                noon.to_pydatetime(), "US"
            ):
                days.append(d)
    return days


def infer_rule(gold_m1_server: pd.DataFrame) -> dict:
    """Votes per gap day: where the 1 h break falls in server time."""
    idx = gold_m1_server.index
    bar_min = max(1.0, float(pd.Series(idx).diff().median().total_seconds() / 60)) if len(idx) > 1 else 1.0
    need_around = 0.4 * 300 / bar_min  # bars expected in the 5 h around the break, with gaps
    need_hour = 0.6 * 50 / bar_min  # bars in the first 50 min of a trading hour
    votes = {"EU": 0, "US": 0, "unclear": 0}
    for year in sorted(set(idx.year)):
        for d in _gap_weekdays(year):
            ny17 = (d + pd.Timedelta(hours=17)).tz_localize(NEW_YORK).tz_convert("UTC").tz_localize(None)
            expect = {
                r: ny17 + pd.Timedelta(hours=server_offset_hours(ny17.to_pydatetime(), r))
                for r in ("EU", "US")
            }
            present = {
                r: ((idx >= t) & (idx < t + pd.Timedelta(minutes=50))).sum() for r, t in expect.items()
            }
            around = (
                (idx >= expect["EU"] - pd.Timedelta(hours=2)) & (idx < expect["EU"] + pd.Timedelta(hours=3))
            ).sum()
            if around < need_around:
                continue  # no data that day
            if present["US"] == 0 and present["EU"] >= need_hour:
                votes["US"] += 1
            elif present["EU"] == 0 and present["US"] >= need_hour:
                votes["EU"] += 1
            else:
                votes["unclear"] += 1
    rule = "US" if votes["US"] > votes["EU"] else "EU" if votes["EU"] > votes["US"] else "unknown"
    return {"rule": rule, "votes": votes}
