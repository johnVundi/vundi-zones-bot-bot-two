"""Command line entry point.

vundi-zones config                 print the effective settings
vundi-zones verify [--calendar F]  read-only checks 1-9 of the demo account and terminal
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from . import __version__
from .clock import fmt_local, utc_now
from .config import ConfigError, load
from .news import Calendar

REPORT_DIR = Path(".artifacts/vzn-demo/reports")


def _verify(args) -> int:
    from .account_check import FAIL, AccountCheck

    mt5 = _mt5()
    settings = load(args.config)
    now = utc_now()
    results = AccountCheck(mt5, settings, now).run(args.calendar)
    lines = [f"Vundi Zones {__version__} verify, {fmt_local(now)}", settings.summary(), ""]
    lines += [r.line() for r in results]
    failed = any(r.status == FAIL for r in results)
    lines += ["", "RESULT: " + ("FAIL" if failed else "PASS (read-only checks 1-9)")]
    text = "\n".join(lines)
    print(text)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / f"verify-{now:%Y%m%d-%H%M}.txt"
    out.write_text(text + "\n", encoding="utf-8")
    print(f"\nSaved {out}")
    return 1 if failed else 0


def _mt5():
    try:
        import MetaTrader5 as mt5  # noqa: N813  (Windows only)
    except ImportError:
        raise SystemExit(
            "MetaTrader5 is not installed: run `uv sync --extra mt5` on the Windows PC"
        ) from None
    return mt5


def _export(args) -> int:
    from .history_export import export

    end = args.to or f"{utc_now():%Y-%m-%d}"
    for r in export(_mt5(), load(args.config), args.start, end, args.out, timeframe=args.tf):
        print(r)
    return 0


def _dst(args) -> int:
    from .dst_check import infer_rule
    from .market_data import load_m1_csv

    gold = load_m1_csv(f"{args.data}/XAUUSD_{args.tf}.csv", clock="utc")  # keep server time: no conversion
    res = infer_rule(gold)
    print(res)
    return 0 if res["rule"] != "unknown" else 1


def _backtest(args) -> int:
    import json

    from .backtest.run import run

    res = run(
        args.data,
        ["EURUSD", "GBPUSD", "XAUUSD"],
        args.period,
        args.rule,
        args.calendar,
        args.cost,
        out_dir=args.out,
        timeframe=args.tf,
        strategy=args.strategy,
    )
    print(
        json.dumps(
            {k: res[k] for k in ("period", "from", "to", "candidates", "refused", "all")},
            indent=2,
            default=str,
        )
    )
    return 0


SHADOW_DIR = ".artifacts/vzn-demo/shadow"


def _attach(mt5, settings) -> dict[str, str]:
    """Attach read-only to Bot 2's own terminal and account; resolve broker symbols."""
    a = settings.account
    if not mt5.initialize(path=a.terminal_path):
        raise SystemExit(f"cannot attach to {a.terminal_path}: {mt5.last_error()}")
    acc = mt5.account_info()
    if acc is None or acc.login != a.login or acc.login in a.forbidden_logins:
        mt5.shutdown()
        raise SystemExit(f"terminal is not logged in to {a.login}: refusing to run")
    symbols = {}
    for logical, cands in settings.symbols.items():
        for c in cands:
            info = mt5.symbol_info(c)
            if info is not None and info.trade_mode == 4:
                mt5.symbol_select(c, True)
                symbols[logical] = c
                break
    return symbols


def _print_poll(res: dict) -> None:
    print(
        f"[{res['time']}] plan zones: {res['plan_zones']}, new signals: {len(res['new_signals'])}, "
        f"new outcomes: {len(res['new_outcomes'])}"
    )
    for s in res["new_signals"]:
        flag = "SIGNAL" if s["tradable"] else "skip  "
        why = s["blocked"] or "; ".join(s["notes"]) or s["mode"]
        print(f"  {flag} {s['source']:<4} {s['symbol']} {s['side']:<5} {s['zone']} at {s['time']} ({why})")
    for o in res["new_outcomes"]:
        print(f"  RESULT {o['source']:<4} {o['symbol']} {o['result']} {o['r']:+.2f}R  ({o['id']})")
    for n in res["notes"]:
        print(f"  note: {n}")


def _shadow(args) -> int:
    import time

    from .shadow import poll

    mt5 = _mt5()
    settings = load(args.config)
    symbols = _attach(mt5, settings)
    calendar = Calendar.from_csv(args.calendar)
    print(f"Shadow test on {settings.account.login}: {symbols}. Signals only, no orders. Ctrl+C stops.")
    try:
        while True:
            _print_poll(
                poll(mt5, symbols, utc_now(), args.out, args.plans, calendar, settings.server_dst_rule)
            )
            if args.once:
                return 0
            now = utc_now()
            nxt = now.floor("30min") + pd.Timedelta(minutes=30, seconds=20)
            time.sleep(max(5.0, (nxt - utc_now()).total_seconds()))
    except KeyboardInterrupt:
        print("stopped")
        return 0
    finally:
        mt5.shutdown()


def _run(args) -> int:
    import time

    from .executor import Executor

    mt5 = _mt5()
    settings = load(args.config)
    symbols = _attach(mt5, settings)
    ex = Executor(mt5, settings, symbols, args.out, args.stop_file, Calendar.from_csv(args.calendar))
    mode = "LIVE DEMO ORDERS" if settings.execution.enabled else "DRY RUN (nothing is sent)"
    print(
        f"Vundi Zones order engine on {settings.account.login}: {mode}. London ORB execution test "
        f"(ADR 0004). Stop new orders: create {args.stop_file}. Ctrl+C stops."
    )
    why = ex.guard()
    if why:
        print(f"WARNING: {why}: orders will be refused until fixed")
    try:
        while True:
            now = utc_now()
            for e in ex.step(now):
                detail = e.get("reason") or e.get("request", {}).get("comment", "")
                print(f"[{fmt_local(now)}] {e['event']}: {e.get('tag', '')} {detail}")
            if args.once:
                return 0
            time.sleep(max(5.0, 60 - utc_now().second + 2))
    except KeyboardInterrupt:
        print("stopped (open positions keep their server-side stop and target)")
        return 0
    finally:
        mt5.shutdown()


def _shadow_report(args) -> int:
    import json

    from .shadow import report

    print(json.dumps(report(args.out), indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vundi-zones", description="Vundi Zones (Bot 2)")
    ap.add_argument("--config", default="config/bot.toml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("config", help="print the effective settings")
    v = sub.add_parser("verify", help="read-only account and terminal checks 1-9")
    v.add_argument("--calendar", default=None, help="calendar CSV (time_utc,currency,title,impact)")
    e = sub.add_parser("export", help="read-only M1 history export")
    e.add_argument("--from", dest="start", default="2022-01-01")
    e.add_argument("--to", default=None)
    e.add_argument("--out", default="data/history")
    e.add_argument("--tf", choices=["M1", "M15"], default="M15")
    dp = sub.add_parser("dst", help="infer the server's daylight-saving rule from gold history")
    dp.add_argument("--data", default="data/history")
    dp.add_argument("--tf", choices=["M1", "M15"], default="M15")
    b = sub.add_parser("backtest", help="run the strategy v0 backtest")
    b.add_argument("--period", choices=["dev", "holdout"], required=True)
    b.add_argument("--strategy", choices=["v0", "asia_fade", "orb"], default="orb")
    b.add_argument("--data", default="data/history")
    b.add_argument("--rule", choices=["EU", "US"], default="EU")
    b.add_argument("--calendar", default="config/calendar_usd.csv")
    b.add_argument("--cost", type=float, default=1.0)
    b.add_argument("--out", default="results")
    b.add_argument("--tf", choices=["M1", "M15"], default="M15")
    sh = sub.add_parser("shadow", help="live signals and paper outcomes, no orders")
    sh.add_argument("--once", action="store_true")
    sh.add_argument("--plans", default="plans")
    sh.add_argument("--calendar", default="config/calendar_usd.csv")
    sh.add_argument("--out", default=SHADOW_DIR)
    rn = sub.add_parser("run", help="order engine: London ORB execution test")
    rn.add_argument("--once", action="store_true")
    rn.add_argument("--calendar", default="config/calendar_usd.csv")
    rn.add_argument("--out", default=".artifacts/vzn-demo/exec")
    rn.add_argument("--stop-file", default=".artifacts/vzn-demo/STOP")
    sr = sub.add_parser("shadow-report", help="paper results per source")
    sr.add_argument("--out", default=SHADOW_DIR)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "config":
            print(load(args.config).summary())
            return 0
        handler = {
            "verify": _verify,
            "export": _export,
            "dst": _dst,
            "backtest": _backtest,
            "shadow": _shadow,
            "shadow-report": _shadow_report,
            "run": _run,
        }[args.cmd]
        return handler(args)
    except ConfigError as e:
        print(f"Config error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
