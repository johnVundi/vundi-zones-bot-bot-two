"""Zones: price areas the trigger engine watches.

Stage 1 holds the zone type only. Stage 2 adds the mechanical zone builders
(yesterday's value-area edges and H1 swing levels); see docs/STRATEGY.md.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class Zone:
    id: str
    instrument: str
    side: str  # "short" or "long"
    near: float  # edge price reaches first
    far: float  # other edge
    source: str = "manual"  # "value_area", "swing" or "manual"
    main: float | None = None  # target
    stop: float | None = None  # explicit stop; default is far edge + buffer
    valid_from: pd.Timestamp | None = None
    valid_to: pd.Timestamp | None = None
    # live state, reset per replay
    beyond_run: int = 0
    dead_at: pd.Timestamp | None = None
    live_until: pd.Timestamp | None = None
    spent: bool = False

    def __post_init__(self):
        if self.side not in ("short", "long"):
            raise ValueError(f"zone {self.id}: side must be short or long")
        if (self.side == "short" and self.far <= self.near) or (
            self.side == "long" and self.far >= self.near
        ):
            raise ValueError(f"zone {self.id}: far edge is on the wrong side of the near edge")

    @property
    def d(self) -> int:
        """Trade direction: -1 short, +1 long."""
        return -1 if self.side == "short" else 1

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"

    def reset(self) -> None:
        self.beyond_run, self.dead_at, self.live_until, self.spent = 0, None, None, False
