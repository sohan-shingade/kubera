"""P3-DAG-1 (E14) — Data Agent role + request pipeline. RED-first per CLAUDE.md.

Covers PHASE3_EXIT.md exit box E14:
  - submit_data_request pipeline: insert, dedup vs in-flight requests
    (priority bump + blocked_strategies append, NO re-enqueue — design
    lines 818-846), dedup vs data_catalog cache key (design line 640),
    failed requests do not block resubmission
  - researcher-facing request_data MCP tool (design lines 745-765)
  - Data Agent role: Sonnet model registration, structured task prompt
    (design lines 767-804), fetch_url-not-flint-providers constraint
    (board ruling on #15/#16)
  - register_etl_script tool: commits the script to scripts/ WITHOUT
    executing it (design line 806 — closes the fabricated-data gap),
    rejects syntactically invalid or raw-network scripts
  - mark_request_unfulfillable: honest-failure path (never fabricate)
  - fulfill_data_request: hermetic session via run_agent_session with the
    deny-by-default tool firewall (only the two kubera_data MCP tools);
    a session that registers nothing marks the request failed

All tests use temp DBs (monkeypatched LEDGER_PATH) and a fake
run_agent_session — NO live LLM calls, NO network. firm/ledger.db NEVER
touched.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import sqlite3
from types import SimpleNamespace

import pytest


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def fresh_ledger(tmp_path, monkeypatch, ledger_mod):
    """Temp ledger with full schema (incl. migration 13), LEDGER_PATH
    monkeypatched so `with ledger()` in production code hits the temp DB."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


def _connect(db_path) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    return con


def _base_request(**overrides) -> dict:
    req = dict(
        dataset_name="hyperliquid_sol_liquidations_hourly",
        description="hourly liquidation volumes for cascade momentum",
        required_columns=[
            {"name": "timestamp", "type": "datetime",
             "description": "UTC hourly bucket"},
            {"name": "long_liquidation_usd", "type": "float",
             "description": "total long liqs in USD"},
        ],
        frequency="1h",
        market="SOL-PERP",
        min_start_date="2024-01-01",
        requested_by="researcher_so",
        strategy_id="strat_001",
        source_hint="try Hyperliquid API /info endpoint",
        priority=2,
    )
    req.update(overrides)
    return req


def _call_tool(tool_obj, args: dict) -> dict:
    """Invoke an @tool-decorated SDK tool's handler and return its result dict."""
    handler = getattr(tool_obj, "handler", None) or tool_obj
    return asyncio.run(handler(args))


VALID_SCRIPT = '''\
"""Download hourly SOL liquidations into data/flint.duckdb."""
from __future__ import annotations


def main():
    rows = fetch_url("https://api.hyperliquid.xyz/info")  # noqa: F821
    return rows


if __name__ == "__main__":
    main()
'''


# ---------------------------------------------------------------------------
# submit_data_request pipeline (datax.requests)
# ---------------------------------------------------------------------------

class TestSubmitDataRequest:
    def test_new_request_inserted_pending(self, fresh_ledger):
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            out = submit_data_request(con, **_base_request())
            con.commit()
            assert out["status"] == "pending"
            assert out["request_id"].startswith("req_")
            assert out["queue_position"] == 1
            row = con.execute("SELECT * FROM data_requests").fetchone()
            assert row["status"] == "pending"
            assert row["dataset_name"] == "hyperliquid_sol_liquidations_hourly"
            assert json.loads(row["required_columns"])[0]["name"] == "timestamp"
            assert json.loads(row["blocked_strategies"]) == ["strat_001"]
        finally:
            con.close()

    def test_duplicate_bumps_priority_and_appends_blocked(self, fresh_ledger):
        """Design lines 818-846: same (dataset_name, market, frequency) while
        in flight -> NO new row; priority = MAX(old, new); requesting strategy
        appended to blocked_strategies."""
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            first = submit_data_request(con, **_base_request(priority=2))
            out = submit_data_request(
                con, **_base_request(priority=4, strategy_id="strat_002",
                                     requested_by="researcher_bob"))
            con.commit()
            assert out["status"] == "already_in_progress"
            assert out["request_id"] == first["request_id"]
            rows = con.execute("SELECT * FROM data_requests").fetchall()
            assert len(rows) == 1
            assert rows[0]["priority"] == 4
            assert set(json.loads(rows[0]["blocked_strategies"])) == {
                "strat_001", "strat_002"}
        finally:
            con.close()

    def test_duplicate_lower_priority_keeps_existing(self, fresh_ledger):
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            submit_data_request(con, **_base_request(priority=4))
            submit_data_request(
                con, **_base_request(priority=1, strategy_id="strat_002"))
            con.commit()
            row = con.execute("SELECT priority FROM data_requests").fetchone()
            assert row["priority"] == 4
        finally:
            con.close()

    def test_catalog_hit_returns_already_available(self, fresh_ledger):
        """Design line 640 cache key: dataset already in the catalog covering
        the requested range -> already_available, nothing enqueued."""
        from datax.catalog import ensure_schema, register_dataset
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            ensure_schema(con)
            register_dataset(
                con,
                dataset_id="ds_liq",
                name="hyperliquid_sol_liquidations_hourly",
                description="existing",
                source="hyperliquid_ws",
                asset_class="crypto_perp",
                frequency="1h",
                start_date="2023-06-01",
                end_date="2026-06-30",
                update_schedule="daily_0200_utc",
                duckdb_table="hyperliquid_sol_liquidations_hourly",
                schema="[]",
                row_count=1000,
            )
            out = submit_data_request(con, **_base_request())
            con.commit()
            assert out["status"] == "already_available"
            assert out["dataset_id"] == "ds_liq"
            n = con.execute("SELECT COUNT(*) FROM data_requests").fetchone()[0]
            assert n == 0
        finally:
            con.close()

    def test_failed_request_does_not_block_resubmission(self, fresh_ledger):
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            first = submit_data_request(con, **_base_request())
            con.execute(
                "UPDATE data_requests SET status='failed', "
                "failure_reason='source gone' WHERE request_id=?",
                (first["request_id"],))
            out = submit_data_request(con, **_base_request())
            con.commit()
            assert out["status"] == "pending"
            assert out["request_id"] != first["request_id"]
        finally:
            con.close()

    def test_invalid_frequency_rejected(self, fresh_ledger):
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            with pytest.raises(ValueError):
                submit_data_request(con, **_base_request(frequency="5m"))
        finally:
            con.close()

    def test_invalid_dataset_name_rejected(self, fresh_ledger):
        """dataset_name becomes a DuckDB table + script filename — must be
        identifier-safe."""
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            with pytest.raises(ValueError):
                submit_data_request(
                    con, **_base_request(dataset_name="rm -rf /; drop"))
        finally:
            con.close()

    def test_empty_required_columns_rejected(self, fresh_ledger):
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            with pytest.raises(ValueError):
                submit_data_request(con, **_base_request(required_columns=[]))
        finally:
            con.close()

    def test_next_pending_request_orders_by_priority(self, fresh_ledger):
        from datax.requests import next_pending_request, submit_data_request
        con = _connect(fresh_ledger)
        try:
            submit_data_request(con, **_base_request(
                dataset_name="low_prio_ds", priority=1))
            submit_data_request(con, **_base_request(
                dataset_name="high_prio_ds", priority=5))
            con.commit()
            nxt = next_pending_request(con)
            assert nxt["dataset_name"] == "high_prio_ds"
        finally:
            con.close()


# ---------------------------------------------------------------------------
# Researcher-facing request_data MCP tool
# ---------------------------------------------------------------------------

class TestRequestDataTool:
    def test_request_data_tool_files_request(self, fresh_ledger):
        agent_tools = importlib.import_module("orchestrator.agent_tools")
        out = _call_tool(agent_tools.request_data_tool, _base_request())
        text = out["content"][0]["text"]
        assert "req_" in text
        con = _connect(fresh_ledger)
        try:
            n = con.execute("SELECT COUNT(*) FROM data_requests").fetchone()[0]
            assert n == 1
        finally:
            con.close()

    def test_request_data_tool_reports_validation_error(self, fresh_ledger):
        agent_tools = importlib.import_module("orchestrator.agent_tools")
        out = _call_tool(agent_tools.request_data_tool,
                         _base_request(frequency="5m"))
        text = out["content"][0]["text"].upper()
        assert "REJECT" in text

    def test_tool_exposed_on_researcher_server(self):
        agent_tools = importlib.import_module("orchestrator.agent_tools")
        import inspect
        src = inspect.getsource(agent_tools.build_researcher_mcp_server)
        assert "request_data_tool" in src


# ---------------------------------------------------------------------------
# Data Agent role
# ---------------------------------------------------------------------------

class TestDataAgentRole:
    def test_model_is_sonnet(self):
        runtime = importlib.import_module("orchestrator.agent_runtime")
        assert runtime.MODELS["data_agent"] == "sonnet"

    def test_prompt_contains_structured_request(self, fresh_ledger):
        from datax.data_agent import build_data_agent_prompt
        from datax.requests import get_request, submit_data_request
        con = _connect(fresh_ledger)
        try:
            out = submit_data_request(con, **_base_request())
            con.commit()
            row = get_request(con, out["request_id"])
        finally:
            con.close()
        prompt = build_data_agent_prompt(row)
        # exact required-column schema surfaced (design lines 777-782)
        assert "timestamp" in prompt and "datetime" in prompt
        assert "long_liquidation_usd" in prompt
        assert "1h" in prompt
        assert "SOL-PERP" in prompt
        assert "2024-01-01" in prompt
        assert "Hyperliquid API /info endpoint" in prompt
        assert "register_etl_script" in prompt
        # never-execute + never-fabricate contract
        low = prompt.lower()
        assert "never" in low and "fabricate" in low
        # board ruling: egress only via the sandbox fetch_url chokepoint
        assert "fetch_url" in prompt

    def test_system_prompt_file_exists_with_contract(self):
        from datax.data_agent import PROMPT_PATH
        text = PROMPT_PATH.read_text()
        low = text.lower()
        assert "fetch_url" in text
        assert "fabricate" in low
        assert "never execute" in low or "never run" in low


# ---------------------------------------------------------------------------
# register_etl_script tool — commits, never executes
# ---------------------------------------------------------------------------

class TestRegisterEtlScript:
    @pytest.fixture
    def pending_request(self, fresh_ledger):
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            out = submit_data_request(con, **_base_request())
            con.commit()
        finally:
            con.close()
        return out["request_id"]

    @pytest.fixture
    def scripts_dir(self, tmp_path, monkeypatch):
        da = importlib.import_module("datax.data_agent")
        sdir = tmp_path / "scripts"
        sdir.mkdir()
        monkeypatch.setattr(da, "SCRIPTS_DIR", sdir)
        return sdir

    def test_valid_script_committed_and_status_qa(
            self, fresh_ledger, pending_request, scripts_dir):
        da = importlib.import_module("datax.data_agent")
        out = _call_tool(da.register_etl_script_tool, {
            "request_id": pending_request,
            "script_content": VALID_SCRIPT,
        })
        text = out["content"][0]["text"].upper()
        assert "ACCEPT" in text or "REGISTERED" in text
        script = scripts_dir / "download_hyperliquid_sol_liquidations_hourly.py"
        assert script.exists()
        assert script.read_text() == VALID_SCRIPT
        con = _connect(fresh_ledger)
        try:
            row = con.execute("SELECT * FROM data_requests").fetchone()
            assert row["status"] == "qa"
            assert row["script_path"].endswith(
                "download_hyperliquid_sol_liquidations_hourly.py")
            assert row["duckdb_table"] == "hyperliquid_sol_liquidations_hourly"
        finally:
            con.close()

    def test_script_is_never_executed(
            self, tmp_path, fresh_ledger, pending_request, scripts_dir):
        """Design line 806: the Data Agent output path must NOT run the
        script. A script with an import-time side effect is committed
        verbatim, and the side effect never happens."""
        da = importlib.import_module("datax.data_agent")
        sentinel = tmp_path / "EXECUTED_sentinel"
        bomb = (
            "from pathlib import Path\n"
            f"Path({str(sentinel)!r}).write_text('boom')\n"
        )
        _call_tool(da.register_etl_script_tool, {
            "request_id": pending_request,
            "script_content": bomb,
        })
        assert not sentinel.exists(), (
            "register_etl_script EXECUTED the submitted script — the "
            "fabricated-data/no-execution boundary is broken")

    def test_syntax_error_rejected_no_file(
            self, fresh_ledger, pending_request, scripts_dir):
        da = importlib.import_module("datax.data_agent")
        out = _call_tool(da.register_etl_script_tool, {
            "request_id": pending_request,
            "script_content": "def broken(:\n    pass\n",
        })
        text = out["content"][0]["text"].upper()
        assert "REJECT" in text
        assert list(scripts_dir.iterdir()) == []
        con = _connect(fresh_ledger)
        try:
            row = con.execute("SELECT status FROM data_requests").fetchone()
            assert row["status"] == "pending"  # unchanged
        finally:
            con.close()

    def test_raw_network_import_rejected(
            self, fresh_ledger, pending_request, scripts_dir):
        """Board ruling: scripts run in the E12 sandbox where only the
        fetch_url chokepoint reaches the network — raw requests/urllib/flint
        providers are rejected at registration."""
        da = importlib.import_module("datax.data_agent")
        for bad in ("import requests\n", "import urllib.request\n",
                    "from flint.providers import hyperliquid\n"):
            out = _call_tool(da.register_etl_script_tool, {
                "request_id": pending_request,
                "script_content": bad + VALID_SCRIPT,
            })
            text = out["content"][0]["text"].upper()
            assert "REJECT" in text, bad
        assert list(scripts_dir.iterdir()) == []

    def test_unknown_request_rejected(self, fresh_ledger, scripts_dir):
        da = importlib.import_module("datax.data_agent")
        out = _call_tool(da.register_etl_script_tool, {
            "request_id": "req_nonexistent",
            "script_content": VALID_SCRIPT,
        })
        text = out["content"][0]["text"].upper()
        assert "REJECT" in text or "NOT FOUND" in text or "UNKNOWN" in text


# ---------------------------------------------------------------------------
# mark_request_unfulfillable — honest failure, never fabricate
# ---------------------------------------------------------------------------

class TestMarkUnfulfillable:
    def test_marks_failed_with_reason(self, fresh_ledger):
        from datax.requests import submit_data_request
        da = importlib.import_module("datax.data_agent")
        con = _connect(fresh_ledger)
        try:
            out = submit_data_request(con, **_base_request())
            con.commit()
        finally:
            con.close()
        _call_tool(da.mark_request_unfulfillable_tool, {
            "request_id": out["request_id"],
            "reason": "HL /info has no historical liquidations; "
                      "forward-collection only",
        })
        con = _connect(fresh_ledger)
        try:
            row = con.execute("SELECT * FROM data_requests").fetchone()
            assert row["status"] == "failed"
            assert "forward-collection" in row["failure_reason"]
        finally:
            con.close()


# ---------------------------------------------------------------------------
# fulfill_data_request — the per-request session pipeline
# ---------------------------------------------------------------------------

class TestFulfillDataRequest:
    @pytest.fixture
    def pending_request(self, fresh_ledger):
        from datax.requests import submit_data_request
        con = _connect(fresh_ledger)
        try:
            out = submit_data_request(con, **_base_request())
            con.commit()
        finally:
            con.close()
        return out["request_id"]

    def _fake_session_result(self):
        return SimpleNamespace(
            session_sdk_id="sess_fake", cost_usd=0.01, is_error=False,
            num_turns=2, result_text="done", structured_output=None,
            model="sonnet", stop_reason="end_turn", errors=None)

    def test_session_wiring_is_restricted_and_sonnet(
            self, fresh_ledger, pending_request, monkeypatch):
        da = importlib.import_module("datax.data_agent")
        runtime = importlib.import_module("orchestrator.agent_runtime")
        cap: dict = {}

        def fake_run(role, prompt, **kwargs):
            cap["role"] = role
            cap["prompt"] = prompt
            cap.update(kwargs)
            return self._fake_session_result()

        monkeypatch.setattr(runtime, "run_agent_session", fake_run)
        da.fulfill_data_request(pending_request)

        assert cap["role"] == "data_agent"
        assert cap["model"] == "sonnet"
        # deny-by-default firewall: ONLY the two kubera_data MCP tools —
        # no Bash, no Write, no execution surface.
        assert set(cap["allowed_tools"]) == {
            "mcp__kubera_data__register_etl_script",
            "mcp__kubera_data__mark_request_unfulfillable",
        }
        assert "kubera_data" in cap["mcp_servers"]
        # structured request reaches the model
        assert "hyperliquid_sol_liquidations_hourly" in cap["prompt"]
        assert cap["system_prompt"]  # data_agent_v1.md loaded

    def test_no_registration_marks_request_failed(
            self, fresh_ledger, pending_request, monkeypatch):
        """A session that ends without calling either tool must not leave the
        request stuck in 'building' — it is marked failed with a reason."""
        da = importlib.import_module("datax.data_agent")
        runtime = importlib.import_module("orchestrator.agent_runtime")
        monkeypatch.setattr(
            runtime, "run_agent_session",
            lambda role, prompt, **kw: self._fake_session_result())

        out = da.fulfill_data_request(pending_request)

        assert out["status"] == "failed"
        con = _connect(fresh_ledger)
        try:
            row = con.execute("SELECT * FROM data_requests").fetchone()
            assert row["status"] == "failed"
            assert row["failure_reason"]
        finally:
            con.close()

    def test_registered_script_leaves_status_qa(
            self, fresh_ledger, pending_request, monkeypatch, tmp_path):
        da = importlib.import_module("datax.data_agent")
        runtime = importlib.import_module("orchestrator.agent_runtime")
        sdir = tmp_path / "scripts"
        sdir.mkdir()
        monkeypatch.setattr(da, "SCRIPTS_DIR", sdir)

        def fake_run(role, prompt, **kwargs):
            # simulate the agent calling the register tool mid-session
            _call_tool(da.register_etl_script_tool, {
                "request_id": pending_request,
                "script_content": VALID_SCRIPT,
            })
            return self._fake_session_result()

        monkeypatch.setattr(runtime, "run_agent_session", fake_run)
        out = da.fulfill_data_request(pending_request)

        assert out["status"] == "qa"
        assert out["script_path"].endswith(
            "download_hyperliquid_sol_liquidations_hourly.py")

    def test_fulfill_requires_pending_status(self, fresh_ledger, monkeypatch):
        da = importlib.import_module("datax.data_agent")
        with pytest.raises(ValueError):
            da.fulfill_data_request("req_missing")
