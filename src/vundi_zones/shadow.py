"""Shadow forward test (stage 3): live signals and paper outcomes, no orders.

Every poll recomputes, from bars that have closed, the signals of each source over a short window
and the paper outcome of each signal with the same simulator as the backtest. It is stateless
apart from two append-only files, so a restart loses nothing:

    .artifacts/vzn-demo/shadow/signals.jsonl   one line per new signal (tradable or not)
    .artifacts/vzn-demo/shadow/outcomes.jsonl  one line per signal once its outcome is final

Sources: "plan" (zones from plans/<day>.json) and "v0" (mechanical zones, the control).
Read-only: uses copy_rates_from_pos and symbol_info only; nothing is sent to the broker.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .backtest.run import signals_for
from .backtest.simulator import simulate, time_exit_after
from .clock import fmt_local, trading_day
from .market_data import rates_to_frame
from .news import Calendar
from .plans import load_dir
from .signals import SignalRules

WINDOW_BARS = 20_000  # M1 bars (~14 trading days) for ATR, swings and value areas
SIGNAL_LOOKBACK = pd.Timedelta(days=2)
SOURCES = ("plan", "v0")


def signal_id(source: str, sig) -> str:
    return f"{source}|{sig.zone.key}|{sig.time:%Y-%m-%d %H:%M}"


def latest_m1(mt5, symbol: str, now: pd.Timestamp, rule: str) -> pd.DataFrame:
    info = mt5.symbol_info(symbol)
    point = getattr(info, "point", 0.0) if info else 0.0
    rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M1, 0, WINDOW_BARS)
    df = rates_to_frame(rates if rates is not None else [], rule, point)
    return df[df.index + pd.Timedelta(minutes=1) <= now]  # drop the forming bar


def _read_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def _append(path: Path, rows: list[dict]) -> None:
    if rows:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, default=str) + "\n")


def outcome_of(sig, m1: pd.DataFrame, now: pd.Timestamp) -> dict | None:
    """Final paper outcome, or None while it can still change."""
    tr = simulate(sig, m1)
    if tr is None:
        if now >= sig.expiry:
            return {"result": "no trade", "r": 0.0}
        return None
    if tr.exit_reason in ("stop", "target") or now >= time_exit_after(sig.time):
        return {
            "result": tr.exit_reason,
            "kind": tr.kind,
            "entry": tr.entry,
            "stop": tr.stop,
            "target": tr.target,
            "fill_time": tr.fill_time,
            "exit_time": tr.exit_time,
            "exit": tr.exit,
            "r": round(tr.r, 3),
        }
    return None


def poll(
    mt5,
    symbols: dict[str, str],
    now: pd.Timestamp,
    out_dir: str,
    plan_dir: str,
    calendar: Calendar | None,
    rule: str = "EU",
    rules: SignalRules | None = None,
) -> dict:
    """One pass. symbols: logical -> broker symbol. Returns counts and messages."""
    rules = rules or SignalRules()
    out = Path(out_dir)
    sig_path, out_path = out / "signals.jsonl", out / "outcomes.jsonl"
    known, finished = _read_ids(sig_path), _read_ids(out_path)
    today = trading_day(now)
    plan_zones, problems = load_dir(plan_dir, [today - pd.Timedelta(days=1), today])
    new_sigs, new_outs, notes = [], [], list(problems)
    for logical, broker in symbols.items():
        m1 = latest_m1(mt5, broker, now, rule)
        if len(m1) < 2000:
            notes.append(f"{logical}: only {len(m1)} M1 bars")
            continue
        for source in SOURCES:
            if source == "plan" and not any(z.instrument == logical for z in plan_zones):
                continue
            for sig in signals_for(logical, m1, calendar, rules, source, plan_zones, closed_by=now):
                if sig.time < now - SIGNAL_LOOKBACK:
                    continue
                sid = signal_id(source, sig)
                if sid not in known:
                    known.add(sid)
                    new_sigs.append(
                        {
                            "id": sid,
                            "source": source,
                            "symbol": logical,
                            "zone": sig.zone.key,
                            "side": sig.zone.side,
                            "time": sig.time,
                            "mode": sig.mode,
                            "tradable": sig.tradable,
                            "blocked": sig.blocked,
                            "near": sig.zone.near,
                            "far": sig.zone.far,
                            "stop": sig.stop,
                            "target": sig.zone.main,
                            "b_entry": sig.b_entry,
                            "f_entry": sig.f_entry,
                            "close": sig.bar_close,
                            "b_r": sig.b_r,
                            "f_r": sig.f_r,
                            "c_r": sig.c_r,
                            "expiry": sig.expiry,
                            "notes": sig.notes,
                            "seen_at": now,
                        }
                    )
                if sig.tradable and sid not in finished:
                    oc = outcome_of(sig, m1, now)
                    if oc is not None:
                        finished.add(sid)
                        new_outs.append(
                            {"id": sid, "source": source, "symbol": logical, "decided_at": now, **oc}
                        )
    _append(sig_path, new_sigs)
    _append(out_path, new_outs)
    return {
        "time": fmt_local(now),
        "new_signals": new_sigs,
        "new_outcomes": new_outs,
        "notes": notes,
        "plan_zones": len(plan_zones),
    }


def report(out_dir: str) -> dict:
    """Paper results per source from outcomes.jsonl (no portfolio limits applied)."""
    p = Path(out_dir) / "outcomes.jsonl"
    rows = (
        [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []
    )
    res = {}
    for source in SOURCES:
        trades = [r for r in rows if r["source"] == source and r["result"] != "no trade"]
        rs = [r["r"] for r in trades]
        wins = [x for x in rs if x > 0]
        losses = [x for x in rs if x < 0]
        res[source] = {
            "signals_final": sum(1 for r in rows if r["source"] == source),
            "trades": len(rs),
            "win_rate": round(len(wins) / len(rs), 3) if rs else None,
            "expectancy_r": round(sum(rs) / len(rs), 3) if rs else None,
            "total_r": round(sum(rs), 2),
            "profit_factor": round(sum(wins) / -sum(losses), 2) if losses else None,
        }
    return res
