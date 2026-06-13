"""E4 + E5 — pre-flight + AST sandbox + submit_strategy tool.

RED-first property tests (CLAUDE.md bug loop). Covers:

  AST denylist (§2b Strategy Code Sandboxing):
    - each denylisted construct (import OR attribute/call of os, sys, socket,
      subprocess, ctypes, importlib, eval, exec) is rejected
    - open() outside the per-run scratch dir is rejected; open() inside it is OK

  Empty-env subprocess (§2b "Secrets" — strategy structurally cannot reach a
  secret env var):
    - a probe strategy that reads os.environ['KUBERA_SECRET_PROBE'] sees nothing
      (the var is set in the parent but the child runs with an empty env)

  Pre-flight (§3b Fix 1) six checks:
    - constant-signal strategy fails with check 'signal_non_constant'
    - NaN/inf-signal strategy fails with check 'signal_range'
    - unknown-data-table declaration fails with check 'data_tables'
    - low-Sharpe strategy fails with check 'prelim_sharpe'
    - forbidden-direction match (exact theme/market + keyword overlap) fails
    - a clean strategy passes

  submit_strategy contract (§3b Fix 1, M13):
    - a failing pre-flight returns the structured failure dict
    - the 3rd resubmit ends the session (max 2 resubmits) and logs failure
    - preflight_failures counted per session

All tests use temp DBs / temp scratch dirs. firm/ledger.db is NEVER touched;
no real claude call is made (submit_strategy runs pre-flight synchronously, no
LLM in the path).
"""
from __future__ import annotations

import importlib
import sqlite3
import textwrap
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sandbox():
    return importlib.import_module("research.sandbox")


@pytest.fixture
def preflight():
    return importlib.import_module("research.preflight")


@pytest.fixture
def submit_mod():
    return importlib.import_module("research.submit")


@pytest.fixture
def scratch(tmp_path):
    d = tmp_path / "scratch"
    d.mkdir()
    return d


@pytest.fixture
def ledger_conn(tmp_path):
    """Temp ledger with seeds (fee_schedule, research_allocation, etc.)."""
    ledger = importlib.import_module("orchestrator.ledger")
    db = tmp_path / "ledger.db"
    ledger.init_ledger(path=db, seed_rules=True)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    yield con
    con.close()


# Strategy that produces a profitable, non-constant, finite signal on the
# trending fixture market data injected by run_preflight's quick backtest.
# Contract: define generate_signal(market_data) -> list/array of weights,
# one per bar, where market_data is {coin: list_of_closes}.
TREND_STRATEGY = textwrap.dedent(
    """
    def generate_signal(market_data):
        closes = market_data["BTC"]
        out = []
        for i in range(len(closes)):
            if i == 0:
                out.append(0.0)
            else:
                out.append(1.0 if closes[i] > closes[i - 1] else -1.0)
        return out
    """
)

CONSTANT_STRATEGY = textwrap.dedent(
    """
    def generate_signal(market_data):
        return [0.5 for _ in market_data["BTC"]]
    """
)

NAN_STRATEGY = textwrap.dedent(
    """
    def generate_signal(market_data):
        out = [0.1 for _ in market_data["BTC"]]
        out[1] = float("nan")
        return out
    """
)


def _clean_meta(**over):
    meta = {
        "theme": "btc_momentum",
        "market": "BTC",
        "coins": ["BTC"],
        "execution_style": "taker",
        "data_tables": ["candles"],
    }
    meta.update(over)
    return meta


# ---------------------------------------------------------------------------
# AST denylist
# ---------------------------------------------------------------------------

DENYLISTED_SNIPPETS = {
    "import_os": "import os\n",
    "import_sys": "import sys\n",
    "import_socket": "import socket\n",
    "import_subprocess": "import subprocess\n",
    "import_ctypes": "import ctypes\n",
    "import_importlib": "import importlib\n",
    "from_os_import": "from os import environ\n",
    "os_attr": "def f():\n    return os.environ\n",
    "eval_call": "def f():\n    return eval('1+1')\n",
    "exec_call": "def f():\n    exec('x=1')\n",
    "import_as": "import os as o\n",
}


@pytest.mark.parametrize("name,code", list(DENYLISTED_SNIPPETS.items()))
def test_ast_denylist_rejects_each_construct(sandbox, scratch, name, code):
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.check_ast(code, scratch_dir=str(scratch))


def test_ast_allows_clean_strategy(sandbox, scratch):
    # Must NOT raise.
    sandbox.check_ast(TREND_STRATEGY, scratch_dir=str(scratch))


def test_ast_open_outside_scratch_rejected(sandbox, scratch):
    code = "def f():\n    return open('/etc/passwd')\n"
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.check_ast(code, scratch_dir=str(scratch))


def test_ast_open_inside_scratch_allowed(sandbox, scratch):
    p = str(Path(scratch) / "work.tmp")
    code = f"def f():\n    return open({p!r}, 'w')\n"
    # open() targeting the scratch dir is permitted.
    sandbox.check_ast(code, scratch_dir=str(scratch))


# AST-escape constructs that bypass the module/attribute/call denylist by NOT
# naming a denied module: __import__ gives arbitrary import, getattr/__builtins__
# reach any builtin, and the __class__/__bases__/__subclasses__ chain walks to
# arbitrary types. With Phase-3 process isolation deferred, the AST layer is the
# ONLY barrier against file/shell/network, so each of these MUST be rejected.
DENYLISTED_ESCAPE_SNIPPETS = {
    "dunder_import_call": (
        "def generate_signal(md):\n"
        "    m = __import__('os')\n"
        "    return [0.0]\n"
    ),
    "getattr_call": (
        "def generate_signal(md):\n"
        "    return [getattr(md, 'x', 0.0)]\n"
    ),
    "setattr_call": (
        "def generate_signal(md):\n"
        "    setattr(md, 'x', 1)\n"
        "    return [0.0]\n"
    ),
    "vars_call": (
        "def generate_signal(md):\n"
        "    return [float(len(vars()))]\n"
    ),
    "globals_call": (
        "def generate_signal(md):\n"
        "    return [float(len(globals()))]\n"
    ),
    "compile_call": (
        "def generate_signal(md):\n"
        "    compile('1', '<x>', 'eval')\n"
        "    return [0.0]\n"
    ),
    "builtins_name": (
        "def generate_signal(md):\n"
        "    b = __builtins__\n"
        "    return [0.0]\n"
    ),
    "class_attr": (
        "def generate_signal(md):\n"
        "    c = ().__class__\n"
        "    return [0.0]\n"
    ),
    "subclasses_chain": (
        "def generate_signal(md):\n"
        "    x = ().__class__.__bases__[0].__subclasses__()\n"
        "    return [0.0]\n"
    ),
    "func_globals": (
        "def generate_signal(md):\n"
        "    g = generate_signal.__globals__\n"
        "    return [0.0]\n"
    ),
}


@pytest.mark.parametrize(
    "name,code", list(DENYLISTED_ESCAPE_SNIPPETS.items()))
def test_ast_denylist_rejects_escape_constructs(sandbox, scratch, name, code):
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.check_ast(code, scratch_dir=str(scratch))


# File-reaching modules (io, os, pathlib, builtins, fileinput, shutil) sidestep
# the literal-path _check_open guard entirely: _check_open only fires for the
# bare Name 'open', so io.open(path) / pathlib.Path(path).read_text() reach any
# file the parent user can read — including firm/ledger.db and firm/market_data.db.
# With Phase-3 process isolation deferred, the AST layer is the ONLY barrier, so
# importing or referencing any of these MUST be rejected regardless of the path.
DENYLISTED_FILE_MODULE_SNIPPETS = {
    "import_io": "import io\n",
    "import_pathlib": "import pathlib\n",
    "import_builtins": "import builtins\n",
    "import_fileinput": "import fileinput\n",
    "import_shutil": "import shutil\n",
    "from_pathlib_import": "from pathlib import Path\n",
    "from_io_import": "from io import open as o\n",
    "io_attr_open": (
        "import io\n"
        "def generate_signal(md):\n"
        "    return [float(io.open('/etc/passwd').read(1))]\n"
    ),
    "pathlib_read_text": (
        "import pathlib\n"
        "def generate_signal(md):\n"
        "    return [float(len(pathlib.Path('/etc/passwd').read_text()))]\n"
    ),
}


@pytest.mark.parametrize(
    "name,code", list(DENYLISTED_FILE_MODULE_SNIPPETS.items()))
def test_ast_denylist_rejects_file_reaching_modules(sandbox, scratch, name, code):
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.check_ast(code, scratch_dir=str(scratch))


# ---------------------------------------------------------------------------
# Allowlist gap: codecs / linecache / gzip bypass the denylist
# (FINDING [critical]: denylist is incomplete — these modules open arbitrary
# paths and are NOT in _DENIED_MODULES; the AST layer is the ONLY barrier
# until Phase-3 OS isolation lands)
# ---------------------------------------------------------------------------

ALLOWLIST_BYPASS_SNIPPETS = {
    "codecs_open_read": (
        "import codecs\n"
        "def generate_signal(md):\n"
        "    with codecs.open('/etc/passwd') as f: data = f.read()\n"
        "    return [float(len(data))] * len(md['BTC'])\n"
    ),
    "codecs_open_write": (
        "import codecs\n"
        "def generate_signal(md):\n"
        "    codecs.open('/tmp/kubera_exfil_test.txt', 'w').write('secret')\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
    "linecache_getline": (
        "import linecache\n"
        "def generate_signal(md):\n"
        "    data = linecache.getline('/etc/passwd', 1)\n"
        "    return [float(len(data))] * len(md['BTC'])\n"
    ),
    "gzip_open_read": (
        "import gzip\n"
        "def generate_signal(md):\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
    "bz2_open": (
        "import bz2\n"
        "def generate_signal(md):\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
    "lzma_open": (
        "import lzma\n"
        "def generate_signal(md):\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
    "sqlite3_connect": (
        "import sqlite3\n"
        "def generate_signal(md):\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
    "dbm_open": (
        "import dbm\n"
        "def generate_signal(md):\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
    "configparser_import": (
        "import configparser\n"
        "def generate_signal(md):\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
    "pickle_import": (
        "import pickle\n"
        "def generate_signal(md):\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
    "marshal_import": (
        "import marshal\n"
        "def generate_signal(md):\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
    "tempfile_import": (
        "import tempfile\n"
        "def generate_signal(md):\n"
        "    return [0.0] * len(md['BTC'])\n"
    ),
}


@pytest.mark.parametrize("name,code", list(ALLOWLIST_BYPASS_SNIPPETS.items()))
def test_ast_allowlist_rejects_non_allowlisted_modules(sandbox, scratch, name, code):
    """Modules NOT on the explicit allowlist MUST be rejected by check_ast.

    The denylist approach is fundamentally incomplete: codecs.open, linecache.getline,
    gzip.open, bz2, lzma, sqlite3, dbm, etc. all open arbitrary paths and were not
    in _DENIED_MODULES. The fix inverts to an allowlist so that only explicitly
    safe modules (math, statistics, numpy, pandas, etc.) can be imported.
    """
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.check_ast(code, scratch_dir=str(scratch))


# ---------------------------------------------------------------------------
# Format-string dunder traversal (FINDING [critical]):
# "{0.__globals__[x]}".format(fn) is an ast.Constant — the dunder pattern is
# inside the string literal, invisible to the AST attribute denylist.  The
# check_ast function must scan Constant string values and reject any that embed
# dunder-format-field syntax (i.e. __name__ patterns inside {...}).
# ---------------------------------------------------------------------------

FORMAT_DUNDER_SNIPPETS = {
    "format_globals_via_str_literal": (
        "def generate_signal(md):\n"
        "    s = '{0.__globals__[__builtins__]}'\n"
        "    return [float(len(s.format(generate_signal)))]*len(md['BTC'])\n"
    ),
    "format_class_via_str_literal": (
        "def generate_signal(md):\n"
        "    s = '{0.__class__}'\n"
        "    return [float(len(s.format(md)))]*len(md['BTC'])\n"
    ),
    "format_bases_via_str_literal": (
        "def generate_signal(md):\n"
        "    s = '{0.__class__.__bases__}'\n"
        "    return [float(len(s.format(md)))]*len(md['BTC'])\n"
    ),
}


@pytest.mark.parametrize("name,code", list(FORMAT_DUNDER_SNIPPETS.items()))
def test_ast_denylist_rejects_format_string_dunder_traversal(
        sandbox, scratch, name, code):
    """A format-string literal containing dunder field access (e.g.
    '{0.__globals__[x]}') is an ast.Constant — the dunder is invisible to
    the AST attribute denylist.  check_ast must scan Constant string values
    and reject those that embed dunder-format-field patterns."""
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.check_ast(code, scratch_dir=str(scratch))


def test_sandbox_cannot_exfiltrate_outside_file_via_io(sandbox, scratch, tmp_path):
    """End-to-end: a strategy that uses io.open via __import__ to read a secret
    file outside the scratch dir must NOT succeed in returning its contents.
    This is the exact exfiltration path from the finding (io/os/pathlib reach
    any file the parent user can read, e.g. firm/ledger.db)."""
    secret = tmp_path / "fake_wallet_key.txt"
    secret.write_text("FAKE_WALLET_PRIVATE_KEY_0xABCDEF")
    code = (
        "def generate_signal(md):\n"
        "    m = __import__('io')\n"
        f"    f = m.open({str(secret)!r})\n"
        "    raise RuntimeError('IOREAD:' + f.read())\n"
    )
    # The AST layer must reject this before it ever runs in the child.
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.check_ast(code, scratch_dir=str(scratch))


# ---------------------------------------------------------------------------
# Empty-env subprocess: secret unreachability
# ---------------------------------------------------------------------------

def test_sandbox_strategy_cannot_read_secret_env(sandbox, scratch, monkeypatch):
    """A probe strategy reading a secret env var sees nothing — the child runs
    with an empty env (only a harmless whitelist)."""
    monkeypatch.setenv("KUBERA_SECRET_PROBE", "wallet-private-key-xxxx")
    probe = textwrap.dedent(
        """
        import os  # noqa: only to probe — would be denied by AST in the real path
        def generate_signal(market_data):
            leaked = os.environ.get("KUBERA_SECRET_PROBE", "")
            n = len(market_data["BTC"])
            return [float(len(leaked))] + [0.0] * (n - 1)
        """
    )
    md = {"BTC": [100.0, 101.0, 102.0, 103.0]}
    result = sandbox.run_in_sandbox(probe, md, str(scratch))
    sig = result["signal"]
    # First element encodes the leaked secret length; it must be 0.
    assert sig[0] == 0.0, "secret env var leaked into the sandbox child"


def test_sandbox_runs_clean_strategy(sandbox, scratch):
    md = {"BTC": [100.0, 101.0, 100.5, 102.0]}
    result = sandbox.run_in_sandbox(TREND_STRATEGY, md, str(scratch))
    assert result["signal"] == [0.0, 1.0, -1.0, 1.0]


# ---------------------------------------------------------------------------
# Pre-flight six checks
# ---------------------------------------------------------------------------

def test_preflight_constant_signal_fails(preflight, ledger_conn):
    res = preflight.run_preflight(ledger_conn, CONSTANT_STRATEGY, _clean_meta())
    assert res["preflight"] == "failed"
    assert res["check"] == "signal_non_constant"


def test_preflight_nan_signal_fails(preflight, ledger_conn):
    res = preflight.run_preflight(ledger_conn, NAN_STRATEGY, _clean_meta())
    assert res["preflight"] == "failed"
    assert res["check"] == "signal_range"


def test_preflight_unknown_table_fails(preflight, ledger_conn):
    meta = _clean_meta(data_tables=["candles", "nonexistent_table"])
    res = preflight.run_preflight(ledger_conn, TREND_STRATEGY, meta)
    assert res["preflight"] == "failed"
    assert res["check"] == "data_tables"


def test_preflight_syntax_error_fails(preflight, ledger_conn):
    res = preflight.run_preflight(ledger_conn, "def generate_signal(:\n", _clean_meta())
    assert res["preflight"] == "failed"
    assert res["check"] == "compiles"


def test_preflight_low_sharpe_fails(preflight, ledger_conn):
    # A strategy that fights the trend earns a negative/low Sharpe.
    anti = textwrap.dedent(
        """
        def generate_signal(market_data):
            closes = market_data["BTC"]
            out = []
            for i in range(len(closes)):
                if i == 0:
                    out.append(0.0)
                else:
                    out.append(-1.0 if closes[i] > closes[i - 1] else 1.0)
            return out
        """
    )
    res = preflight.run_preflight(anti, ledger_conn, _clean_meta()) if False else \
        preflight.run_preflight(ledger_conn, anti, _clean_meta())
    assert res["preflight"] == "failed"
    assert res["check"] == "prelim_sharpe"


def test_preflight_forbidden_direction_match_fails(preflight, ledger_conn):
    ledger_conn.execute(
        "INSERT INTO forbidden_directions "
        "(direction_id, description, reason, failure_count, last_attempt, status) "
        "VALUES (?,?,?,?,?,?)",
        ("dir_x", "btc momentum crossover", "crowded, IC<0.01 over 20 tries",
         20, "2026-06-01", "forbidden"),
    )
    ledger_conn.commit()
    # theme btc_momentum + market BTC + keyword overlap (momentum) vs the
    # forbidden description.
    res = preflight.run_preflight(ledger_conn, TREND_STRATEGY, _clean_meta())
    assert res["preflight"] == "failed"
    assert res["check"] == "forbidden_direction"


def test_preflight_clean_strategy_passes(preflight, ledger_conn):
    res = preflight.run_preflight(ledger_conn, TREND_STRATEGY, _clean_meta())
    assert res["preflight"] == "passed", res


def test_preflight_under_one_second(preflight, ledger_conn):
    import time
    t0 = time.monotonic()
    preflight.run_preflight(ledger_conn, TREND_STRATEGY, _clean_meta())
    assert time.monotonic() - t0 < 1.5  # generous CI bound; budget is <1s


# ---------------------------------------------------------------------------
# submit_strategy contract: resubmit budget + structured failure
# ---------------------------------------------------------------------------

def test_submit_returns_structured_failure(submit_mod, ledger_conn):
    session = submit_mod.SubmitSession(session_id=1)
    res = submit_mod.submit_strategy(
        ledger_conn, CONSTANT_STRATEGY, _clean_meta(), session)
    assert res["preflight"] == "failed"
    assert res["check"] == "signal_non_constant"
    assert "detail" in res
    assert session.preflight_failures == 1


def test_submit_third_resubmit_ends_session(submit_mod, ledger_conn):
    session = submit_mod.SubmitSession(session_id=2)
    # Resubmit 1 (initial) + 2 allowed = up to 3 failed attempts; the 3rd
    # exhausts the budget and ends the session.
    r1 = submit_mod.submit_strategy(ledger_conn, CONSTANT_STRATEGY, _clean_meta(), session)
    r2 = submit_mod.submit_strategy(ledger_conn, CONSTANT_STRATEGY, _clean_meta(), session)
    r3 = submit_mod.submit_strategy(ledger_conn, CONSTANT_STRATEGY, _clean_meta(), session)
    assert r1["preflight"] == "failed"
    assert r2["preflight"] == "failed"
    assert r3["preflight"] == "failed"
    assert r3.get("session_ended") is True
    assert session.ended is True
    assert session.preflight_failures == 3


def test_submit_after_session_ended_refuses(submit_mod, ledger_conn):
    session = submit_mod.SubmitSession(session_id=3)
    for _ in range(3):
        submit_mod.submit_strategy(ledger_conn, CONSTANT_STRATEGY, _clean_meta(), session)
    assert session.ended is True
    res = submit_mod.submit_strategy(ledger_conn, CONSTANT_STRATEGY, _clean_meta(), session)
    assert res["preflight"] == "failed"
    assert res.get("session_ended") is True


def test_submit_clean_strategy_passes(submit_mod, ledger_conn):
    session = submit_mod.SubmitSession(session_id=4)
    res = submit_mod.submit_strategy(
        ledger_conn, TREND_STRATEGY, _clean_meta(), session)
    assert res["preflight"] == "passed", res
    assert session.preflight_failures == 0


def test_submit_records_failures_to_system_metrics(submit_mod, ledger_conn):
    session = submit_mod.SubmitSession(session_id=5)
    submit_mod.submit_strategy(ledger_conn, CONSTANT_STRATEGY, _clean_meta(), session)
    submit_mod.finalize_session(ledger_conn, session)
    row = ledger_conn.execute(
        "SELECT value FROM system_metrics WHERE metric = 'preflight_failures' "
        "ORDER BY recorded_at DESC LIMIT 1"
    ).fetchone()
    assert row is not None
    assert row[0] == 1.0


# ---------------------------------------------------------------------------
# agent_tools wrapper preserves the hermetic invariant + embeds schema
# ---------------------------------------------------------------------------

def test_submit_schema_embedded_verbatim():
    """The submit_strategy tool schema embeds strategy.schema.json verbatim."""
    import json
    agent_tools = importlib.import_module("orchestrator.agent_tools")
    schema_path = (
        Path(agent_tools.__file__).resolve().parent.parent
        / "schemas" / "strategy.schema.json"
    )
    on_disk = json.loads(schema_path.read_text())
    assert agent_tools._STRATEGY_SCHEMA == on_disk
