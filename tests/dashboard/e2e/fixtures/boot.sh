#!/usr/bin/env bash
# boot.sh — Launch the dashboard on port 5001 against a fixture SQLite DB.
#
# Seeded rows (required by e2e suite):
#   agents:     researcher_e2e (researcher)
#   signals:    sig_e2e        (submitted by researcher_e2e)
#   strategies: str_playwright (starts as backtested, promoted to live_pending_signoff)
#               str_e2e_paper  (paper_trading stage, for LIVE/PAPER page coverage)
#
# Usage:
#   bash tests/dashboard/e2e/fixtures/boot.sh &
#   <run tests>
#   kill %1 || true
#
# The DB file is written to tests/dashboard/e2e/_fixture.db and is recreated
# fresh on every boot.sh run so tests always start from a clean state.
#
# Environment:
#   KUBERA_TEST=1   — suppresses scheduler auto-start inside the app
#   PORT            — override port (default 5001)
set -euo pipefail
export KUBERA_TEST=1
PORT="${PORT:-5001}"

# Resolve project root (two levels up from fixtures/)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$SCRIPT_DIR/../../../.."
cd "$ROOT"

python -c "
import sys, pathlib, sqlite3, importlib

# ---- resolve ledger module ----
# NOTE: 'from orchestrator import ledger' resolves to the ledger() context
# manager function (see orchestrator/__init__.py). We need the *module* object.
importlib.import_module('orchestrator.ledger')
L = sys.modules['orchestrator.ledger']

db = pathlib.Path('tests/dashboard/e2e/_fixture.db')
db.parent.mkdir(parents=True, exist_ok=True)
if db.exists():
    db.unlink()

# ---- seed fixture DB ----
L.LEDGER_PATH = str(db)
L.init_ledger(path=db, seed_rules=True)

# agent + signal + strategy (backtested)
L.seed_test_parents(
    str(db),
    researcher_id='researcher_e2e',
    signal_id='sig_e2e',
    strategy_id='str_playwright',
)
# Also seed str_e2e_paper for paper/live page coverage
conn = sqlite3.connect(str(db))
conn.row_factory = sqlite3.Row
conn.execute(
    \"\"\"INSERT OR IGNORE INTO strategies
       (strategy_id, parent_signal_id, created_at, artifact_path,
        stage, stage_entered_at)
       VALUES ('str_e2e_paper', 'sig_e2e', datetime('now'), '', 'paper_trading', datetime('now'))\"\"\"
)
conn.commit()
conn.close()

# Promote str_playwright through the stages to live_pending_signoff
for from_s, to_s in [
    ('backtested',       'paper_trading'),
    ('paper_trading',    'live_simulated'),
    ('live_simulated',   'live_pending_signoff'),
]:
    L.promote_strategy_stage(str(db), 'str_playwright', from_s, to_s, 'boot.sh')

print('[boot.sh] DB seeded OK at', str(db), file=sys.stderr)

# ---- start the app ----
from orchestrator.dashboard import create_app
app = create_app(testing=True)
app.run(host='127.0.0.1', port=$PORT, threaded=True)
"
