"""Plan files: zones written by a person for one forex day (Japheth's idea, John's zones).

File: plans/YYYY-MM-DD.json, the date being the forex day (it starts New York 17:00 the evening
before). Example:

    {"date": "2026-12-04",
     "zones": [
       {"id": "G1", "instrument": "XAUUSD", "side": "short", "near": 3652.0, "far": 3660.0,
        "target": 3620.0},
       {"id": "E1", "instrument": "EURUSD", "side": "long", "near": 1.0820, "far": 1.0805,
        "target": 1.0880, "stop": 1.0800, "valid_from": "2026-12-04 07:00"}
     ]}

near = the edge price reaches first; far = the other edge; target is required; stop is optional
(default far edge + 0.1 x H1 ATR); valid_from/valid_to are optional UTC times inside the day.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .clock import day_start_utc
from .zones import Zone

INSTRUMENTS = {"EURUSD", "GBPUSD", "XAUUSD"}


class PlanError(ValueError):
    pass


def parse(data: dict, source: str = "plan") -> list[Zone]:
    try:
        day = pd.Timestamp(data["date"]).normalize()
        items = data["zones"]
    except KeyError as e:
        raise PlanError(f"plan is missing '{e.args[0]}'") from None
    start, end = day_start_utc(day), day_start_utc(day + pd.Timedelta(days=1))
    zones, seen = [], set()
    for i, z in enumerate(items):
        where = f"zone {i + 1} ({z.get('id', '?')})"
        missing = [k for k in ("id", "instrument", "side", "near", "far", "target") if k not in z]
        if missing:
            raise PlanError(f"{where}: missing {', '.join(missing)}")
        inst = str(z["instrument"]).upper()
        if inst not in INSTRUMENTS:
            raise PlanError(f"{where}: instrument must be one of {sorted(INSTRUMENTS)}")
        if z["id"] in seen:
            raise PlanError(f"{where}: duplicate id")
        seen.add(z["id"])
        vf = pd.Timestamp(z["valid_from"]) if z.get("valid_from") else start
        vt = pd.Timestamp(z["valid_to"]) if z.get("valid_to") else end
        try:
            zone = Zone(
                f"{day:%Y%m%d}-{z['id']}",
                inst,
                str(z["side"]).lower(),
                float(z["near"]),
                float(z["far"]),
                source,
                main=float(z["target"]),
                stop=float(z["stop"]) if z.get("stop") is not None else None,
                valid_from=vf,
                valid_to=vt,
            )
        except ValueError as e:
            raise PlanError(f"{where}: {e}") from None
        d = zone.d
        if d * (zone.main - zone.near) <= 0:
            raise PlanError(f"{where}: target must be beyond the near edge in the trade direction")
        if zone.stop is not None and d * (zone.far - zone.stop) < 0:
            raise PlanError(f"{where}: stop must be at or beyond the far edge")
        zones.append(zone)
    return zones


def load_dir(plan_dir: str | Path, days: list[pd.Timestamp]) -> tuple[list[Zone], list[str]]:
    """Zones from the plan files of the given forex days; problems are returned, not raised."""
    zones, problems = [], []
    for day in days:
        p = Path(plan_dir) / f"{pd.Timestamp(day):%Y-%m-%d}.json"
        if not p.exists():
            continue
        try:
            zones += parse(json.loads(p.read_text(encoding="utf-8")))
        except (PlanError, json.JSONDecodeError) as e:
            problems.append(f"{p.name}: {e}")
    return zones, problems
