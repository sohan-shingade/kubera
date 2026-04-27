"""Bug-loop: tech runs flint v1.4.x's Optuna optimizer when the initial
backtest's OOS Sharpe is in a marginal band, and records the best
params + improved metric on the strategy row.

Pre-fix: the tech step accepted whatever Sharpe the initial backtest
produced. Marginal signals (just-barely-promotable, e.g. 0.7) shipped to
paper unchanged; signals that needed a small parameter sweep to clear
the bar were rejected outright.

Invariant: orchestrator.scheduler.optimize_marginal_strategy returns
- a result dict {"best_sharpe": float, "best_params": dict} when current
  Sharpe is in the configured band AND the optimizer beats it by the
  configured improvement threshold;
- None when Sharpe is already strong (no point optimizing) OR when
  optimization fails / yields no improvement.
"""
from __future__ import annotations

from orchestrator import scheduler


_DEMO_CODE = "from flint.strategy.base import Strategy\n\nclass Foo(Strategy): pass\n"


def test_helper_exposed():
    assert hasattr(scheduler, "optimize_marginal_strategy")
    assert hasattr(scheduler, "start_optimize_run")
    assert hasattr(scheduler, "fetch_optimize_results")


def test_skips_optimization_when_sharpe_above_band(monkeypatch):
    """Above-band Sharpe (already strong) → no optimization call, return None."""
    called = {"start": 0}
    monkeypatch.setattr(scheduler, "start_optimize_run",
                         lambda *a, **kw: called.__setitem__("start", called["start"] + 1) or "run_x")
    out = scheduler.optimize_marginal_strategy(
        code=_DEMO_CODE, market="BTC-PERP", current_sharpe=1.5,
        marginal_band=(0.6, 1.0),
    )
    assert out is None
    assert called["start"] == 0, "optimizer must NOT be invoked for non-marginal signals"


def test_skips_optimization_when_sharpe_below_band(monkeypatch):
    """Below-band Sharpe (hopeless) → no optimization call, return None."""
    called = {"start": 0}
    monkeypatch.setattr(scheduler, "start_optimize_run",
                         lambda *a, **kw: called.__setitem__("start", called["start"] + 1) or "run_x")
    out = scheduler.optimize_marginal_strategy(
        code=_DEMO_CODE, market="BTC-PERP", current_sharpe=0.2,
        marginal_band=(0.6, 1.0),
    )
    assert out is None
    assert called["start"] == 0


def test_runs_optimization_when_in_band_and_returns_improved(monkeypatch):
    """In-band Sharpe + optimizer finds a better config → return dict."""
    monkeypatch.setattr(scheduler, "start_optimize_run", lambda *a, **kw: "run_42")
    monkeypatch.setattr(
        scheduler, "fetch_optimize_results",
        lambda run_id, **kw: {
            "status": "completed",
            "best_value": 1.35,
            "best_params": {"lookback": 48, "z_threshold": 2.5},
        },
    )
    out = scheduler.optimize_marginal_strategy(
        code=_DEMO_CODE, market="BTC-PERP", current_sharpe=0.75,
        marginal_band=(0.6, 1.0), improvement_min=0.2,
    )
    assert out is not None
    assert out["best_sharpe"] == 1.35
    assert out["best_params"] == {"lookback": 48, "z_threshold": 2.5}


def test_returns_none_when_optimizer_offers_marginal_improvement(monkeypatch):
    """In-band Sharpe but optimizer barely improves → return None."""
    monkeypatch.setattr(scheduler, "start_optimize_run", lambda *a, **kw: "run_43")
    monkeypatch.setattr(
        scheduler, "fetch_optimize_results",
        lambda run_id, **kw: {
            "status": "completed",
            "best_value": 0.78,  # current is 0.75 → improvement = 0.03
            "best_params": {"lookback": 36},
        },
    )
    out = scheduler.optimize_marginal_strategy(
        code=_DEMO_CODE, market="BTC-PERP", current_sharpe=0.75,
        marginal_band=(0.6, 1.0), improvement_min=0.2,
    )
    assert out is None, "must not surface improvements smaller than improvement_min"


def test_returns_none_when_flint_unreachable(monkeypatch):
    """Flint down → start_optimize_run returns None → helper returns None."""
    monkeypatch.setattr(scheduler, "start_optimize_run", lambda *a, **kw: None)
    out = scheduler.optimize_marginal_strategy(
        code=_DEMO_CODE, market="BTC-PERP", current_sharpe=0.8,
        marginal_band=(0.6, 1.0),
    )
    assert out is None


def test_returns_none_when_optimizer_times_out(monkeypatch):
    """fetch_optimize_results returns None (timeout) → helper returns None."""
    monkeypatch.setattr(scheduler, "start_optimize_run", lambda *a, **kw: "run_44")
    monkeypatch.setattr(scheduler, "fetch_optimize_results",
                         lambda run_id, **kw: None)
    out = scheduler.optimize_marginal_strategy(
        code=_DEMO_CODE, market="BTC-PERP", current_sharpe=0.8,
        marginal_band=(0.6, 1.0),
    )
    assert out is None
