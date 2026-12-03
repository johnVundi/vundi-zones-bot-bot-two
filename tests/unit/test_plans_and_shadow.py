import json

import numpy as np
import pandas as pd
import pytest

from vundi_zones.plans import PlanError, parse
from vundi_zones.shadow import poll, report

T = pd.Timestamp


def test_plan_parses_zone_with_day_bounds_and_target():
    zs = parse(
        {
            "date": "2026-12-04",
            "zones": [
                {
                    "id": "G1",
                    "instrument": "xauusd",
                    "side": "short",
                    "near": 3652,
                    "far": 3660,
                    "target": 3620,
                }
            ],
        }
    )
    z = zs[0]
    assert z.key == "plan:20261204-G1" and z.instrument == "XAUUSD" and z.main == 3620
    assert z.valid_from == T("2026-12-03 22:00") and z.valid_to == T("2026-12-04 22:00")


@pytest.mark.parametrize(
    "zone,msg",
    [
        ({"id": "A", "instrument": "XAUUSD", "side": "short", "near": 10, "far": 11}, "missing target"),
        (
            {"id": "A", "instrument": "USDJPY", "side": "short", "near": 10, "far": 11, "target": 5},
            "instrument",
        ),
        ({"id": "A", "instrument": "XAUUSD", "side": "short", "near": 10, "far": 11, "target": 12}, "target"),
        (
            {
                "id": "A",
                "instrument": "XAUUSD",
                "side": "short",
                "near": 10,
                "far": 11,
                "target": 5,
                "stop": 10.5,
            },
            "stop",
        ),
        (
            {"id": "A", "instrument": "XAUUSD", "side": "short", "near": 10, "far": 9, "target": 5},
            "wrong side",
        ),
    ],
)
def test_plan_rejects_bad_zones(zone, msg):
    with pytest.raises(PlanError, match=msg):
        parse({"date": "2026-12-04", "zones": [zone]})


class LiveFake:
    """MT5 stand-in serving M1 bars (server time = UTC+2) up to `now`."""

    TIMEFRAME_M1 = 1

    def __init__(self, bars_utc: pd.DataFrame):
        self.bars = bars_utc
        self.now = None

    def symbol_info(self, name):
        from types import SimpleNamespace

        return SimpleNamespace(point=0.01)

    def copy_rates_from_pos(self, sym, tf, start, count):
        b = self.bars[self.bars.index < self.now].tail(count)
        server = b.index + pd.Timedelta(hours=2)
        return [
            {
                "time": int(t.timestamp()),
                "open": r.open,
                "high": r.high,
                "low": r.low,
                "close": r.close,
                "tick_volume": 5,
                "spread": 2,
            }
            for t, r in zip(server, b.itertuples(), strict=True)
        ]


def gold_bars():
    idx = pd.date_range("2026-12-01 08:00", "2026-12-03 14:00", freq="1min")
    px = 100 + 0.05 * np.sin(np.arange(len(idx)) / 7)
    df = pd.DataFrame({"open": px, "high": px + 0.03, "low": px - 0.03, "close": px}, index=idx)
    spike = (df.index >= T("2026-12-03 09:30")) & (df.index < T("2026-12-03 10:00"))
    df.loc[spike, ["open", "close"]] = 100.9
    df.loc[spike, "high"] = 100.95
    df.loc[T("2026-12-03 09:45"), "high"] = 101.2  # tests the 101.0 near edge
    df.loc[T("2026-12-03 09:59"), "close"] = 100.9  # M30 closes back under it
    drop = df.index >= T("2026-12-03 10:30")
    df.loc[drop, ["open", "high", "low", "close"]] = 97.9  # through the 98 target
    return df


def test_shadow_journals_a_plan_signal_once_and_scores_it(tmp_path):
    plans = tmp_path / "plans"
    plans.mkdir()
    (plans / "2026-12-03.json").write_text(
        json.dumps(
            {
                "date": "2026-12-03",
                "zones": [
                    {
                        "id": "G1",
                        "instrument": "XAUUSD",
                        "side": "short",
                        "near": 101.0,
                        "far": 101.5,
                        "stop": 101.6,
                        "target": 98.0,
                    }
                ],
            }
        )
    )
    mt5 = LiveFake(gold_bars())
    out = tmp_path / "shadow"
    mt5.now = T("2026-12-03 10:00:20")
    r1 = poll(mt5, {"XAUUSD": "XAUUSDb"}, mt5.now, str(out), str(plans), None)
    plan_sigs = [s for s in r1["new_signals"] if s["source"] == "plan"]
    assert len(plan_sigs) == 1 and plan_sigs[0]["tradable"] and plan_sigs[0]["time"] == T("2026-12-03 10:00")
    assert not [o for o in r1["new_outcomes"] if o["source"] == "plan"]  # still open
    mt5.now = T("2026-12-03 11:00:20")
    r2 = poll(mt5, {"XAUUSD": "XAUUSDb"}, mt5.now, str(out), str(plans), None)
    assert not [s for s in r2["new_signals"] if s["source"] == "plan"]  # no duplicate
    plan_out = [o for o in r2["new_outcomes"] if o["source"] == "plan"]
    assert len(plan_out) == 1 and plan_out[0]["result"] == "target" and plan_out[0]["r"] > 2
    r3 = poll(mt5, {"XAUUSD": "XAUUSDb"}, mt5.now, str(out), str(plans), None)
    assert not [o for o in r3["new_outcomes"] if o["source"] == "plan"]  # final once
    rep = report(str(out))
    assert rep["plan"]["trades"] == 1 and rep["plan"]["total_r"] > 2


def test_shadow_reports_bad_plan_files_without_stopping(tmp_path):
    plans = tmp_path / "plans"
    plans.mkdir()
    (plans / "2026-12-03.json").write_text('{"date": "2026-12-03", "zones": [{"id": "X"}]}')
    mt5 = LiveFake(gold_bars())
    mt5.now = T("2026-12-03 10:00:20")
    r = poll(mt5, {"XAUUSD": "XAUUSDb"}, mt5.now, str(tmp_path / "s"), str(plans), None)
    assert any("2026-12-03.json" in n for n in r["notes"]) and r["plan_zones"] == 0
