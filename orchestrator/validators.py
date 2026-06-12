from __future__ import annotations
"""
Mechanical validators: structural checks that run BEFORE any LLM reasoning.

Why: LLMs are expensive and easy to social-engineer with plausible-sounding
nonsense. Most bad signals can be killed on structural grounds (missing OOS,
vague hypothesis, insufficient observations) without invoking an LLM.

Principle: if a check can be expressed as code, it should be code.
"""
import json
from pathlib import Path
from typing import Tuple
from dataclasses import dataclass

import jsonschema

from orchestrator import strategy_config as _sc

SCHEMA_DIR = Path(__file__).parent.parent / "schemas"


@dataclass
class ValidationResult:
    passed: bool
    category: str  # matches rejection.schema.json categories
    message: str
    suggested_fix: str | None = None


def _load_schema(name: str) -> dict:
    with open(SCHEMA_DIR / f"{name}.schema.json") as f:
        return json.load(f)


def _check_venue_allowlist(signal: dict, failures: list[ValidationResult]) -> None:
    """Second-pass venue check against strategy_config.yaml.

    The JSON schema already enforces venues is present and has exactly 1 item.
    This check enforces the CONTENT of that item against the live allowlist.
    """
    venues = signal.get("universe", {}).get("venues") or []
    if not venues:
        failures.append(ValidationResult(
            passed=False,
            category="execution_infeasible",
            message="universe.venues: required (list with exactly 1 entry from strategy_config allowed list)",
            suggested_fix="Add universe.venues: [\"hyperliquid\"] to your signal.json.",
        ))
        return
    if len(venues) != 1:
        failures.append(ValidationResult(
            passed=False,
            category="execution_infeasible",
            message=f"universe.venues: expected exactly 1 entry, got {len(venues)}",
            suggested_fix="Declare exactly one execution venue in universe.venues.",
        ))
        return
    v = venues[0]
    if v in _sc.blocked_venues():
        failures.append(ValidationResult(
            passed=False,
            category="execution_infeasible",
            message=f"universe.venues: '{v}' is blocked (see strategy_config.yaml)",
            suggested_fix=f"Use an allowed venue from {_sc.allowed_venues()}. '{v}' is currently blocked.",
        ))
    elif v not in _sc.allowed_venues():
        failures.append(ValidationResult(
            passed=False,
            category="execution_infeasible",
            message=f"universe.venues: '{v}' not in allowed list {_sc.allowed_venues()}",
            suggested_fix=f"Use one of the allowed venues: {_sc.allowed_venues()}",
        ))


def validate_signal_structure(signal: dict) -> Tuple[bool, list[ValidationResult]]:
    """
    Run all structural checks on a signal. Returns (all_passed, failures).
    Failures are ordered by severity — first failure is the primary rejection reason.
    """
    failures: list[ValidationResult] = []

    # 1. JSON Schema conformance
    schema = _load_schema("signal")
    try:
        jsonschema.validate(signal, schema)
    except jsonschema.ValidationError as e:
        failures.append(ValidationResult(
            passed=False,
            category="other",
            message=f"Schema validation failed: {e.message} at path {list(e.path)}",
            suggested_fix="Fix the structural error and resubmit"
        ))
        return False, failures  # don't bother with semantic checks if structure is broken

    # 1b. Venue allowlist check (strategy_config.yaml second pass).
    # JSON schema confirmed venues is present and has exactly 1 entry; now
    # check that the declared venue is allowed and not blocked.
    _check_venue_allowlist(signal, failures)
    if failures:
        return False, failures

    # 2. Economic hypothesis substance
    hyp = signal["economic_hypothesis"]
    vague_phrases = [
        "it correlates", "the data shows", "historically", "we observe",
        "pattern emerges", "significant relationship", "appears to predict"
    ]
    mechanism_lower = hyp["mechanism"].lower()
    if any(p in mechanism_lower for p in vague_phrases) and len(mechanism_lower) < 200:
        failures.append(ValidationResult(
            passed=False,
            category="insufficient_economic_hypothesis",
            message=(
                "Economic mechanism uses vague/correlational language without "
                "identifying specific frictions, participants, or behaviors. "
                "Pure correlation is not a hypothesis."
            ),
            suggested_fix=(
                "Identify WHO is on the other side of this trade and WHY they "
                "are willing to lose money. Example: 'retail chases momentum after "
                "earnings surprises, and market makers need to be compensated for "
                "inventory risk, creating predictable mean reversion over 3-5 days'."
            )
        ))

    # 3. OOS data sufficiency
    stats = signal["preliminary_stats"]
    if stats["observations"] < 252:  # one year of daily, rough floor
        failures.append(ValidationResult(
            passed=False,
            category="insufficient_oos_data",
            message=f"Only {stats['observations']} observations. Minimum 252 for meaningful statistics.",
            suggested_fix="Extend sample period or increase rebalance frequency to gather more observations."
        ))

    # 3b. OOS gap — sample_period.end must be at least 90 days in the past.
    # The Flint bridge backtests the window [sample_period.end + 1d, today]; if
    # that window is tiny, the bridge's OOS Sharpe is noise. Enforce a floor.
    from datetime import datetime, timezone, timedelta
    try:
        sample_end = datetime.strptime(stats["sample_period"]["end"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        today = datetime.now(tz=timezone.utc)
        gap_days = (today - sample_end).days
        if gap_days < 90:
            failures.append(ValidationResult(
                passed=False,
                category="insufficient_oos_gap",
                message=(
                    f"sample_period.end is only {gap_days} days ago. The Flint bridge "
                    f"will backtest on the window after that end date — too short a "
                    f"gap means the OOS Sharpe is noise. Require ≥90 days."
                ),
                suggested_fix=(
                    "Roll sample_period.end back to at least 90 days before today, "
                    "so the bridge has a meaningful OOS window to re-validate on."
                )
            ))
    except (KeyError, ValueError):
        # Shape-level errors already flagged by JSON Schema validation.
        pass

    # 4. Lookahead / survivorship bias red flags
    if signal["asset_class"] == "us_equities":
        if not signal["data_requirements"].get("point_in_time"):
            failures.append(ValidationResult(
                passed=False,
                category="lookahead_bias",
                message="US equities signal without point-in-time data flag. Fundamentals/restatements create lookahead risk.",
                suggested_fix="Confirm data is point-in-time (as-reported, no restatements) and set the flag."
            ))
        if not signal["data_requirements"].get("survivorship_bias_handled"):
            failures.append(ValidationResult(
                passed=False,
                category="survivorship_bias",
                message="US equities signal without survivorship-bias handling. Universe likely excludes delisted names.",
                suggested_fix="Use a universe that includes delistings (CRSP with delisting returns, not YFinance)."
            ))

    # 5. Multiple-testing disclosure
    tried = signal["prior_art_check"]["related_signals_tried"]
    is_sharpe = stats["in_sample_sharpe"]
    if tried > 20 and is_sharpe < 2.0:
        failures.append(ValidationResult(
            passed=False,
            category="multiple_testing_unadjusted_significant",
            message=(
                f"Researcher tried {tried} variants with IS Sharpe {is_sharpe:.2f}. "
                f"After multiple-testing adjustment, this is likely noise."
            ),
            suggested_fix=(
                "Either pre-register a single hypothesis before testing, or apply "
                "Bonferroni/BH correction and resubmit only if adjusted p-value is significant."
            )
        ))

    # 6. Capacity sanity check
    cap = hyp["expected_capacity_usd"]
    if cap < 10_000:
        failures.append(ValidationResult(
            passed=False,
            category="capacity_too_low",
            message=f"Expected capacity ${cap:,.0f} is below firm minimum ($10k).",
            suggested_fix="Either raise capacity estimate with justification, or pursue as research-only."
        ))

    # 7. Asset-class / venue sanity
    # crypto_perps is canonical; solana_perps is a deprecated alias that validates identically.
    if signal["asset_class"] in ("crypto_perps", "solana_perps"):
        sources = [s.lower() for s in signal["data_requirements"]["sources"]]
        valid_venues = ["drift", "hyperliquid", "jupiter", "orderly", "binance", "bybit", "okx", "pyth"]
        if not any(v in " ".join(sources) for v in valid_venues):
            failures.append(ValidationResult(
                passed=False,
                category="execution_infeasible",
                message="Crypto perps signal references no supported venue in data sources.",
                suggested_fix="Specify data sources from Drift, Hyperliquid, Jupiter, or Orderly."
            ))

    return (len(failures) == 0, failures)


def validate_strategy_structure(strategy: dict) -> Tuple[bool, list[ValidationResult]]:
    """Structural checks on a strategy before human signoff gate."""
    failures: list[ValidationResult] = []

    schema = _load_schema("strategy")
    try:
        jsonschema.validate(strategy, schema)
    except jsonschema.ValidationError as e:
        failures.append(ValidationResult(
            passed=False,
            category="other",
            message=f"Schema validation failed: {e.message}",
        ))
        return False, failures

    bt = strategy["backtest"]

    # Walk-forward vs static OOS divergence
    if bt.get("walk_forward_sharpe") is not None:
        static_oos = bt["oos_sharpe"]
        wf = bt["walk_forward_sharpe"]
        if abs(static_oos - wf) > 0.5 and wf < static_oos - 0.3:
            failures.append(ValidationResult(
                passed=False,
                category="overfitting_suspected",
                message=f"Static OOS Sharpe {static_oos:.2f} vs walk-forward {wf:.2f}. Gap suggests overfitting.",
                suggested_fix="Investigate parameter stability across walk-forward windows."
            ))

    # Correlation to existing book
    corr = bt.get("correlation_to_live_book")
    if corr is not None and abs(corr) > 0.7:
        failures.append(ValidationResult(
            passed=False,
            category="correlation_too_high",
            message=f"Correlation to live book = {corr:.2f}. Strategy adds little diversification.",
            suggested_fix="Either find differentiated alpha or replace correlated existing strategy."
        ))

    # Transaction costs eating edge
    tc = bt["transaction_costs_bps"]
    turnover = bt.get("turnover_annualized", 0)
    estimated_cost_drag_pct = tc * turnover / 10000
    # Rough: if cost drag > half of gross return, edge is fragile
    oos_sharpe = bt["oos_sharpe"]
    if oos_sharpe < 1.0 and estimated_cost_drag_pct > 0.05:
        failures.append(ValidationResult(
            passed=False,
            category="transaction_costs_kill_edge",
            message=(
                f"Transaction costs ({tc}bps * {turnover:.1f}x turnover) create "
                f"~{estimated_cost_drag_pct*100:.1f}% annual drag, and OOS Sharpe is only {oos_sharpe:.2f}."
            ),
            suggested_fix="Either reduce turnover, find cheaper execution venue, or abandon."
        ))

    return (len(failures) == 0, failures)
