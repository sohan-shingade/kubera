"""Submit XSectMomentumDaily via orchestrator.submit_signal()."""
from __future__ import annotations

import json
from pathlib import Path

from orchestrator import submit_signal

STAGE = Path(__file__).resolve().parent
sig = json.loads((STAGE / "signal.json").read_text())
strat_py = (STAGE / "strategy.py").read_text()
prelim = json.loads((STAGE / "prelim_backtest.json").read_text())

accepted, sig_id, failures = submit_signal(
    sig,
    strategy_py_content=strat_py,
    prelim_backtest_result=prelim,
)
print(f"signal_id: {sig_id}  accepted: {accepted}")
if not accepted:
    for f in failures:
        print(f"  [{f.category}] {f.message}")
        if f.suggested_fix:
            print(f"    fix: {f.suggested_fix}")
