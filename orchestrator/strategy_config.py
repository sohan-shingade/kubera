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


def coordination_backend() -> str:
    """Coordination backbone selector: 'honker' or 'polling'.

    Default 'polling' preserves v1 behavior — nothing in the system changes
    behavior until this is flipped to 'honker'. See KUBERA_V2_DESIGN.md §0
    decision (2026-06-10): the v1 polling scheduler is the tested fallback.
    """
    backend = str(load_config().get("coordination", {}).get("backend", "polling"))
    if backend not in ("honker", "polling"):
        raise ValueError(
            f"strategy_config: coordination.backend must be 'honker' or 'polling', got {backend!r}"
        )
    return backend


def spend_breaker_limits() -> tuple[float, int]:
    """Hard-spend-breaker limits (KUBERA_V2_DESIGN.md §7, audit H5).

    Returns (max_spend_today_usd, max_sessions_today). Reads from the optional
    `spend_breaker` block of strategy_config.yaml with the design defaults
    (15 USD, 25 sessions) so a config without the block keeps the spec values.
    """
    sb = load_config().get("spend_breaker") or {}
    max_spend = float(sb.get("max_spend_today_usd", 15))
    max_sessions = int(sb.get("max_sessions_today", 25))
    return max_spend, max_sessions


def queue_depth_cap() -> int:
    """Max pending items per queue (KUBERA_V2_DESIGN.md §7). Default 20."""
    sb = load_config().get("spend_breaker") or {}
    return int(sb.get("queue_depth_cap", 20))


def agent_backend() -> str:
    """Real-mode agent dispatch backend: 'subprocess' or 'sdk'.

    Default 'subprocess' preserves v1 behavior — the legacy `claude -p`
    Popen/run path stays the tested fallback. Flip to 'sdk' to route real-mode
    dispatch through orchestrator.agent_runtime (Claude Agent SDK, P0.6). Mock
    mode is unaffected. See KUBERA_V2_DESIGN.md §0b.
    """
    backend = str(load_config().get("agents", {}).get("backend", "subprocess"))
    if backend not in ("subprocess", "sdk"):
        raise ValueError(
            f"strategy_config: agents.backend must be 'subprocess' or 'sdk', got {backend!r}"
        )
    return backend
