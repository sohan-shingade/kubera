"""Verify the kubera + flint venv is set up correctly for the bridge.

Run: python kubera/tests/test_imports.py

If any import fails, run: pip install -e ./flint && pip install -e ./kubera
"""
from __future__ import annotations


def main() -> None:
    # Flint backtest path
    from flint.backtest.engine import BacktestEngine  # noqa: F401
    from flint.analytics.metrics import compute_metrics, MetricsSummary  # noqa: F401
    from flint.models import Candle, Signal, BacktestResult  # noqa: F401
    from flint.strategy.base import Strategy  # noqa: F401
    from flint.strategy.loader import validate_strategy_code, load_user_strategy  # noqa: F401

    # Flint paper / store path
    from flint.store import FlintStore  # noqa: F401
    from flint.paper.session_store import PaperSessionStore  # noqa: F401
    from flint.providers.drift_candles import DriftCandleProvider  # noqa: F401

    # Kubera ledger
    from orchestrator.ledger import init_ledger, ledger, LEDGER_PATH  # noqa: F401

    print("All imports OK.")


if __name__ == "__main__":
    main()
