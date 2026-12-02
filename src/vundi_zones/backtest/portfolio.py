"""Portfolio limits applied to simulated trades in time order (strategy v0, ADR 0002).

- Size: $10 risk; a trade whose 0.01-lot risk exceeds $10 is refused (never rounded up).
- One open position per symbol; never GBPUSD and EURUSD open in the same direction.
- Day stop: no new entries once the forex day's realised loss reaches $30 (3R).
- Stop after 2 losses in a row in a forex day; a result within +/-0.05R does not count and resets.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ..clock import trading_day
from .simulator import Trade

CONTRACT = {"XAUUSD": 100.0, "EURUSD": 100_000.0, "GBPUSD": 100_000.0}  # USD per 1.0 price per lot
BREAKEVEN_R = 0.05


@dataclass
class Limits:
    risk_usd: float = 10.0
    day_stop_r: float = 3.0
    max_losses_in_row: int = 2
    min_lot: float = 0.01


@dataclass
class Decision:
    trade: Trade
    taken: bool
    reason: str = ""


@dataclass
class _Day:
    realised: float = 0.0
    run: int = 0
    closed: set = field(default_factory=set)


def min_lot_risk_usd(t: Trade, min_lot: float = 0.01) -> float:
    return t.risk_price * CONTRACT[t.instrument] * min_lot


def apply_limits(trades: list[Trade], lim: Limits | None = None) -> list[Decision]:
    lim = lim or Limits()
    out: list[Decision] = []
    taken: list[Trade] = []
    days: dict[pd.Timestamp, _Day] = {}

    def day_state(day, now):
        st = days.setdefault(day, _Day())
        for tr in taken:  # realise exits up to `now`, once, in exit order
            if tr.exit_time <= now and id(tr) not in st.closed and trading_day(tr.fill_time) == day:
                st.closed.add(id(tr))
        closed = sorted((tr for tr in taken if id(tr) in st.closed), key=lambda x: x.exit_time)
        st.realised = sum(tr.r for tr in closed)
        run = 0
        for tr in closed:
            run = run + 1 if tr.r < -BREAKEVEN_R else 0  # a win or a breakeven resets the count
        st.run = run
        return st

    for tr in sorted(trades, key=lambda x: x.fill_time):
        now = tr.fill_time
        day = trading_day(now)
        st = day_state(day, now)
        open_now = [o for o in taken if o.fill_time <= now < o.exit_time]
        if min_lot_risk_usd(tr, lim.min_lot) > lim.risk_usd + 1e-9:
            out.append(Decision(tr, False, "size below minimum lot"))
        elif st.realised <= -lim.day_stop_r + 1e-9:
            out.append(Decision(tr, False, "day stop"))
        elif st.run >= lim.max_losses_in_row:
            out.append(Decision(tr, False, "losses in a row"))
        elif any(o.instrument == tr.instrument for o in open_now):
            out.append(Decision(tr, False, "position open on symbol"))
        elif tr.instrument in ("EURUSD", "GBPUSD") and any(
            o.instrument in ("EURUSD", "GBPUSD") and o.side == tr.side for o in open_now
        ):
            out.append(Decision(tr, False, "GBPUSD/EURUSD same direction"))
        else:
            taken.append(tr)
            out.append(Decision(tr, True))
    return out
