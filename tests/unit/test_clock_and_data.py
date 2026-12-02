import numpy as np
import pandas as pd

from vundi_zones.clock import day_start_utc, server_offset_hours, server_to_utc, trading_day
from vundi_zones.indicators import atr, value_at
from vundi_zones.market_data import load_m1_csv, resample


def m1_frame(start, end):
    idx = pd.date_range(start, end, freq="1min", inclusive="left")
    px = 1.10 + np.arange(len(idx)) * 1e-6
    return pd.DataFrame(
        {"open": px, "high": px + 1e-4, "low": px - 1e-4, "close": px, "volume": 1.0, "spread": 1e-5},
        index=pd.DatetimeIndex(idx, name="time"),
    )


def test_server_time_to_utc_winter_and_summer():
    idx = pd.DatetimeIndex(["2026-01-15 12:00", "2026-07-15 12:00"])
    assert list(server_to_utc(idx, "EU")) == [
        pd.Timestamp("2026-01-15 10:00"),
        pd.Timestamp("2026-07-15 09:00"),
    ]


def test_eu_and_us_rules_differ_between_changeovers():
    idx = pd.DatetimeIndex(["2026-10-28 12:00"])  # EU winter from 25 Oct, US summer until 1 Nov
    assert server_to_utc(idx, "EU")[0] == pd.Timestamp("2026-10-28 10:00")
    assert server_to_utc(idx, "US")[0] == pd.Timestamp("2026-10-28 09:00")
    assert server_offset_hours(pd.Timestamp("2026-12-02").to_pydatetime(), "US") == 2


def test_trading_day_ends_at_new_york_close():
    assert trading_day(pd.Timestamp("2026-12-02 21:59")) == pd.Timestamp("2026-12-02")
    assert trading_day(pd.Timestamp("2026-12-02 22:00")) == pd.Timestamp("2026-12-03")
    assert trading_day(pd.Timestamp("2026-07-01 20:59")) == pd.Timestamp("2026-07-01")  # summer: 21:00 UTC
    assert trading_day(pd.Timestamp("2026-07-01 21:00")) == pd.Timestamp("2026-07-02")
    assert day_start_utc(pd.Timestamp("2026-12-03")) == pd.Timestamp("2026-12-02 22:00")


def test_daily_bars_open_at_new_york_close_across_dst():
    """Fixes Japheth's failing test_h4_and_daily_open_at_0100_eat (pandas 3 ignored the
    1 h offset on '1D'). Days follow New York 17:00, so the UTC hour moves with US DST."""
    d = resample(m1_frame("2026-10-28 00:00", "2026-11-05 00:00"), "D")
    by_day = dict(zip(d["day"], d.index, strict=True))
    assert by_day[pd.Timestamp("2026-10-30")] == pd.Timestamp("2026-10-29 21:00")  # EDT
    assert by_day[pd.Timestamp("2026-11-03")] == pd.Timestamp("2026-11-02 22:00")  # EST
    assert (d["close_time"].iloc[:-1].values == d.index[1:].values).all()


def test_intraday_bars_and_close_time():
    m30 = resample(m1_frame("2026-12-02 00:00", "2026-12-02 03:00"), "M30")
    assert len(m30) == 6 and set(m30.index.minute) == {0, 30}
    assert (m30["close_time"] - m30.index == pd.Timedelta(minutes=30)).all()


def test_load_csv_converts_server_time_and_spread_points(tmp_path):
    p = tmp_path / "m1.csv"
    p.write_text("time,open,high,low,close,tick_volume,spread\n2026-12-02 12:00,1.1,1.2,1.0,1.1,5,17\n")
    df = load_m1_csv(str(p), "server", "EU", point=0.00001)
    assert df.index[0] == pd.Timestamp("2026-12-02 10:00")
    assert abs(df["spread"].iloc[0] - 0.00017) < 1e-12 and df["volume"].iloc[0] == 5


def test_atr_and_closed_value_lookup():
    h1 = resample(m1_frame("2026-12-02 00:00", "2026-12-03 00:00"), "H1")
    a = atr(h1, 14)
    assert a.iloc[:13].isna().all() and a.iloc[13:].notna().all()
    t = pd.Timestamp("2026-12-02 15:30")  # last closed H1 is the 14:00 bar
    assert value_at(a, h1["close_time"], t) == a.loc[pd.Timestamp("2026-12-02 14:00")]
