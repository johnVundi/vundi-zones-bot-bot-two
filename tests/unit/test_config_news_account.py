import pandas as pd
import pytest
from conftest import FakeMT5

from vundi_zones.account_check import FAIL, PASS, AccountCheck
from vundi_zones.config import ConfigError, from_dict
from vundi_zones.news import Calendar

ACC = {
    "login": 57576117,
    "server": "HFMarketsKE-Demo2",
    "terminal_path": r"C:\MT5\VundiZones\terminal64.exe",
    "forbidden_logins": [57482159],
}
NOW = pd.Timestamp("2026-12-02 10:00")


def test_defaults_match_approved_decisions(settings):
    r = settings.risk
    assert (r.sizing_balance_usd, r.risk_per_trade_usd, r.daily_loss_stop_usd) == (1000, 10, 30)
    assert r.max_consecutive_losses == 2 and r.min_reward_risk == 2.0 and settings.account.magic == 2612001
    assert "57576117" in settings.summary()


@pytest.mark.parametrize(
    "change",
    [
        {"account": {**ACC, "login": 57482159}},  # Bot 1's account
        {"account": {**ACC, "terminal_path": ""}},
        {"account": ACC, "risk": {"risk_per_trade_usd": 25.0}},  # 2.5% of $1,000
        {"account": ACC, "risk": {"daily_loss_stop_usd": 5.0}},
        {"account": ACC, "risk": {"min_reward_risk": 0.8}},
    ],
)
def test_unsafe_settings_are_refused(change):
    with pytest.raises(ConfigError):
        from_dict(change)


def test_calendar_blackout_window_and_currencies(tmp_path):
    p = tmp_path / "cal.csv"
    p.write_text(
        "time_utc,currency,title,impact\n2026-12-04 13:30,USD,NFP,high\n"
        "2026-12-04 09:00,GBP,PMI,medium\n2026-12-04 12:45,EUR,ECB rate,high\n"
    )
    cal = Calendar.from_csv(str(p))
    t = pd.Timestamp
    assert cal.blackout_at("XAUUSD", t("2026-12-04 13:00")).title == "NFP"
    assert cal.blackout_at("XAUUSD", t("2026-12-04 13:45")) is None  # 15 min after = open
    assert cal.blackout_at("GBPUSD", t("2026-12-04 09:00")) is None  # medium impact ignored
    assert cal.blackout_at("XAUUSD", t("2026-12-04 12:30")) is None  # EUR news, gold
    assert cal.blackout_at("EURUSD", t("2026-12-04 12:30")).title == "ECB rate"
    assert cal.next_blackout_start("XAUUSD", t("2026-12-04 08:00")) == t("2026-12-04 13:00")


def test_account_check_passes_on_bot2_account(settings):
    mt5 = FakeMT5(now=NOW)
    res = AccountCheck(mt5, settings, NOW).run("cal.csv")
    assert [r.number for r in res] == list(range(1, 10))
    assert all(r.status == PASS for r in res), [r.line() for r in res]
    assert mt5.calls[0] == ("initialize", r"C:\MT5\VundiZones\terminal64.exe")
    assert mt5.calls[-1] == ("shutdown",)
    assert not hasattr(mt5, "order_send")  # nothing can be sent
    assert {q["symbol"] for q in mt5.requests} == {"EURUSD.Z", "GBPUSD.Z", "XAUUSD"}
    assert all(q["volume"] == 0.01 and q["magic"] == 2612001 for q in mt5.requests)


def test_account_check_stops_on_bot1_account_or_terminal(settings):
    res = AccountCheck(FakeMT5(login=57482159, now=NOW), settings, NOW).run()
    assert res[-1].status == FAIL and "another bot" in res[-1].detail and len(res) == 2
    res = AccountCheck(FakeMT5(path=r"C:\Program Files\MetaTrader 5", now=NOW), settings, NOW).run()
    assert len(res) == 1 and res[0].status == FAIL


def test_account_check_flags_live_account_and_missing_symbols(settings):
    res = AccountCheck(FakeMT5(trade_mode=2, now=NOW), settings, NOW).run()
    assert res[-1].status == FAIL and "not a demo" in res[-1].detail
    res = AccountCheck(FakeMT5(symbols=("EURUSD.Z",), now=NOW), settings, NOW).run()
    sym = next(r for r in res if r.number == 3)
    assert sym.status == FAIL and "GBPUSD" in sym.detail


def test_account_check_reports_refused_order_check(settings):
    res = AccountCheck(FakeMT5(order_ok=False, now=NOW), settings, NOW).run()
    assert res[-1].number == 9 and res[-1].status == FAIL and "No money" in res[-1].detail


def test_account_check_selects_symbols_so_the_clock_can_be_read(settings):
    mt5 = FakeMT5(now=NOW)
    res = AccountCheck(mt5, settings, NOW).run()
    assert ("symbol_select", "EURUSD.Z", True) in mt5.calls
    clock = next(r for r in res if r.number == 5)
    assert clock.status == PASS and "UTC+2" in clock.detail
    acct = next(r for r in res if r.number == 2)
    assert "hedging" in acct.detail


def test_history_export_writes_csv_and_meta_and_refuses_bot1(settings, tmp_path):
    import json

    from vundi_zones.history_export import export

    def rates(sym, tf, a, b):
        t0 = int(pd.Timestamp(a).timestamp())
        return [
            {
                "time": t0 + 60 * i,
                "open": 1.0,
                "high": 1.1,
                "low": 0.9,
                "close": 1.0,
                "tick_volume": 3,
                "spread": 12,
                "real_volume": 0,
            }
            for i in range(3)
        ]

    mt5 = FakeMT5(now=NOW)
    mt5.copy_rates_range = rates
    res = export(mt5, settings, "2026-01-01", "2026-03-01", str(tmp_path), wait_s=0)
    assert {r["symbol"] for r in res} == {"EURUSD", "GBPUSD", "XAUUSD"}
    meta = json.loads((tmp_path / "EURUSD_M1.json").read_text())
    assert meta["broker_symbol"] == "EURUSD.Z" and meta["rows"] == 6 and len(meta["sha256"]) == 64
    assert (tmp_path / "XAUUSD_M1.csv").read_text().startswith("time,open,high,low,close,tick_volume,spread")
    with pytest.raises(SystemExit):
        export(
            FakeMT5(login=57482159, now=NOW), settings, "2026-01-01", "2026-02-01", str(tmp_path), wait_s=0
        )


def test_history_check_warns_when_terminal_holds_only_recent_bars(settings):
    mt5 = FakeMT5(now=NOW)
    mt5.copy_rates_range = lambda sym, tf, a, b: [{"time": int(pd.Timestamp("2026-08-26").timestamp())}]
    res = AccountCheck(mt5, settings, NOW).run()
    hist = next(r for r in res if r.number == 6)
    assert hist.status == "WARN" and "Max bars" in hist.detail
