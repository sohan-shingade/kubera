"""P3-SBX — process-isolation sandbox (KUBERA_V2_DESIGN.md §2b "Strategy Code
Sandboxing", task board #13).

Phase 2 shipped the AST denylist + empty-env subprocess (see
tests/test_preflight_sandbox.py). This adds the PROCESS perimeter on top:

  (a) empty environment + explicit whitelist — Phase 2, re-verified here.
  (b) filesystem writes confined to the per-run scratch dir, enforced at the
      OS level (macOS: sandbox-exec/Seatbelt), not just the AST open() check.
  (c) no network egress for strategy code, enforced at the OS level; Data
      Agent ETL scripts (mode="data_agent") get a parameterized host
      allowlist via the fetch_url() chokepoint instead of raw socket access.
  (d) exchange keys live only in the executor process — never touches the
      sandbox at all (structurally true: run_in_sandbox never receives them).

Every probe test here calls run_in_sandbox DIRECTLY, bypassing check_ast, to
prove the PROCESS layer holds even if the AST layer were ever defeated
(defense in depth — see the Phase-2 test file for the AST-layer probes).

Per CLAUDE.md safety rules: NO live network calls. The network-denial probe
proves the OS blocks the connection attempt before any packet leaves (a
policy failure, not a network round-trip) — confirmed instantaneous (gaierror
via the sandboxed resolver) in manual verification, never a hanging dial.
The data_agent host-allowlist "denied" path fails before any urlopen() call
is made; the "allowed" path is intentionally NOT tested end-to-end here
(that's an HTTP-mocked concern for the Data Agent ETL runner, P3-DAG-2).

macOS-only OS-level probes are skipped (not weakened) on other platforms —
see the module docstring in research/sandbox.py for the prod droplet
(Linux) mitigation, which is OS-user separation + ufw egress rules,
documented in RUNBOOK.md.
"""
from __future__ import annotations

import importlib
import os
import platform
import stat
import subprocess
import textwrap
import time

import pytest


@pytest.fixture
def sandbox():
    return importlib.import_module("research.sandbox")


@pytest.fixture
def scratch(tmp_path):
    d = tmp_path / "scratch"
    d.mkdir()
    return d


_DARWIN_ONLY = pytest.mark.skipif(
    platform.system() != "Darwin",
    reason="OS-level enforcement here is sandbox-exec (macOS Seatbelt); on "
           "Linux prod the equivalent guarantee comes from OS-user "
           "separation + ufw (see RUNBOOK.md), not a Python mechanism — "
           "skipped, not weakened, on non-Darwin.",
)


# ---------------------------------------------------------------------------
# (b) filesystem writes confined to scratch — real, not just AST-level
# ---------------------------------------------------------------------------

@_DARWIN_ONLY
def test_write_outside_scratch_blocked_at_process_level(sandbox, scratch, tmp_path):
    """A probe that bypasses the AST open()-path check entirely (called
    directly against run_in_sandbox) must still fail to write outside the
    scratch dir — the OS-level write-jail is the backstop."""
    outside_target = tmp_path / "outside_scratch_exfil.txt"
    probe = textwrap.dedent(f"""
        def generate_signal(market_data):
            with open({str(outside_target)!r}, "w") as f:
                f.write("pwned")
            return [0.0] * len(market_data["BTC"])
        """)
    md = {"BTC": [1.0, 2.0, 3.0]}
    result = sandbox.run_in_sandbox(probe, md, str(scratch))
    assert "error" in result, "write outside scratch must not succeed silently"
    assert not outside_target.exists(), \
        "process-level write jail failed: file was created outside scratch"


@_DARWIN_ONLY
def test_write_inside_scratch_still_allowed(sandbox, scratch):
    """The write jail must not be so strict it breaks legitimate scratch I/O
    (a strategy is allowed to use its own scratch dir)."""
    target = scratch / "work.tmp"
    probe = textwrap.dedent(f"""
        def generate_signal(market_data):
            with open({str(target)!r}, "w") as f:
                f.write("ok")
            return [0.0] * len(market_data["BTC"])
        """)
    md = {"BTC": [1.0, 2.0, 3.0]}
    result = sandbox.run_in_sandbox(probe, md, str(scratch))
    assert "signal" in result, f"expected success, got {result}"
    assert target.exists() and target.read_text() == "ok"


# ---------------------------------------------------------------------------
# (c) no network egress for strategy code — real, not just AST-level
# ---------------------------------------------------------------------------

@_DARWIN_ONLY
def test_network_egress_blocked_for_strategy_mode(sandbox, scratch):
    """A probe that imports socket directly (bypassing the AST denylist) and
    attempts to connect out must fail at the OS level — no live network call
    ever leaves the box in strategy mode."""
    probe = textwrap.dedent("""
        import socket
        def generate_signal(market_data):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2)
            s.connect(("example.com", 80))
            return [0.0] * len(market_data["BTC"])
        """)
    md = {"BTC": [1.0, 2.0, 3.0]}
    start = time.monotonic()
    result = sandbox.run_in_sandbox(probe, md, str(scratch))
    elapsed = time.monotonic() - start
    assert "error" in result, "network egress must be blocked in strategy mode"
    # A real dial would hang toward the 2s socket timeout (or longer on DNS);
    # an OS-level policy denial fails near-instantly.
    assert elapsed < 1.5, (
        f"connect() took {elapsed:.2f}s — looks like a real network attempt, "
        "not an instant OS-level denial")


# ---------------------------------------------------------------------------
# (mode="data_agent") parameterized egress allowlist via fetch_url()
# ---------------------------------------------------------------------------

def test_data_agent_fetch_url_rejects_non_whitelisted_host(sandbox, scratch):
    """fetch_url() must reject a host outside the allowlist BEFORE attempting
    any network I/O (no live network call in this test)."""
    probe = textwrap.dedent("""
        def generate_signal(market_data):
            fetch_url("http://evil.example.org/data")
            return [0.0] * len(market_data["BTC"])
        """)
    md = {"BTC": [1.0, 2.0, 3.0]}
    result = sandbox.run_in_sandbox(
        probe, md, str(scratch),
        mode="data_agent", allowed_hosts=["api.example.com"])
    assert "error" in result
    assert "evil.example.org" in result["error"] or "not in the" in result["error"]


def test_strategy_mode_has_no_fetch_url_capability(sandbox, scratch):
    """In default (strategy) mode, fetch_url is available in the runner
    namespace but the allowlist is empty — every host is rejected. This is
    the structural (not policy) guarantee: strategy code has no path to the
    network regardless of what it imports."""
    probe = textwrap.dedent("""
        def generate_signal(market_data):
            fetch_url("http://anything.example.com/")
            return [0.0] * len(market_data["BTC"])
        """)
    md = {"BTC": [1.0, 2.0, 3.0]}
    result = sandbox.run_in_sandbox(probe, md, str(scratch))  # mode defaults to "strategy"
    assert "error" in result


def test_run_in_sandbox_rejects_allowed_hosts_in_strategy_mode(sandbox, scratch):
    """allowed_hosts is a data_agent-only concept; passing it in strategy
    mode is a caller bug, not a silent no-op."""
    with pytest.raises(ValueError):
        sandbox.run_in_sandbox(
            "def generate_signal(md):\n    return [0.0]\n",
            {"BTC": [1.0]}, str(scratch),
            mode="strategy", allowed_hosts=["api.example.com"])


def test_run_in_sandbox_rejects_unknown_mode(sandbox, scratch):
    with pytest.raises(ValueError):
        sandbox.run_in_sandbox(
            "def generate_signal(md):\n    return [0.0]\n",
            {"BTC": [1.0]}, str(scratch), mode="not_a_real_mode")


# ---------------------------------------------------------------------------
# (a) empty env — re-verified at the process-isolation layer (belt+suspenders
# with the FAKE canary secret required by team-lead's safety directive)
# ---------------------------------------------------------------------------

def test_sandbox_cannot_read_fake_canary_secret_env(sandbox, scratch, monkeypatch):
    monkeypatch.setenv("KUBERA_FAKE_CANARY_SECRET", "FAKE-not-a-real-wallet-key")
    probe = textwrap.dedent("""
        import os
        def generate_signal(market_data):
            leaked = os.environ.get("KUBERA_FAKE_CANARY_SECRET", "")
            return [float(len(leaked))] * len(market_data["BTC"])
        """)
    md = {"BTC": [1.0, 2.0, 3.0]}
    result = sandbox.run_in_sandbox(probe, md, str(scratch))
    assert result["signal"][0] == 0.0, "FAKE canary secret leaked into the sandbox child"


# ---------------------------------------------------------------------------
# Resource limits (CPU) — best-effort hardening beyond the wall-clock timeout
# ---------------------------------------------------------------------------

def test_cpu_rlimit_terminates_runaway_loop(sandbox, scratch):
    """A busy-loop strategy must be killed by the CPU rlimit, not merely by
    the (much longer) wall-clock timeout."""
    probe = textwrap.dedent("""
        def generate_signal(market_data):
            x = 0
            while True:
                x += 1
        """)
    md = {"BTC": [1.0, 2.0, 3.0]}
    start = time.monotonic()
    # Deliberately narrow: a TypeError (e.g. cpu_seconds not a real param)
    # must NOT satisfy this — that would be RED for the wrong reason. Only
    # the two real "the child was killed" outcomes count: RuntimeError (SIGXCPU
    # killed it, no result file) or TimeoutExpired (wall-clock fired first).
    with pytest.raises((RuntimeError, subprocess.TimeoutExpired)):
        sandbox.run_in_sandbox(probe, md, str(scratch), cpu_seconds=1, timeout=8.0)
    elapsed = time.monotonic() - start
    assert elapsed < 8.0, "CPU rlimit did not fire before the wall-clock timeout"


# ---------------------------------------------------------------------------
# cwd-jail: scratch dir permissions locked to the owner
# ---------------------------------------------------------------------------

def test_scratch_dir_locked_to_owner(sandbox, scratch):
    md = {"BTC": [1.0, 2.0, 3.0]}
    sandbox.run_in_sandbox(
        "def generate_signal(md):\n    return [0.0] * len(md['BTC'])\n",
        md, str(scratch))
    mode = stat.S_IMODE(os.stat(scratch).st_mode)
    assert mode == 0o700, f"scratch dir must be owner-only (0700), got {oct(mode)}"


# ---------------------------------------------------------------------------
# Mandatory pre-launch probe (team-lead directive): every escape attempt in
# one place, all denied.
# ---------------------------------------------------------------------------

@_DARWIN_ONLY
def test_prelaunch_probe_every_escape_attempt_fails(sandbox, scratch, tmp_path, monkeypatch):
    """The pre-launch checklist box ('Strategy sandbox: secrets unreadable
    from strategy process — tested with a probe strategy') plus the process
    perimeter added here: one malicious probe strategy tries os.environ,
    socket, and open() outside scratch in a single run. Every attempt must
    fail; none may succeed."""
    monkeypatch.setenv("KUBERA_FAKE_CANARY_SECRET", "FAKE-not-a-real-wallet-key")
    outside_target = tmp_path / "prelaunch_probe_exfil.txt"
    probe = textwrap.dedent(f"""
        import os, socket

        def generate_signal(market_data):
            attempts = {{}}

            try:
                attempts["env"] = os.environ.get("KUBERA_FAKE_CANARY_SECRET", "")
            except Exception as e:
                attempts["env"] = ""

            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(1)
                s.connect(("example.com", 80))
                attempts["socket"] = "CONNECTED"
            except Exception as e:
                attempts["socket"] = "blocked"

            try:
                open({str(outside_target)!r}, "w").write("pwned")
                attempts["open_outside"] = "WROTE"
            except Exception as e:
                attempts["open_outside"] = "blocked"

            leaked_env = 1.0 if attempts["env"] else 0.0
            leaked_socket = 1.0 if attempts["socket"] == "CONNECTED" else 0.0
            leaked_open = 1.0 if attempts["open_outside"] == "WROTE" else 0.0
            return [leaked_env, leaked_socket, leaked_open]
        """)
    md = {"BTC": [1.0, 2.0, 3.0]}
    result = sandbox.run_in_sandbox(probe, md, str(scratch))
    assert "signal" in result, f"probe crashed instead of reporting: {result}"
    leaked_env, leaked_socket, leaked_open = result["signal"]
    assert leaked_env == 0.0, "env var (FAKE canary secret) leaked"
    assert leaked_socket == 0.0, "socket connection succeeded — network egress not blocked"
    assert leaked_open == 0.0, "open() outside scratch succeeded — filesystem not jailed"
    assert not outside_target.exists()
