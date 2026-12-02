"""Economic calendar and news blackouts.

No entries from 30 minutes before to 15 minutes after a high-impact event in one of the
symbol's currencies (gold: USD). Orders are cut short at the next blackout start.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

SYMBOL_CURRENCIES = {"EURUSD": ("EUR", "USD"), "GBPUSD": ("GBP", "USD"), "XAUUSD": ("USD",)}


@dataclass(frozen=True)
class Event:
    time: pd.Timestamp  # UTC
    currency: str
    title: str
    impact: str = "high"


class Calendar:
    def __init__(self, events: list[Event], before_min: int = 30, after_min: int = 15):
        self.events = sorted((e for e in events if e.impact == "high"), key=lambda e: e.time)
        self.before = pd.Timedelta(minutes=before_min)
        self.after = pd.Timedelta(minutes=after_min)

    @classmethod
    def from_csv(cls, path: str, **kw) -> Calendar:
        """CSV columns: time_utc, currency, title[, impact]."""
        df = pd.read_csv(path)
        impact = df["impact"] if "impact" in df else ["high"] * len(df)
        return cls(
            [
                Event(pd.Timestamp(t), str(c).upper(), str(ti), str(i).lower())
                for t, c, ti, i in zip(df["time_utc"], df["currency"], df["title"], impact, strict=True)
            ],
            **kw,
        )

    def _relevant(self, symbol: str):
        cur = SYMBOL_CURRENCIES.get(symbol.upper(), ("USD",))
        return [e for e in self.events if e.currency in cur]

    def blackout_at(self, symbol: str, t: pd.Timestamp) -> Event | None:
        for e in self._relevant(symbol):
            if e.time - self.before <= t < e.time + self.after:
                return e
        return None

    def next_blackout_start(self, symbol: str, t: pd.Timestamp) -> pd.Timestamp | None:
        starts = [e.time - self.before for e in self._relevant(symbol) if e.time - self.before > t]
        return min(starts) if starts else None
