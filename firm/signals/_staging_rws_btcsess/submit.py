"""Submit the staged r_ws signal via orchestrator.submit_signal with all
three artifacts (signal.json, strategy.py, prelim_backtest.json)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path("/Users/sohan/Documents/kubera_dev/kubera-dashboard")
sys.path.insert(0, str(REPO))

STAGING = REPO / "firm" / "signals" / "_staging_rws_btcsess"

from orchestrator import submit_signal  # noqa: E402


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
