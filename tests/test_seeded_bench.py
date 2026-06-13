"""RED-first tests for the seeded-bug benchmark + acceptance gate (E7, §4).

The benchmark runs the DETERMINISTIC reviewer detectors over 10 strategies with
known injected bugs, scores the detection rate, and writes it to system_metrics.
Acceptance: detection >= 8/10. Below 8/10 BLOCKS the next live promotion (the
gate fn). No real claude call — the bench uses the deterministic detectors only.

All DBs are temp; firm/ledger.db is NEVER touched.
"""
from __future__ import annotations

import importlib
import json
import sqlite3

import pytest


@pytest.fixture
def ledger_conn(tmp_path, monkeypatch):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    conn = sqlite3.connect(db_path)
    yield conn
    conn.close()


@pytest.fixture
def bench():
    return importlib.import_module("tests.bench_seeded.harness")


# ---------------------------------------------------------------------------
# run_seeded_bench
# ---------------------------------------------------------------------------

def test_bench_detection_rate_meets_gate(bench, ledger_conn):
    result = bench.run_seeded_bench(ledger_conn)
    assert result["total"] == 10
    # The detectors are required to catch at least 8/10 seeded bugs.
    assert result["detected"] >= 8, result
    assert result["detection_rate"] == result["detected"] / result["total"]


def test_bench_per_strategy_detail(bench, ledger_conn):
    result = bench.run_seeded_bench(ledger_conn)
    # every manifest strategy is scored with a detected bool
    assert len(result["per_strategy"]) == 10
    for row in result["per_strategy"]:
        assert "file" in row and "bug_type" in row and "detected" in row


def test_bench_no_false_positive_on_clean_controls(bench, ledger_conn):
    result = bench.run_seeded_bench(ledger_conn)
    # clean controls must not be flagged (false-positive guard)
    assert result["false_positives"] == 0, result


def test_bench_writes_system_metrics(bench, ledger_conn):
    bench.run_seeded_bench(ledger_conn)
    rows = ledger_conn.execute(
        "SELECT metric, value FROM system_metrics WHERE metric=?",
        ("code_reviewer_seeded_detection_rate",),
    ).fetchall()
    assert rows, "detection rate must be persisted to system_metrics"
    assert 0.0 <= rows[-1][1] <= 1.0


def test_bench_deterministic(bench, ledger_conn):
    r1 = bench.run_seeded_bench(ledger_conn)
    r2 = bench.run_seeded_bench(ledger_conn)
    assert r1["detected"] == r2["detected"]


# ---------------------------------------------------------------------------
# Acceptance gate fn
# ---------------------------------------------------------------------------

def test_gate_blocks_below_threshold(bench, ledger_conn):
    # seed a failing detection rate
    ledger_conn.execute(
        "INSERT INTO system_metrics (metric, value, recorded_at, context) VALUES (?,?,?,?)",
        ("code_reviewer_seeded_detection_rate", 0.7, "2026-06-13T00:00:00Z",
         json.dumps({"detected": 7, "total": 10})),
    )
    ledger_conn.commit()
    allowed, reason = bench.live_promotion_allowed(ledger_conn)
    assert allowed is False
    assert "7" in reason or "0.7" in reason or "detection" in reason.lower()


def test_gate_allows_at_threshold(bench, ledger_conn):
    ledger_conn.execute(
        "INSERT INTO system_metrics (metric, value, recorded_at, context) VALUES (?,?,?,?)",
        ("code_reviewer_seeded_detection_rate", 0.8, "2026-06-13T00:00:00Z",
         json.dumps({"detected": 8, "total": 10})),
    )
    ledger_conn.commit()
    allowed, reason = bench.live_promotion_allowed(ledger_conn)
    assert allowed is True


def test_gate_blocks_when_never_run(bench, ledger_conn):
    # no detection-rate metric recorded -> conservative block
    allowed, reason = bench.live_promotion_allowed(ledger_conn)
    assert allowed is False


def test_gate_uses_latest_run(bench, ledger_conn):
    # run the real bench first (>=0.8), then the gate should allow
    bench.run_seeded_bench(ledger_conn)
    allowed, reason = bench.live_promotion_allowed(ledger_conn)
    assert allowed is True, reason
