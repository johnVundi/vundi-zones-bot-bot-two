from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest

from vundi_zones.backtest.orb import Setup
from vundi_zones.config import from_dict
from vundi_zones.executor import Executor, tag

T = pd.Timestamp
NOW = T("2026-12-03 09:16")
DAY = T("2026-12-03")


def settings(enabled=True):
    return from_dict(
        {
            "account": {
                "login": 57576117,
                "server": "HFMarketsKE-Demo2",
                "terminal_path": r"C:\MT5\VundiZones\terminal64.exe",
                "forbidden_logins": [57482159],
            },
            "execution": {"enabled": enabled},
        }
    )


class ExecFake:
    TRADE_ACTION_DEAL, ORDER_TYPE_BUY, ORDER_TYPE_SELL = 1, 0, 1
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN, ORDER_TIME_GTC = 0, 1, 2, 0
    TIMEFRAME_M15 = 15

    def __init__(self, login=57576117, trade_mode=0, trade_allowed=True, ask=100.62, bid=100.60):
        self.login, self.trade_mode, self.trade_allowed = login, trade_mode, trade_allowed
        self.ask, self.bid = ask, bid
        self.positions, self.deals, self.sent, self.checked = [], [], [], []
        self.bars = None

    def account_info(self):
        return NS(login=self.login, trade_mode=self.trade_mode)

    def terminal_info(self):
        return NS(trade_allowed=self.trade_allowed)

    def positions_get(self):
        return self.positions

    def history_deals_get(self, a, b):
        return self.deals

    def symbol_info(self, sym):
        gold = sym.startswith("XAU")
        return NS(
            digits=2 if gold else 5,
            point=0.01 if gold else 1e-5,
            trade_contract_size=100 if gold else 100000,
            volume_min=0.01,
            volume_step=0.01,
            volume_max=100,
            filling_mode=1,
        )

    def symbol_info_tick(self, sym):
        return NS(ask=self.ask, bid=self.bid)

    def order_check(self, req):
        self.checked.append(req)
        return NS(retcode=0, comment="Done")

    def order_send(self, req):
        self.sent.append(req)
        return NS(retcode=10009, order=777, price=req["price"], volume=req["volume"], comment="done")

    def copy_rates_from_pos(self, sym, tf, start, count):
        return self.bars


SYMS = {"EURUSD": "EURUSD.Z", "GBPUSD": "GBPUSD.Z", "XAUUSD": "XAUUSDb"}


def ex(tmp_path, mt5=None, enabled=True):
    return Executor(
        mt5 or ExecFake(), settings(enabled), SYMS, str(tmp_path / "exec"), str(tmp_path / "STOP")
    )


TRIG = T("2026-12-03 09:15")


def gold_long(close=100.6, hi=100.5, lo=99.5, trig=TRIG):
    return Setup("XAUUSD", DAY, "long", trig - pd.Timedelta(minutes=15), trig, close, hi, lo)


def test_live_order_has_stop_target_size_magic_and_tag(tmp_path):
    mt5 = ExecFake()
    e = ex(tmp_path, mt5).place(gold_long(), NOW)
    assert e["event"] == "sent" and len(mt5.sent) == 1
    req = mt5.sent[0]
    assert req["type"] == 0 and req["price"] == 100.62 and req["sl"] == 100.0
    assert req["tp"] == pytest.approx(100.62 + 2 * 0.62) and req["magic"] == 2612001
    assert req["volume"] == 0.16  # $10 / ($0.62 x 100) = 0.161 -> floor 0.16
    assert req["comment"] == tag(DAY, "XAUUSD") and mt5.checked == [req]


def test_dry_run_sends_nothing(tmp_path):
    mt5 = ExecFake()
    e = ex(tmp_path, mt5, enabled=False).place(gold_long(), NOW)
    assert e["event"] == "dry_run" and mt5.sent == [] and len(mt5.checked) == 1


@pytest.mark.parametrize(
    "fake,reason",
    [
        (ExecFake(login=57482159), "wrong account"),
        (ExecFake(trade_mode=2), "not a demo"),
        (ExecFake(trade_allowed=False), "Algo Trading"),
    ],
)
def test_guard_refuses_wrong_account_live_account_and_algo_off(tmp_path, fake, reason):
    e = ex(tmp_path, fake).place(gold_long(), NOW)
    assert e["event"] == "refused" and reason in e["reason"] and fake.sent == []


def test_refusals_stale_stopfile_minlot_drift(tmp_path):
    assert "older than" in ex(tmp_path).place(gold_long(), NOW + pd.Timedelta(minutes=6))["reason"]
    (tmp_path / "STOP").write_text("")
    assert "stop file" in ex(tmp_path).place(gold_long(), NOW)["reason"]
    (tmp_path / "STOP").unlink()
    wide = gold_long(close=112.5, hi=112.4, lo=88.0)  # stop $12+ away at 0.01 lot
    assert "minimum lot" in ex(tmp_path / "a", ExecFake(ask=112.52, bid=112.5)).place(wide, NOW)["reason"]
    assert "drifted" in ex(tmp_path / "b", ExecFake(ask=100.9, bid=100.88)).place(gold_long(), NOW)["reason"]


def test_one_order_per_symbol_per_day_and_open_position_rules(tmp_path):
    mt5 = ExecFake()
    x = ex(tmp_path, mt5)
    assert x.place(gold_long(), NOW)["event"] == "sent"
    assert "already traded" in x.place(gold_long(), NOW)["reason"] and len(mt5.sent) == 1
    eu = ExecFake(ask=1.0850, bid=1.0849)
    eu.positions = [
        NS(
            magic=2612001,
            symbol="EURUSD.Z",
            type=0,
            comment="vzn orb 20261203 EURUSD",
            time=0,
            ticket=1,
            volume=0.1,
        )
    ]
    gu = Setup(
        "GBPUSD",
        DAY,
        "long",
        NOW - pd.Timedelta(minutes=16),
        NOW - pd.Timedelta(minutes=1),
        1.0850,
        1.0845,
        1.0800,
    )
    assert "same direction" in ex(tmp_path / "c", eu).place(gu, NOW)["reason"]


def test_day_stop_and_losses_in_a_row_from_history(tmp_path):
    def deal(pos, entry, profit, t):
        server = int((T(t) + pd.Timedelta(hours=2)).timestamp())
        return NS(
            magic=2612001,
            position_id=pos,
            entry=entry,
            profit=profit,
            commission=0.0,
            swap=0.0,
            comment="vzn orb 20261203 EURUSD" if entry == 0 else "sl",
            time=server,
        )

    mt5 = ExecFake()
    mt5.deals = [
        deal(1, 0, 0, "2026-12-03 07:00"),
        deal(1, 1, -10, "2026-12-03 07:30"),
        deal(2, 0, 0, "2026-12-03 08:00"),
        deal(2, 1, -10, "2026-12-03 08:30"),
    ]
    assert "losses in a row" in ex(tmp_path, mt5).place(gold_long(), NOW)["reason"]
    mt5.deals = [deal(1, 0, 0, "2026-12-03 07:00"), deal(1, 1, -30, "2026-12-03 07:30")]
    assert "day stop" in ex(tmp_path / "d", mt5).place(gold_long(), NOW)["reason"]


def test_time_exit_closes_positions_after_2000_utc(tmp_path):
    mt5 = ExecFake()
    opened = int((T("2026-12-03 09:16") + pd.Timedelta(hours=2)).timestamp())
    mt5.positions = [
        NS(
            magic=2612001,
            symbol="XAUUSDb",
            type=0,
            comment="vzn orb 20261203 XAUUSD",
            time=opened,
            ticket=55,
            volume=0.16,
        )
    ]
    x = ex(tmp_path, mt5)
    assert x.time_exits(T("2026-12-03 19:59")) == []
    ev = x.time_exits(T("2026-12-03 20:00"))
    assert ev[0]["event"] == "time_exit" and mt5.sent[0]["position"] == 55 and mt5.sent[0]["type"] == 1


def test_step_finds_todays_breakout_from_live_bars_and_orders_once(tmp_path):
    idx = pd.date_range("2026-11-01 00:00", "2026-12-03 09:15", freq="15min", inclusive="left")
    idx = idx[idx.day_of_week < 5]
    rng = np.random.default_rng(5)
    px = 100 + np.cumsum(rng.normal(0, 0.05, len(idx)))
    df = pd.DataFrame({"open": px, "high": px + 0.3, "low": px - 0.3, "close": px}, index=idx)
    today = df.index >= T("2026-12-02 22:00")
    df.loc[today, ["open", "close"]] = 100.0
    df.loc[today, "high"], df.loc[today, "low"] = 100.2, 99.8
    df.loc[T("2026-12-03 08:00"), ["high", "low"]] = (100.5, 99.5)
    df.loc[T("2026-12-03 09:00"), ["open", "high", "low", "close"]] = (100.2, 100.7, 100.1, 100.6)
    server = df.index + pd.Timedelta(hours=2)
    rates = [
        {
            "time": int(t.timestamp()),
            "open": r.open,
            "high": r.high,
            "low": r.low,
            "close": r.close,
            "tick_volume": 5,
            "spread": 2,
        }
        for t, r in zip(server, df.itertuples(), strict=True)
    ]
    mt5 = ExecFake()
    mt5.bars = rates
    x = Executor(mt5, settings(), {"XAUUSD": "XAUUSDb"}, str(tmp_path / "exec"), str(tmp_path / "STOP"))
    ev = x.step(T("2026-12-03 09:15:30"))
    assert [e["event"] for e in ev] == ["sent"] and mt5.sent[0]["sl"] == 100.0
    assert x.step(T("2026-12-03 09:16:30")) == [] and len(mt5.sent) == 1
