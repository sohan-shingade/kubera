"""Vercel serverless entry point.

Vercel's @vercel/python runtime imports `app` from this file. We expose
the WSGI Flask instance, configured for read-only cloud mode against
Turso.
"""
import os
import sys
from pathlib import Path

# Make the repo root importable. On Vercel, the function runs from /var/task
# with the repo as the layout; ensure orchestrator/ is on sys.path.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Force read-only cloud mode for all Vercel invocations. Local dev runs
# the dashboard directly without this entry point.
os.environ.setdefault("KUBERA_READ_ONLY", "1")
os.environ.setdefault("KUBERA_NO_FLINT", "1")

from orchestrator.dashboard import create_app  # noqa: E402

app = create_app()
