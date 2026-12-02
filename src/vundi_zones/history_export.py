"""Read-only bar history export (M1 or M15) from Bot 2's terminal to data/history/.

Writes <LOGICAL>_<TF>.csv in MT5 *server* time with spread in points (as MT5 stores it), plus
<LOGICAL>_M1.json with symbol, point, digits, rows, first/last bar and a SHA-256 of the CSV.
Nothing is sent to the broker.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import pandas as pd

from .config import Settings

COLUMNS = ["time", "open", "high", "low", "close", "tick_volume", "spread"]


def _resolve(mt5, candidates) -> str | None:
    for c in candidates:
        info = mt5.symbol_info(c)
        if info is not None and info.trade_mode == 4:
            mt5.symbol_select(c, True)
            return c
    return None


def export(
    mt5,
    settings: Settings,
    start: str,
    end: str,
    out_dir: str = "data/history",
    retries: int = 2,
    wait_s: float = 2.0,
    timeframe: str = "M1",
) -> list[dict]:
    a = settings.account
    if not mt5.initialize(path=a.terminal_path):
        raise SystemExit(f"cannot attach to {a.terminal_path}: {mt5.last_error()}")
    try:
        acc = mt5.account_info()
        if acc is None or acc.login != a.login or acc.login in a.forbidden_logins:
            raise SystemExit(f"terminal is not logged in to {a.login}: refusing to export")
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        results = []
        bounds = [pd.Timestamp(start), *pd.date_range(start, end, freq="MS"), pd.Timestamp(end)]
        months = pd.DatetimeIndex(bounds).unique().sort_values()
        for logical, cands in settings.symbols.items():
            sym = _resolve(mt5, cands)
            if sym is None:
                results.append({"symbol": logical, "error": "no tradeable symbol"})
                continue
            info = mt5.symbol_info(sym)
            parts = []
            for a_, b_ in zip(months[:-1], months[1:], strict=True):
                rates = None
                for attempt in range(retries + 1):  # old months may still be downloading
                    rates = mt5.copy_rates_range(
                        sym, getattr(mt5, f"TIMEFRAME_{timeframe}"), a_.to_pydatetime(), b_.to_pydatetime()
                    )
                    if (rates is not None and len(rates)) or attempt == retries:
                        break
                    time.sleep(wait_s)
                if rates is not None and len(rates):
                    parts.append(pd.DataFrame(rates))
            if not parts:
                results.append({"symbol": logical, "broker_symbol": sym, "error": "no bars"})
                continue
            df = pd.concat(parts).drop_duplicates("time").sort_values("time")
            df["time"] = pd.to_datetime(df["time"], unit="s").dt.strftime("%Y-%m-%d %H:%M")
            csv_path = out / f"{logical}_{timeframe}.csv"
            df[COLUMNS].to_csv(csv_path, index=False)
            meta = {
                "symbol": logical,
                "broker_symbol": sym,
                "point": info.point,
                "digits": info.digits,
                "clock": "server",
                "timeframe": timeframe,
                "rows": int(len(df)),
                "first": df["time"].iloc[0],
                "last": df["time"].iloc[-1],
                "account": a.login,
                "server": a.server,
                "sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
            }
            gap_days = (pd.Timestamp(meta["first"]) - pd.Timestamp(start)).days
            if gap_days > 7:
                meta["warning"] = (
                    f"history starts {gap_days} days after {start}: set MT5 Tools > Options > "
                    "Charts > Max bars in chart = Unlimited, restart the terminal, export again"
                )
            (out / f"{logical}_{timeframe}.json").write_text(json.dumps(meta, indent=2))
            results.append(meta)
        return results
    finally:
        mt5.shutdown()
