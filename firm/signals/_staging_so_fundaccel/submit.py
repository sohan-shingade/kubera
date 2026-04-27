"""Submit the staged researcher_so signal via orchestrator.submit_signal."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
STAGING = Path(__file__).resolve().parent

sys.path.insert(0, str(REPO))
from orchestrator import submit_signal


def main() -> int:
    signal = json.loads((STAGING / "signal.json").read_text())
    strategy_py = (STAGING / "strategy.py").read_text()
    prelim = json.loads((STAGING / "prelim_backtest.json").read_text())

    accepted, sig_id, failures = submit_signal(
        signal,
        strategy_py_content=strategy_py,
        prelim_backtest_result=prelim,
    )
    print(f"signal_id: {sig_id}")
    if accepted:
        print(f"OK accepted into under_review: {sig_id}")
        return 0
    print(f"REJECTED ({len(failures)} failure(s)):")
    for f in failures:
        print(f"  [{f.category}] {f.message}")
        if getattr(f, "suggested_fix", None):
            print(f"    fix: {f.suggested_fix}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
