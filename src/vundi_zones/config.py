"""Typed settings for Vundi Zones, loaded from config/bot.toml (no secrets in it)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_SYMBOLS: dict[str, tuple[str, ...]] = {
    "EURUSD": ("EURUSD.Z", "EURUSD"),
    "GBPUSD": ("GBPUSD.Z", "GBPUSD"),
    "XAUUSD": ("XAUUSDb", "XAUUSD.Z", "XAUUSD"),
}


class ConfigError(ValueError):
    """The settings file is missing a value or holds an unsafe one."""


@dataclass(frozen=True)
class AccountSettings:
    login: int
    server: str
    terminal_path: str
    forbidden_logins: tuple[int, ...] = ()
    magic: int = 2612001


@dataclass(frozen=True)
class RiskSettings:
    sizing_balance_usd: float = 1000.0
    risk_per_trade_usd: float = 10.0
    daily_loss_stop_usd: float = 30.0
    max_consecutive_losses: int = 2
    min_reward_risk: float = 2.0


@dataclass(frozen=True)
class ExecutionSettings:
    enabled: bool = False  # False = dry run: decisions are journaled, nothing is sent
    strategy: str = "orb"
    max_entry_delay_min: float = 5.0  # skip a signal older than this after its bar closed
    max_drift_risk: float = 0.25  # skip if price moved more than this x the planned risk


@dataclass(frozen=True)
class Settings:
    account: AccountSettings
    risk: RiskSettings = field(default_factory=RiskSettings)
    symbols: dict[str, tuple[str, ...]] = field(default_factory=lambda: dict(DEFAULT_SYMBOLS))
    server_dst_rule: str = "EU"
    execution: ExecutionSettings = field(default_factory=ExecutionSettings)

    def summary(self) -> str:
        r = self.risk
        return (
            f"account {self.account.login} on {self.account.server} | magic {self.account.magic} | "
            f"risk ${r.risk_per_trade_usd:g}/trade on a ${r.sizing_balance_usd:g} sizing balance, "
            f"day stop ${r.daily_loss_stop_usd:g}, stop after {r.max_consecutive_losses} losses, "
            f"min {r.min_reward_risk:g}R | symbols {', '.join(self.symbols)}"
        )


def _validate(s: Settings) -> Settings:
    a, r = s.account, s.risk
    if a.login in a.forbidden_logins:
        raise ConfigError(f"login {a.login} is listed as forbidden (another bot's account)")
    if not a.terminal_path:
        raise ConfigError("account.terminal_path is required: Bot 2 attaches only to its own terminal")
    if r.risk_per_trade_usd <= 0 or r.sizing_balance_usd <= 0:
        raise ConfigError("risk values must be positive")
    if r.risk_per_trade_usd > 0.02 * r.sizing_balance_usd:
        raise ConfigError("risk per trade above 2% of the sizing balance is not allowed")
    if r.daily_loss_stop_usd < r.risk_per_trade_usd:
        raise ConfigError("the daily loss stop must be at least one trade's risk")
    if r.min_reward_risk < 1.0:
        raise ConfigError("min_reward_risk below 1.0 is not allowed")
    if s.server_dst_rule not in ("EU", "US"):
        raise ConfigError("clock.server_dst_rule must be EU or US")
    if not s.symbols:
        raise ConfigError("at least one symbol is required")
    if s.execution.strategy != "orb":
        raise ConfigError("execution.strategy must be orb (the only strategy with an order engine)")
    return s


def from_dict(data: dict) -> Settings:
    try:
        acc = data["account"]
        account = AccountSettings(
            login=int(acc["login"]),
            server=str(acc["server"]),
            terminal_path=str(acc["terminal_path"]),
            forbidden_logins=tuple(int(x) for x in acc.get("forbidden_logins", ())),
            magic=int(acc.get("magic", 2612001)),
        )
    except KeyError as e:
        raise ConfigError(f"missing setting account.{e.args[0]}") from None
    risk = RiskSettings(**data.get("risk", {}))
    symbols = {k.upper(): tuple(v) for k, v in data.get("symbols", DEFAULT_SYMBOLS).items()}
    rule = data.get("clock", {}).get("server_dst_rule", "EU")
    execution = ExecutionSettings(**data.get("execution", {}))
    return _validate(
        Settings(account=account, risk=risk, symbols=symbols, server_dst_rule=rule, execution=execution)
    )


def load(path: str | Path = "config/bot.toml") -> Settings:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"{p} not found: copy config/bot.example.toml to config/bot.toml")
    with p.open("rb") as f:
        return from_dict(tomllib.load(f))
