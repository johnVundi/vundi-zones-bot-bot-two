from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest

from vundi_zones.config import from_dict


@pytest.fixture
def settings():
    return from_dict(
        {
            "account": {
                "login": 57576117,
                "server": "HFMarketsKE-Demo2",
                "terminal_path": r"C:\MT5\VundiZones\terminal64.exe",
                "forbidden_logins": [57482159],
            },
        }
    )


class FakeMT5:
    """Minimal stand-in for the MetaTrader5 module. Records every call; has no order_send."""

    TIMEFRAME_M1 = 1
    TRADE_ACTION_DEAL = 1
    ORDER_TYPE_BUY = 0
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 2
    ORDER_TIME_GTC = 0

    def __init__(
        self,
        login=57576117,
        server="HFMarketsKE-Demo2",
        path=r"C:\MT5\VundiZones",
        trade_mode=0,
        symbols=("EURUSD.Z", "GBPUSD.Z", "XAUUSD"),
        now=None,
        order_ok=True,
        need_select=True,
    ):
        self.calls = []
        self.login, self.server, self.path, self.trade_mode = login, server, path, trade_mode
        self.symbols = set(symbols)
        self.now = now or pd.Timestamp("2026-12-02 10:00")
        self.order_ok = order_ok
        self.need_select = need_select  # real MT5: no ticks outside Market Watch
        self.requests = []

    def initialize(self, path=None, **kw):
        self.calls.append(("initialize", path))
        return True

    def shutdown(self):
        self.calls.append(("shutdown",))

    def last_error(self):
        return (0, "ok")

    def terminal_info(self):
        return NS(path=self.path)

    def account_info(self):
        return NS(
            login=self.login,
            server=self.server,
            trade_mode=self.trade_mode,
            currency="USD",
            balance=5000.0,
            leverage=100,
            margin_mode=2,
        )

    def symbol_select(self, name, enable=True):
        self.calls.append(("symbol_select", name, enable))
        self.selected = getattr(self, "selected", set()) | {name}
        return name in self.symbols

    def symbol_info(self, name):
        if name not in self.symbols:
            return None
        gold = name.startswith("XAU")
        return NS(
            name=name,
            trade_mode=4,
            trade_contract_size=100 if gold else 100000,
            digits=2 if gold else 5,
            point=0.01 if gold else 0.00001,
            volume_min=0.01,
            volume_max=50,
            volume_step=0.01,
            trade_stops_level=0,
            trade_freeze_level=0,
            swap_long=-1.0,
            swap_short=0.5,
            filling_mode=1,
        )

    def symbol_info_tick(self, name):
        if self.need_select and name not in getattr(self, "selected", set()):
            return None
        server_time = self.now + pd.Timedelta(hours=2)  # EU winter: UTC+2
        return NS(time=int(server_time.timestamp()), bid=1.1, ask=1.1001)

    def copy_rates_range(self, sym, tf, a, b):
        return [{"time": int(pd.Timestamp(a).timestamp()) + 60}]

    def copy_rates_from_pos(self, sym, tf, start, count):
        return np.array([1])

    def order_check(self, request):
        self.requests.append(request)
        return NS(
            retcode=0 if self.order_ok else 10019,
            comment="Done" if self.order_ok else "No money",
            margin=10.0,
        )


@pytest.fixture
def fake_mt5():
    return FakeMT5()
