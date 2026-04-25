"""Centralized strategy configuration.

Single source of truth for venue allowlist, paper-trade defaults, risk
knobs, and researcher policy. Read from firm/strategy_config.yaml at
import time; cached for the process lifetime.

Callers:
- orchestrator.scheduler — paper-config defaults, venue resolution
- scripts/backfill_paper_sessions — paper-config defaults
- orchestrator.validators — venue enforcement at signal-submit time
- orchestrator.routes (dashboard) — surfacing the config (read-only)

Restart the scheduler / dashboard after editing the YAML.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CONFIG_PATH = Path(__file__).resolve().parent.parent / "firm" / "strategy_config.yaml"

_cache: dict[str, Any] | None = None


def load_config(*, force_reload: bool = False) -> dict[str, Any]:
    """Load and cache the YAML config. Pass force_reload=True in tests."""
    global _cache
    if _cache is not None and not force_reload:
        return _cache
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"strategy_config.yaml not found at {CONFIG_PATH}. "
            f"Create it with the schema documented at the top of orchestrator/strategy_config.py."
        )
    with CONFIG_PATH.open() as fh:
        cfg = yaml.safe_load(fh) or {}
    _validate(cfg)
    _cache = cfg
    return cfg


def _validate(cfg: dict[str, Any]) -> None:
    venues = cfg.get("venues") or {}
    if not isinstance(venues.get("allowed"), list) or not venues["allowed"]:
        raise ValueError("strategy_config: venues.allowed must be a non-empty list")
    paper = cfg.get("paper") or {}
    for k in ("initial_capital_usd", "max_position_size", "kill_switch_pct"):
        if k not in paper:
            raise ValueError(f"strategy_config: paper.{k} is required")
    if not (0 < paper["max_position_size"] <= 1):
        raise ValueError("strategy_config: paper.max_position_size must be in (0, 1]")
    if not (0 < paper["kill_switch_pct"] <= 1):
        raise ValueError("strategy_config: paper.kill_switch_pct must be in (0, 1]")


def allowed_venues() -> list[str]:
    return list(load_config().get("venues", {}).get("allowed", []))


def blocked_venues() -> list[str]:
    return list(load_config().get("venues", {}).get("blocked", []))


def is_venue_allowed(venue: str) -> bool:
    return venue in allowed_venues() and venue not in blocked_venues()


def default_paper_config() -> dict[str, Any]:
    """Returns a fresh dict suitable for passing to flint_bridge.start_paper.
    Caller fills in 'venues' and 'market'."""
    p = dict(load_config().get("paper", {}))
    return {
        "initial_capital": p["initial_capital_usd"],
        "max_position_size": p["max_position_size"],
        "kill_switch_pct": p["kill_switch_pct"],
    }


def hourly_throttle_seconds() -> int:
    minutes = int(load_config().get("research", {}).get("hourly_dispatch_throttle_minutes", 60))
    return minutes * 60


def daily_signal_quota() -> int:
    return int(load_config().get("research", {}).get("daily_signal_quota", 50))
