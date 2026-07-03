"""P3-DAG-2 (E15) — deterministic ETL runner + Data QA gate. RED-first.

Covers the canonical #16 spec:
  - registered ETL scripts are executed by a DETERMINISTIC runner (never the
    LLM agent), inside the E12 sandbox (research/sandbox.py mode='data_agent',
    allowed_hosts whitelist), rows loaded into the time-series store
    (firm/market_data.db equivalent temp DB)
  - Data QA validates BEFORE the catalog entry flips to available: schema
    conformance vs declared required_columns, gap detection, outlier bounds
    with the venue-cap rule (HL ±4%/hr funding), staleness, PIT, monotonic
    timestamps, clock sanity — implemented as datax.qa.qa_dataset (extends
    qa.py, no duplicate module)
  - failure -> request 'failed' + reason + alert; pass -> catalog row +
    'available' + update-schedule registration
  - sandbox blocks raw sockets: scripts fetch via the in-runner fetch_url
    chokepoint; the runner rejects flint-provider imports with a clear error
  - runner refuses unregistered scripts
  - SCOPE ADDENDUM: after QA passes the generated inventory block is
    regenerated (same hook kub market add uses) so the researcher's NEXT
    assembled prompt sees the new dataset — asserted by dataset name.

All tests use temp DBs + temp prompt/script dirs. The sandbox subprocess runs
for real (no network — fixture scripts build rows locally). NO live network,
NO LLM calls. firm/ databases NEVER touched.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import sqlite3
from datetime import datetime, timezone

import pytest


_HOUR_MS = 3_600_000
_BASE_MS = 1_704_067_200_000  # 2024-01-01T00:00:00Z


def _now_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


REQUIRED_COLUMNS = [
    {"name": "timestamp", "type": "datetime", "description": "UTC hourly bucket"},
    {"name": "market", "type": "string", "description": "e.g. SOL-PERP"},
    {"name": "long_liquidation_usd", "type": "float", "description": "long liqs"},
]


def _rows(n=48, start=_BASE_MS, step=_HOUR_MS):
    return [
        {"timestamp": start + i * step, "market": "SOL-PERP",
         "long_liquidation_usd": 1000.0 + i}
        for i in range(n)
    ]


# ---------------------------------------------------------------------------
# qa_dataset — the deterministic Data QA gate (datax/qa.py extension)
# ---------------------------------------------------------------------------

class TestQaDataset:
    def _qa(self, rows, columns=None, frequency="1h", **kw):
        from datax.qa import qa_dataset
        return qa_dataset(rows, required_columns=columns or REQUIRED_COLUMNS,
                          frequency=frequency, **kw)

    def test_clean_dataset_passes(self):
        report = self._qa(_rows())
        assert report["passed"] is True
        assert report["failures"] == []
        assert report["row_count"] == 48
        assert report["start_date"].startswith("2024-01-01")

    def test_missing_column_fails_schema(self):
        rows = _rows()
        for r in rows:
            del r["long_liquidation_usd"]
        report = self._qa(rows)
        assert report["passed"] is False
        assert any("long_liquidation_usd" in f for f in report["failures"])

    def test_wrong_type_fails_schema(self):
        rows = _rows()
        rows[3]["long_liquidation_usd"] = "a lot"
        report = self._qa(rows)
        assert report["passed"] is False
        assert any("long_liquidation_usd" in f for f in report["failures"])

    def test_empty_rows_fail(self):
        report = self._qa([])
        assert report["passed"] is False

    def test_duplicate_timestamp_fails_integrity(self):
        rows = _rows()
        rows[5]["timestamp"] = rows[4]["timestamp"]
        report = self._qa(rows)
        assert report["passed"] is False
        assert any("duplicate" in f.lower() for f in report["failures"])

    def test_non_monotonic_timestamps_fail_integrity(self):
        rows = _rows()
        rows[10], rows[11] = rows[11], rows[10]
        report = self._qa(rows)
        assert report["passed"] is False
        assert any("monotonic" in f.lower() for f in report["failures"])

    def test_small_gap_flags_but_passes(self):
        rows = _rows(100)
        del rows[50:52]  # 2 missing hours << max(24, 5%)
        report = self._qa(rows)
        assert report["passed"] is True
        assert any("gap" in f.lower() for f in report["flags"])

    def test_large_gap_fails(self):
        # 30 missing hours in a 100-row span > the max(24, 5%) hard rule
        rows = _rows(40) + _rows(60, start=_BASE_MS + 70 * _HOUR_MS)
        report = self._qa(rows)
        assert report["passed"] is False
        assert any("gap" in f.lower() for f in report["failures"])

    def test_funding_outside_venue_cap_fails(self):
        cols = REQUIRED_COLUMNS + [
            {"name": "funding_rate", "type": "float", "description": "%/hr"}]
        rows = _rows()
        for r in rows:
            r["funding_rate"] = 0.01
        rows[7]["funding_rate"] = 5.5  # beyond HL's ±4%/hr cap = corrupt
        report = self._qa(rows, columns=cols)
        assert report["passed"] is False
        assert any("cap" in f.lower() or "funding" in f.lower()
                   for f in report["failures"])

    def test_funding_inside_cap_extreme_flags_not_fails(self):
        # inside-cap extremes are REAL data (squeezes) — z-flag, no rejection
        cols = REQUIRED_COLUMNS + [
            {"name": "funding_rate", "type": "float", "description": "%/hr"}]
        rows = _rows(200)
        for r in rows:
            r["funding_rate"] = 0.01
        rows[9]["funding_rate"] = 3.9  # extreme but < 4%/hr
        report = self._qa(rows, columns=cols)
        assert report["passed"] is True
        assert any("funding_rate" in f for f in report["flags"])

    def test_future_timestamp_fails_pit_clock(self):
        rows = _rows()
        rows[-1]["timestamp"] = _now_ms() + 60_000  # a minute in the future
        report = self._qa(rows)
        assert report["passed"] is False
        assert any("future" in f.lower() or "clock" in f.lower()
                   or "point-in-time" in f.lower() for f in report["failures"])

    def test_stale_dataset_flags_but_passes(self):
        report = self._qa(_rows())  # ends 2024-01-02, "now" is 2026 — stale
        assert report["passed"] is True
        assert any("stale" in f.lower() for f in report["flags"])

    def test_iso_datetime_strings_accepted(self):
        rows = [
            {"timestamp": datetime.fromtimestamp(
                (_BASE_MS + i * _HOUR_MS) / 1000, tz=timezone.utc).isoformat(),
             "market": "SOL-PERP", "long_liquidation_usd": 1.0}
            for i in range(30)
        ]
        report = self._qa(rows)
        assert report["passed"] is True


# ---------------------------------------------------------------------------
# sandbox mode="data_agent" executes the etl(params) contract
# ---------------------------------------------------------------------------

class TestSandboxEtlMode:
    def test_etl_script_returns_rows(self, tmp_path):
        from research.sandbox import run_in_sandbox
        script = (
            "def etl(params):\n"
            "    return [{'timestamp': 1, 'market': params['market']}]\n"
        )
        result = run_in_sandbox(
            script, {"market": "SOL-PERP"}, str(tmp_path / "scratch"),
            mode="data_agent", allowed_hosts=[], timeout=30.0)
        assert result == {"rows": [{"timestamp": 1, "market": "SOL-PERP"}]}

    def test_missing_etl_function_reports_error(self, tmp_path):
        from research.sandbox import run_in_sandbox
        result = run_in_sandbox(
            "x = 1\n", {}, str(tmp_path / "scratch"),
            mode="data_agent", allowed_hosts=[], timeout=30.0)
        assert "error" in result and "etl" in result["error"]

    def test_strategy_mode_contract_unchanged(self, tmp_path):
        from research.sandbox import run_in_sandbox
        script = (
            "def generate_signal(market_data):\n"
            "    return [1.0, -1.0]\n"
        )
        result = run_in_sandbox(
            script, {"BTC": [1.0, 2.0]}, str(tmp_path / "scratch"),
            timeout=30.0)
        assert result == {"signal": [1.0, -1.0]}


# ---------------------------------------------------------------------------
# The deterministic runner end-to-end
# ---------------------------------------------------------------------------

GOOD_SCRIPT = '''\
"""Test-fixture ETL: builds rows locally (no network)."""


def etl(params):
    base = 1704067200000
    rows = []
    for i in range(48):
        rows.append({
            "timestamp": base + i * 3600000,
            "market": params["market"],
            "long_liquidation_usd": 1000.0 + i,
        })
    return rows
'''

SCHEMA_VIOLATING_SCRIPT = '''\
"""Test-fixture ETL: rows are missing a declared required column."""


def etl(params):
    return [{"timestamp": 1704067200000 + i * 3600000, "market": "SOL-PERP"}
            for i in range(48)]
'''


def _call_tool(tool_obj, args: dict) -> dict:
    handler = getattr(tool_obj, "handler", None) or tool_obj
    return asyncio.run(handler(args))


@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def fresh_ledger(tmp_path, monkeypatch, ledger_mod):
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


@pytest.fixture
def md_db(tmp_path, monkeypatch):
    """Temp market_data.db; datax.store.MARKET_DATA_PATH monkeypatched (the
    runner must resolve it at CALL time, not def time)."""
    store = importlib.import_module("datax.store")
    db_path = tmp_path / "market_data.db"
    monkeypatch.setattr(store, "MARKET_DATA_PATH", db_path)
    return db_path


@pytest.fixture
def scripts_dir(tmp_path, monkeypatch):
    da = importlib.import_module("datax.data_agent")
    sdir = tmp_path / "scripts"
    sdir.mkdir()
    monkeypatch.setattr(da, "SCRIPTS_DIR", sdir)
    return sdir


@pytest.fixture
def prompt_file(tmp_path, monkeypatch):
    gdi = importlib.import_module("scripts.gen_data_inventory")
    p = tmp_path / "researcher_v2.md"
    p.write_text("# researcher prompt\n")
    monkeypatch.setattr(gdi, "PROMPT_PATH", p)
    return p


@pytest.fixture
def alert_log(monkeypatch):
    alerts = importlib.import_module("orchestrator.alerts")
    calls: list[tuple] = []
    monkeypatch.setattr(
        alerts, "alert",
        lambda severity, title, body: calls.append((severity, title, body)))
    return calls


def _file_request(fresh_ledger, script=GOOD_SCRIPT) -> str:
    """Submit a request and register `script` for it via the #15 tool,
    leaving the row in status='qa' — the runner's input state."""
    from datax.data_agent import register_etl_script_tool
    from datax.requests import submit_data_request

    con = sqlite3.connect(fresh_ledger)
    try:
        out = submit_data_request(
            con,
            dataset_name="hl_sol_liq_hourly",
            description="hourly liquidations",
            required_columns=REQUIRED_COLUMNS,
            frequency="1h",
            market="SOL-PERP",
            min_start_date="2024-01-01",
            requested_by="researcher_so",
            strategy_id="strat_001",
        )
        con.commit()
    finally:
        con.close()
    _call_tool(register_etl_script_tool, {
        "request_id": out["request_id"], "script_content": script})
    return out["request_id"]


class TestRunEtlRequest:
    def test_good_script_becomes_available(
            self, fresh_ledger, md_db, scripts_dir, prompt_file, alert_log):
        from datax.etl_runner import run_etl_request
        request_id = _file_request(fresh_ledger)

        out = run_etl_request(request_id)

        assert out["status"] == "available"
        con = sqlite3.connect(fresh_ledger)
        con.row_factory = sqlite3.Row
        try:
            req = con.execute(
                "SELECT * FROM data_requests WHERE request_id=?",
                (request_id,)).fetchone()
            assert req["status"] == "available"
            assert req["fulfilled_at"]
            cat = con.execute(
                "SELECT * FROM data_catalog WHERE duckdb_table='hl_sol_liq_hourly'"
            ).fetchone()
            assert cat is not None, "QA pass must create the catalog row"
            assert cat["status"] == "active"
            assert cat["update_schedule"]  # update-schedule registration
            assert cat["row_count"] == 48
        finally:
            con.close()
        # rows landed in the time-series store
        md = sqlite3.connect(md_db)
        try:
            n = md.execute("SELECT COUNT(*) FROM hl_sol_liq_hourly").fetchone()[0]
            assert n == 48
        finally:
            md.close()
        # no failure alert fired
        assert alert_log == []

    def test_inventory_updated_for_next_cycle(
            self, fresh_ledger, md_db, scripts_dir, prompt_file, alert_log):
        """SCOPE ADDENDUM: the researcher's NEXT assembled prompt must see
        the new dataset — the generated inventory block contains its name."""
        from datax.etl_runner import run_etl_request
        request_id = _file_request(fresh_ledger)
        run_etl_request(request_id)
        text = prompt_file.read_text()
        assert "hl_sol_liq_hourly" in text

    def test_schema_violation_fails_with_reason_and_alert(
            self, fresh_ledger, md_db, scripts_dir, prompt_file, alert_log):
        from datax.etl_runner import run_etl_request
        request_id = _file_request(fresh_ledger, script=SCHEMA_VIOLATING_SCRIPT)

        out = run_etl_request(request_id)

        assert out["status"] == "failed"
        con = sqlite3.connect(fresh_ledger)
        con.row_factory = sqlite3.Row
        try:
            req = con.execute(
                "SELECT * FROM data_requests WHERE request_id=?",
                (request_id,)).fetchone()
            assert req["status"] == "failed"
            assert "long_liquidation_usd" in (req["failure_reason"] or "")
            # failed QA must NOT create a catalog entry (the table itself is
            # only created on the pass path — absence proves the same thing)
            has_catalog = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='data_catalog'").fetchone()
            if has_catalog:
                cat = con.execute(
                    "SELECT COUNT(*) FROM data_catalog").fetchone()[0]
                assert cat == 0, "failed QA must NOT create a catalog entry"
        finally:
            con.close()
        assert len(alert_log) == 1
        # dataset never reaches the prompt inventory
        assert "hl_sol_liq_hourly" not in prompt_file.read_text()

    def test_script_error_fails_with_reason(
            self, fresh_ledger, md_db, scripts_dir, prompt_file, alert_log):
        from datax.etl_runner import run_etl_request
        script = "def etl(params):\n    raise RuntimeError('source is gone')\n"
        request_id = _file_request(fresh_ledger, script=script)
        out = run_etl_request(request_id)
        assert out["status"] == "failed"
        assert "source is gone" in out["failure_reason"]
        assert len(alert_log) == 1

    def test_refuses_unregistered_request(
            self, fresh_ledger, md_db, scripts_dir, prompt_file, alert_log):
        """A request without a registered script (still pending) is refused
        outright — the runner never invents a script to run."""
        from datax.etl_runner import run_etl_request
        from datax.requests import submit_data_request
        con = sqlite3.connect(fresh_ledger)
        try:
            out = submit_data_request(
                con, dataset_name="never_registered", description="d",
                required_columns=REQUIRED_COLUMNS, frequency="1h",
                market="SOL-PERP", min_start_date="2024-01-01")
            con.commit()
        finally:
            con.close()
        with pytest.raises(ValueError):
            run_etl_request(out["request_id"])

    def test_refuses_unknown_request(self, fresh_ledger, md_db, scripts_dir):
        from datax.etl_runner import run_etl_request
        with pytest.raises(ValueError):
            run_etl_request("req_never_existed")

    def test_refuses_missing_script_file(
            self, fresh_ledger, md_db, scripts_dir, prompt_file, alert_log):
        from datax.etl_runner import run_etl_request
        request_id = _file_request(fresh_ledger)
        for f in scripts_dir.iterdir():
            f.unlink()
        with pytest.raises(ValueError):
            run_etl_request(request_id)

    def test_rejects_flint_provider_import_with_clear_error(
            self, fresh_ledger, md_db, scripts_dir, prompt_file, alert_log):
        """Registered script edited on disk to use a flint provider — the
        runner re-checks statically and rejects with a clear error naming
        the fetch_url chokepoint."""
        from datax.etl_runner import run_etl_request
        request_id = _file_request(fresh_ledger)
        script_file = next(scripts_dir.iterdir())
        script_file.write_text(
            "from flint.providers import hyperliquid\n" + GOOD_SCRIPT)

        out = run_etl_request(request_id)

        assert out["status"] == "failed"
        assert "flint" in out["failure_reason"]
        assert "fetch_url" in out["failure_reason"]
        assert len(alert_log) == 1

    def test_sandbox_invoked_in_data_agent_mode_with_whitelist(
            self, fresh_ledger, md_db, scripts_dir, prompt_file, alert_log,
            monkeypatch):
        """The runner must execute through the E12 sandbox in data_agent mode
        with an explicit allowed_hosts whitelist — never in-process."""
        etl_runner = importlib.import_module("datax.etl_runner")
        cap: dict = {}

        def fake_sandbox(code, params, scratch, **kwargs):
            cap["kwargs"] = kwargs
            return {"rows": _rows()}

        monkeypatch.setattr(etl_runner, "run_in_sandbox", fake_sandbox)
        request_id = _file_request(fresh_ledger)
        run_etl_request = etl_runner.run_etl_request
        out = run_etl_request(request_id, allowed_hosts=["api.hyperliquid.xyz"])
        assert out["status"] == "available"
        assert cap["kwargs"]["mode"] == "data_agent"
        assert cap["kwargs"]["allowed_hosts"] == ["api.hyperliquid.xyz"]


# ---------------------------------------------------------------------------
# Update-schedule registration + due-for-refresh discovery
# ---------------------------------------------------------------------------

class TestUpdateSchedule:
    def test_available_dataset_due_after_schedule_lapses(
            self, fresh_ledger, md_db, scripts_dir, prompt_file, alert_log):
        from datax.etl_runner import due_for_refresh, run_etl_request
        request_id = _file_request(fresh_ledger)
        run_etl_request(request_id)

        con = sqlite3.connect(fresh_ledger)
        try:
            # freshly QA'd: not due
            assert due_for_refresh(con) == []
            # age last_qa_at beyond the schedule interval: due
            con.execute(
                "UPDATE data_catalog SET last_qa_at='2020-01-01T00:00:00+00:00'")
            con.commit()
            due = due_for_refresh(con)
        finally:
            con.close()
        assert request_id in due
