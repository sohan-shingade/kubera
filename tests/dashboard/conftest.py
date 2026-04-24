import sqlite3
from pathlib import Path
import pytest
from orchestrator.dashboard import create_app

@pytest.fixture
def app():
    app = create_app(testing=True)
    return app

@pytest.fixture
def client(app):
    return app.test_client()

@pytest.fixture
def fixture_ledger(tmp_path, monkeypatch):
    """Point orchestrator.ledger at a throwaway SQLite DB with the full schema.

    NOTE: `from orchestrator import ledger` resolves to the ledger() context
    manager *function* (because orchestrator/__init__.py does
    `from .ledger import ledger`), not the module. We use sys.modules to get
    the actual module object reliably.
    """
    import sys
    import importlib
    # Ensure the module is loaded first
    importlib.import_module("orchestrator.ledger")
    L = sys.modules["orchestrator.ledger"]
    db = tmp_path / "ledger.db"
    monkeypatch.setattr(L, "LEDGER_PATH", str(db))
    conn = sqlite3.connect(str(db))
    conn.executescript(L.SCHEMA_SQL)
    conn.commit()
    conn.close()
    return str(db)
