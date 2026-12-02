"""Command line entry point.

vundi-zones config                 print the effective settings
vundi-zones verify [--calendar F]  read-only checks 1-9 of the demo account and terminal
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .clock import fmt_local, utc_now
from .config import ConfigError, load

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
    b.add_argument("--strategy", choices=["v0", "asia_fade"], default="asia_fade")
    b.add_argument("--data", default="data/history")
    b.add_argument("--rule", choices=["EU", "US"], default="EU")
    b.add_argument("--calendar", default="config/calendar_usd.csv")
    b.add_argument("--cost", type=float, default=1.0)
    b.add_argument("--out", default="results")
    b.add_argument("--tf", choices=["M1", "M15"], default="M15")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "config":
            print(load(args.config).summary())
            return 0
        handler = {"verify": _verify, "export": _export, "dst": _dst, "backtest": _backtest}[args.cmd]
        return handler(args)
    except ConfigError as e:
        print(f"Config error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
