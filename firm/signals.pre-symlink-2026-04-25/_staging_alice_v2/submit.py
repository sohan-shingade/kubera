"""Submit the staged signal + strategy + prelim through orchestrator.submit_signal."""
import json
from pathlib import Path

from orchestrator import submit_signal

STAGING = Path('firm/signals/_staging_alice_v2')
sig = json.loads((STAGING / 'signal.json').read_text())
strategy_code = (STAGING / 'strategy.py').read_text()
prelim = json.loads((STAGING / 'prelim_backtest.json').read_text())

accepted, sig_id, failures = submit_signal(
    signal=sig,
    strategy_py_content=strategy_code,
    prelim_backtest_result=prelim,
)
print(f"signal_id: {sig_id}")
print(f"accepted: {accepted}")
if not accepted:
    for f in failures:
        print(f"  [{f.category}] {f.message}")
        if f.suggested_fix:
            print(f"    fix: {f.suggested_fix}")
