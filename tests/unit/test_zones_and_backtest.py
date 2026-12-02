import json

import numpy as np
import pandas as pd
import pytest

from vundi_zones.backtest.portfolio import Limits, apply_limits
from vundi_zones.backtest.run import run
from vundi_zones.backtest.simulator import Trade, simulate, time_exit_after
from vundi_zones.dst_check import infer_rule
from vundi_zones.indicators import atr
from vundi_zones.market_data import resample
from vundi_zones.signals import ZoneTrigger
from vundi_zones.zone_builder import DayLevels, TargetFinder, swing_zones, value_area_zones, value_profile
from vundi_zones.zones import Zone

T = pd.Timestamp


def bars(start, rows, freq="1min"):
    """rows: list of (open, high, low, close[, spread])."""
    idx = pd.date_range(start, periods=len(rows), freq=freq)
    df = pd.DataFrame(
        [r if len(r) == 5 else (*r, 0.0) for r in rows],
        columns=["open", "high", "low", "close", "spread"],
        index=idx,
    )
    df["volume"] = 1.0
    return df[["open", "high", "low", "close", "volume", "spread"]]


# ---------------------------------------------------------------- zones
def test_value_profile_poc_and_value_area():
    rows = [(100, 100.2, 99.8, 100)] * 80 + [(101, 101.2, 100.8, 101)] * 10 + [(99, 99.2, 98.8, 99)] * 10
    p = value_profile(bars("2026-12-01 00:00", rows))
    assert 99.8 <= p["poc"] <= 100.2
    assert p["val"] < p["poc"] < p["vah"] and p["vah"] - p["val"] < 2.4


def test_value_area_zone_side_follows_the_day_open():
    m1 = bars("2026-12-01 22:00", [(100.5, 100.6, 100.4, 100.5)] * 5)
    h1 = resample(bars("2026-11-30 00:00", [(100, 101, 99, 100)] * 60, "1h"), "M1")
    h1["close_time"] = h1.index + pd.Timedelta(hours=1)
    h1_atr = pd.Series(2.0, index=h1.index)
    lv = DayLevels(T("2026-12-02"), T("2026-12-01 22:00"), T("2026-12-02 22:00"), 100.2, 101.0, 99.0)
    zs = {z.id: z for z in value_area_zones("XAUUSD", [lv], m1, h1, h1_atr)}
    vah, val = zs["20261202-VAH"], zs["20261202-VAL"]
    assert vah.side == "short" and vah.near == 101.0 and vah.far == pytest.approx(101.5)
    assert val.side == "long" and val.near == 99.0 and val.far == pytest.approx(98.5)
    assert vah.valid_from == T("2026-12-01 22:00") and vah.valid_to == T("2026-12-02 22:00")


def test_swing_high_zone_width_and_confirmation_time():
    rows = (
        [(100, 101, 99, 100)] * 20
        + [
            (100, 101, 99, 100),
            (100, 102, 99, 101),
            (101, 110, 100, 102),
            (102, 103, 100, 101),
            (101, 102, 99, 100),
        ]
        + [(100, 101, 99, 100)] * 5
    )
    h1 = bars("2026-12-01 00:00", rows, "1h")
    h1["close_time"] = h1.index + pd.Timedelta(hours=1)
    h1_atr = atr(h1, 14)
    d1 = pd.DataFrame({"close_time": [T("2026-12-01 00:00")]}, index=[T("2026-11-30")])
    d1_atr = pd.Series([20.0], index=d1.index)
    z = [z for z in swing_zones("XAUUSD", h1, h1_atr, d1, d1_atr) if z.id.endswith("-SH") and z.far == 110][0]
    a = h1_atr.iloc[24]
    assert z.side == "short" and z.near == pytest.approx(110 - 0.5 * a)  # wick 8 > 0.5 ATR cap
    assert z.valid_from == h1["close_time"].iloc[24]  # 2 bars to the right closed


def test_target_is_nearest_opposing_level_beyond_entry():
    lv = DayLevels(
        T("2026-12-02"), T("2026-12-01 22:00"), T("2026-12-02 22:00"), poc=95.0, vah=101.0, val=90.0
    )
    short = Zone("S", "XAUUSD", "short", 100.0, 102.0)
    swing_low = Zone("L", "XAUUSD", "long", 97.0, 96.0, "swing", valid_from=T("2026-12-02 01:00"))
    tf = TargetFinder([lv], [short, swing_low])
    assert tf(short, T("2026-12-02 05:00")) == 97.0  # swing low beats POC 95
    assert tf(short, T("2026-12-02 00:30")) == 95.0  # swing low not valid yet
    assert tf(Zone("L2", "XAUUSD", "long", 89.0, 88.0), T("2026-12-02 05:00")) == 90.0  # VAL


# ---------------------------------------------------------------- simulator
def short_signal(t, close, atr_=2.0, b_ok=True, f_ok=True, main=93.0):
    z = Zone("S", "XAUUSD", "short", 100.0, 101.0, main=main)
    s = ZoneTrigger("XAUUSD", [z]).on_m30(t, 100.2, 99.0, close, atr_)
    assert s, "no signal"
    sig = s[0]
    sig.b_ok, sig.f_ok = b_ok, f_ok
    return sig


def test_close_entry_hits_target():
    t = T("2026-12-02 08:00")
    sig = short_signal(t, 99.0, atr_=2.0)  # strong: close <= 100 - 0.6
    assert sig.mode == "close"
    m1 = bars(t, [(99, 99.2, 98.5, 98.8)] * 5 + [(98, 98.1, 92.9, 93)])
    tr = simulate(sig, m1)
    assert tr.kind == "C" and tr.exit_reason == "target" and tr.r == pytest.approx((99 - 93) / (101.2 - 99))


def test_limit_b_fill_then_stop_and_same_bar_rules():
    t = T("2026-12-02 08:00")
    sig = short_signal(t, 99.7, f_ok=False)  # not strong -> limit at 100
    m1 = bars(t, [(99.7, 99.8, 99.5, 99.7), (99.8, 100.1, 99.7, 100.0), (100, 101.3, 99.9, 101.2)])
    tr = simulate(sig, m1)
    assert tr.kind == "B" and tr.entry == 100.0 and tr.exit_reason == "stop" and tr.r == pytest.approx(-1.0)
    # B and F both inside one bar -> F (worse price) assumed
    sig2 = short_signal(t, 99.7)
    m1b = bars(t, [(99.7, 100.2, 98.9, 99.0), (99, 99.1, 92.0, 92.5)])
    tr2 = simulate(sig2, m1b)
    assert tr2.kind == "F" and tr2.entry == pytest.approx(98.9) and tr2.exit_reason == "target"
    # target traded before any fill -> no trade
    sig3 = short_signal(t, 99.7)
    assert simulate(sig3, bars(t, [(99.5, 99.6, 99.2, 99.3), (94, 94.1, 92.5, 92.8)])) is None


def test_stop_wins_when_stop_and_target_share_a_bar_and_time_exit():
    t = T("2026-12-02 08:00")
    sig = short_signal(t, 99.0)
    tr = simulate(sig, bars(t, [(99, 101.5, 92.5, 98)]))
    assert tr.exit_reason == "stop"
    sig = short_signal(t, 99.0)
    flat = [(99, 99.3, 98.7, 98.9)] * (12 * 60 + 10)
    tr = simulate(sig, bars(t, flat))
    assert tr.exit_reason == "time" and tr.exit_time == T("2026-12-02 20:00")
    assert time_exit_after(T("2026-12-02 21:30")) == T("2026-12-03 20:00")


def test_shorts_pay_the_spread_on_exit():
    t = T("2026-12-02 08:00")
    sig = short_signal(t, 99.0)
    m1 = bars(t, [(99, 99.1, 93.5, 93.6, 0.0), (93.6, 93.7, 92.9, 93.0, 0.5)])
    tr = simulate(sig, m1)  # ask low 92.9 + 0.5 = 93.4 never reaches the 93.0 target
    assert tr.exit_reason == "time"
    tr2 = simulate(short_signal(t, 99.0), m1, cost=0.0)  # without spread the bid low does
    assert tr2.exit_reason == "target"


# ---------------------------------------------------------------- portfolio
def trade(sym, side, fill, exit_, r, risk=0.001, kind="B"):
    return Trade(
        sym, "z", "swing", side, T(fill), kind, 1.0, 1.0 + risk, 0.9, T(fill), T(exit_), 0.0, "x", r, risk
    )


def test_limits_refuse_oversize_overlap_and_same_usd_direction():
    trades = [
        trade("XAUUSD", "short", "2026-12-02 08:00", "2026-12-02 09:00", 2.0, risk=12.0),  # $12 at 0.01
        trade("EURUSD", "long", "2026-12-02 08:00", "2026-12-02 12:00", 2.0),
        trade("EURUSD", "short", "2026-12-02 09:00", "2026-12-02 10:00", 2.0),  # symbol busy
        trade("GBPUSD", "long", "2026-12-02 10:00", "2026-12-02 11:00", 2.0),  # same USD bet
        trade("GBPUSD", "short", "2026-12-02 10:30", "2026-12-02 11:00", 2.0),  # opposite: ok
    ]
    got = [(d.taken, d.reason) for d in apply_limits(trades)]
    assert got == [
        (False, "size below minimum lot"),
        (True, ""),
        (False, "position open on symbol"),
        (False, "GBPUSD/EURUSD same direction"),
        (True, ""),
    ]


def test_two_losses_in_a_row_and_day_stop():
    t = [trade("EURUSD", "long", f"2026-12-02 0{h}:00", f"2026-12-02 0{h}:30", -1.0) for h in (1, 2, 3)]
    assert [d.reason for d in apply_limits(t)] == ["", "", "losses in a row"]
    be = [
        trade("EURUSD", "long", "2026-12-02 01:00", "2026-12-02 01:30", -1.0),
        trade("EURUSD", "long", "2026-12-02 02:00", "2026-12-02 02:30", 0.02),  # breakeven resets
        trade("EURUSD", "long", "2026-12-02 03:00", "2026-12-02 03:30", -1.0),
        trade("EURUSD", "long", "2026-12-02 04:00", "2026-12-02 04:30", 2.0),
    ]
    assert all(d.taken for d in apply_limits(be))
    big = [
        trade("EURUSD", "long", "2026-12-02 01:00", "2026-12-02 01:30", -3.0),
        trade("EURUSD", "long", "2026-12-02 02:00", "2026-12-02 02:30", 2.0),
    ]
    assert apply_limits(big, Limits(max_losses_in_row=5))[1].reason == "day stop"
    nextday = trade("EURUSD", "long", "2026-12-02 23:00", "2026-12-02 23:30", 2.0)  # new forex day
    assert apply_limits(big[:1] + [nextday], Limits(max_losses_in_row=5))[1].taken


# ---------------------------------------------------------------- dst rule
def test_dst_rule_inferred_from_gold_break():
    """27-30 Oct 2025: EU already on winter time, US not. A US-rule server has the break at
    server 00:00; an EU-rule server at 23:00."""

    def gold(break_hour, freq="1min"):
        idx = pd.date_range("2025-10-27 00:00", "2025-10-31 00:00", freq=freq)
        idx = idx[idx.hour != break_hour]
        return pd.DataFrame(
            {"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0, "spread": 0.0}, index=idx
        )

    assert infer_rule(gold(0))["rule"] == "US"
    assert infer_rule(gold(23))["rule"] == "EU"
    assert infer_rule(gold(0, "15min"))["rule"] == "US"
    assert infer_rule(gold(23, "15min"))["rule"] == "EU"


# ---------------------------------------------------------------- runner
@pytest.mark.parametrize("tf,freq", [("M1", "1min"), ("M15", "15min")])
def test_runner_smoke_dev_never_reports_after_split(tmp_path, tf, freq):
    rng = np.random.default_rng(1)
    idx = pd.date_range("2026-01-05 00:00", "2026-03-27 00:00", freq=freq)
    idx = idx[idx.day_of_week < 5]
    for sym, px, step in (("EURUSD", 1.10, 0.00008), ("GBPUSD", 1.30, 0.0001), ("XAUUSD", 2000.0, 0.3)):
        close = px + np.cumsum(rng.normal(0, step, len(idx)))
        df = pd.DataFrame(
            {
                "time": idx.strftime("%Y-%m-%d %H:%M"),
                "open": close,
                "high": close + step,
                "low": close - step,
                "close": close,
                "tick_volume": 5,
                "spread": 10,
            }
        )
        df.to_csv(tmp_path / f"{sym}_{tf}.csv", index=False)
        point = 0.01 if sym == "XAUUSD" else 0.00001
        (tmp_path / f"{sym}_{tf}.json").write_text(json.dumps({"point": point}))
    res = run(
        str(tmp_path), ["EURUSD", "GBPUSD", "XAUUSD"], "dev", out_dir=str(tmp_path / "out"), timeframe=tf
    )
    assert res["base_timeframe"] == tf
    assert res["period"] == "dev" and res["candidates"] >= 0
    trades = (
        pd.read_csv(tmp_path / "out" / f"v0-dev-{tf}-cost1-trades.csv") if res["all"]["n"] else pd.DataFrame()
    )
    if len(trades):
        assert (pd.to_datetime(trades["fill_time"]) < pd.Timestamp(res["split"])).all()


def test_asia_range_zones_quiet_filter_window_and_target():
    from vundi_zones.zone_builder import asia_range_zones

    day = T("2026-12-02")
    # forex day 2026-12-02 starts 2026-12-01 22:00 UTC; Asia until 06:00 UTC
    idx = pd.date_range("2026-12-01 22:00", "2026-12-02 06:00", freq="15min", inclusive="left")
    px = np.where(np.arange(len(idx)) % 2 == 0, 100.0, 101.0)
    b = pd.DataFrame(
        {"open": px, "high": px + 0.5, "low": px - 0.5, "close": px, "volume": 1.0, "spread": 0.0}, index=idx
    )  # Asia range 99.5 .. 101.5 (width 2)
    h1 = pd.DataFrame({"close_time": [T("2026-12-02 06:00")]}, index=[T("2026-12-02 05:00")])
    d1 = pd.DataFrame(
        {"close_time": [T("2026-12-01 22:00"), T("2026-12-02 22:00")], "day": [T("2026-12-01"), day]},
        index=[T("2026-11-30 22:00"), T("2026-12-01 22:00")],
    )
    # D1 ATR known at the day start is the previous day's (5.0); width 2 = 0.4 x D1 ATR: quiet
    zs = asia_range_zones(
        "XAUUSD", b, h1, pd.Series([1.0], index=h1.index), d1, pd.Series([5.0, 9.9], index=d1.index)
    )
    short, long_ = zs
    assert (short.near, short.far, short.main) == (101.5, 101.75, 99.5)
    assert (long_.near, long_.far, long_.main) == (99.5, 99.25, 101.5)
    assert short.valid_from == T("2026-12-02 06:00") and short.valid_to == T("2026-12-02 15:00")
    assert (
        asia_range_zones(
            "XAUUSD", b, h1, pd.Series([1.0], index=h1.index), d1, pd.Series([2.0, 9.9], index=d1.index)
        )
        == []
    )  # width 1.0 D1 ATR: too wide
