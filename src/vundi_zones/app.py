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

    try:
        import MetaTrader5 as mt5  # noqa: N813  (Windows only)
    except ImportError:
        print("MetaTrader5 is not installed: run `uv sync --extra mt5` on the Windows PC")
        return 2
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vundi-zones", description="Vundi Zones (Bot 2)")
    ap.add_argument("--config", default="config/bot.toml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("config", help="print the effective settings")
    v = sub.add_parser("verify", help="read-only account and terminal checks 1-9")
    v.add_argument("--calendar", default=None, help="calendar CSV (time_utc,currency,title,impact)")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "config":
            print(load(args.config).summary())
            return 0
        return _verify(args)
    except ConfigError as e:
        print(f"Config error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
