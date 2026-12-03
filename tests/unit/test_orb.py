import numpy as np
import pandas as pd
import pytest

from vundi_zones.backtest.orb import london_utc, orb_trades
from vundi_zones.news import Calendar, Event

T = pd.Timestamp


def test_london_open_in_utc_both_seasons():
    assert london_utc(T("2026-12-03"), (8, 0)) == T("2026-12-03 08:00")
    assert london_utc(T("2026-07-02"), (8, 0)) == T("2026-07-02 07:00")


def m15_days(day_moves: dict, days=30, end="2026-12-04"):
    """Flat M15 history (D1 ATR ~2) ending at `end`; day_moves: {timestamp: (o, h, l, c)} overrides."""
    idx = pd.date_range(pd.Timestamp(end) - pd.Timedelta(days=days), end, freq="15min", inclusive="left")
    idx = idx[idx.day_of_week < 5]
    rng = np.random.default_rng(3)
    px = 100 + np.cumsum(rng.normal(0, 0.05, len(idx)))
    df = pd.DataFrame(
        {"open": px, "high": px + 0.3, "low": px - 0.3, "close": px, "volume": 1.0, "spread": 0.0}, index=idx
    )
    for t, (o, h, l_, c) in day_moves.items():
        df.loc[T(t), ["open", "high", "low", "close"]] = (o, h, l_, c)
    return df


def flat_day(df, day, level):
    """Pin 3 Dec around `level` so the opening range is level +/- 0.5."""
    sel = (df.index >= T(f"{day} 00:00")) & (df.index < T(f"{day} 23:45"))
    df.loc[sel, ["open", "close"]] = level
    df.loc[sel, "high"] = level + 0.2
    df.loc[sel, "low"] = level - 0.2
    df.loc[T(f"{day} 08:00"), ["high", "low"]] = (level + 0.5, level - 0.5)
    return df


def hold_above(df, start, level=100.7):
    """After the breakout: trade between level-0.2 and level+0.2 until 20:00 (above the 100.0 stop)."""
    sel = (df.index >= T(start)) & (df.index < T("2026-12-03 21:00"))
    df.loc[sel, ["open", "close"]] = level
    df.loc[sel, "high"] = level + 0.2
    df.loc[sel, "low"] = level - 0.2
    return df


def test_long_breakout_hits_two_r_target():
    df = hold_above(flat_day(m15_days({}), "2026-12-03", 100.0), "2026-12-03 09:15")
    df.loc[T("2026-12-03 09:00"), ["open", "high", "low", "close"]] = (
        100.2,
        100.7,
        100.1,
        100.6,
    )  # close > 100.5
    df.loc[T("2026-12-03 10:00"), ["open", "high", "low", "close"]] = (100.6, 101.9, 100.5, 101.8)
    trades = [t for t in orb_trades("XAUUSD", df) if t.signal_time.date() == T("2026-12-03").date()]
    assert len(trades) == 1
    tr = trades[0]
    assert tr.side == "long" and tr.entry == pytest.approx(100.6) and tr.stop == pytest.approx(100.0)
    assert tr.target == pytest.approx(101.8) and tr.exit_reason == "target" and tr.r == pytest.approx(2.0)
    assert tr.signal_time == T("2026-12-03 09:15")


def test_short_breakout_stopped_and_only_first_close_counts():
    df = flat_day(m15_days({}), "2026-12-03", 100.0)
    df.loc[T("2026-12-03 08:30"), ["open", "high", "low", "close"]] = (99.8, 99.9, 99.3, 99.4)  # close < 99.5
    df.loc[T("2026-12-03 08:45"), ["open", "high", "low", "close"]] = (
        99.4,
        100.1,
        99.4,
        100.0,
    )  # back to mid
    df.loc[T("2026-12-03 09:30"), ["open", "high", "low", "close"]] = (
        100.0,
        100.8,
        100.0,
        100.7,
    )  # later long close
    trades = [t for t in orb_trades("XAUUSD", df) if t.signal_time.date() == T("2026-12-03").date()]
    assert len(trades) == 1 and trades[0].side == "short" and trades[0].exit_reason == "stop"
    assert trades[0].r == pytest.approx(-1.0)


def test_no_trade_after_trigger_deadline_or_in_news_or_narrow_range():
    late = flat_day(m15_days({}), "2026-12-03", 100.0)
    late.loc[T("2026-12-03 11:00"), ["open", "high", "low", "close"]] = (
        100.2,
        100.9,
        100.1,
        100.8,
    )  # closes 11:15
    assert not [t for t in orb_trades("XAUUSD", late) if t.signal_time.date() == T("2026-12-03").date()]
    news = flat_day(m15_days({}), "2026-12-03", 100.0)
    news.loc[T("2026-12-03 09:00"), ["open", "high", "low", "close"]] = (100.2, 100.7, 100.1, 100.6)
    cal = Calendar([Event(T("2026-12-03 09:30"), "USD", "test")])
    assert not [t for t in orb_trades("XAUUSD", news, cal) if t.signal_time.date() == T("2026-12-03").date()]
    narrow = flat_day(m15_days({}), "2026-12-03", 100.0)
    narrow.loc[T("2026-12-03 08:00"), ["high", "low"]] = (100.05, 99.95)  # width 0.1 < 0.1 x D1 ATR?
    narrow.loc[T("2026-12-03 08:15"), ["high", "low"]] = (100.05, 99.95)
    narrow.loc[T("2026-12-03 09:00"), ["open", "high", "low", "close"]] = (100.0, 100.3, 100.0, 100.2)
    got = [t for t in orb_trades("XAUUSD", narrow) if t.signal_time.date() == T("2026-12-03").date()]
    assert not got


def test_time_exit_at_2000_utc():
    df = hold_above(flat_day(m15_days({}), "2026-12-03", 100.0), "2026-12-03 09:15")
    df.loc[T("2026-12-03 09:00"), ["open", "high", "low", "close"]] = (100.2, 100.7, 100.1, 100.6)
    tr = [t for t in orb_trades("XAUUSD", df) if t.signal_time.date() == T("2026-12-03").date()][0]
    assert tr.exit_reason == "time" and tr.exit_time == T("2026-12-03 20:00")
