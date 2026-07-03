"""P3-SEC — secrets runtime + key-expiry ops alert (KUBERA_V2_DESIGN.md §2b
"Secrets Design"; impl plan D-2; task board #14).

Covers orchestrator/secrets.py:

  load_secrets() — required secret env vars present (Doppler-injected, or
  already in the process env) pass straight through; missing everywhere ->
  touches firm/HALT + pages via orchestrator.alerts (§2b: "if Doppler is
  unreachable on restart, processes start in HALT mode and page"); a local
  env-file fallback is honored ONLY if it's mode 0600.

  check_key_expiry() — impl plan D-2 (HL API wallets: 180-day max validity):
  T-14d warns, T-3d pages (critical), and an ALREADY-expired key both pages
  AND halts (expired/pruned agent keys drop their nonce set — reuse is a
  replay risk, not just an inconvenience).

  Integration with P3-SBX: a secret loaded here (executor-process-only) must
  be structurally unreachable from research.sandbox.run_in_sandbox's child,
  even when the probe bypasses the AST layer entirely and reads os.environ
  directly — proving "executor holds keys, sandbox probe cannot see them."

All tests use tmp_path for HALT/env-file paths — firm/HALT is NEVER touched.
orchestrator.alerts.alert is monkeypatched to a recording stub in every test
that exercises an alert path, so no test depends on (or risks) a real
Healthchecks.io network call.
"""
from __future__ import annotations

import importlib
import os
import stat
import textwrap
from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture
def secrets_mod():
    return importlib.import_module("orchestrator.secrets")


@pytest.fixture
def recorded_alerts(monkeypatch, secrets_mod):
    """Spy on orchestrator.alerts.alert as secrets_mod sees it (it imports
    the function directly), recording (severity, title, body) tuples instead
    of routing to a real channel."""
    calls = []

    def _fake_alert(severity, title, body):
        calls.append((severity, title, body))

    monkeypatch.setattr(secrets_mod, "alerts", secrets_mod.alerts)  # sanity: module exists
    monkeypatch.setattr(secrets_mod.alerts, "alert", _fake_alert)
    return calls


def _write_env_file(path, content: str, mode=0o600):
    path.write_text(content)
    os.chmod(path, mode)


# ---------------------------------------------------------------------------
# load_secrets()
# ---------------------------------------------------------------------------

def test_load_secrets_from_process_env(secrets_mod, tmp_path, recorded_alerts):
    """Already-present env vars (Doppler injection, or plain env) pass
    straight through — no HALT, no alert."""
    halt_file = tmp_path / "HALT"
    result = secrets_mod.load_secrets(
        required=("HL_AGENT_PRIVATE_KEY",),
        env={"HL_AGENT_PRIVATE_KEY": "0xFAKE_NOT_REAL"},
        env_file=tmp_path / "nonexistent.env",
        halt_file=halt_file,
    )
    assert result["HL_AGENT_PRIVATE_KEY"] == "0xFAKE_NOT_REAL"
    assert not halt_file.exists()
    assert recorded_alerts == []


def test_load_secrets_falls_back_to_env_file(secrets_mod, tmp_path, recorded_alerts):
    env_file = tmp_path / "secrets.env"
    _write_env_file(env_file, "HL_AGENT_PRIVATE_KEY=0xFAKE_FROM_FILE\n")
    halt_file = tmp_path / "HALT"
    result = secrets_mod.load_secrets(
        required=("HL_AGENT_PRIVATE_KEY",),
        env={},
        env_file=env_file,
        halt_file=halt_file,
    )
    assert result["HL_AGENT_PRIVATE_KEY"] == "0xFAKE_FROM_FILE"
    assert not halt_file.exists()
    assert recorded_alerts == []


def test_load_secrets_rejects_loose_permission_env_file(secrets_mod, tmp_path, recorded_alerts):
    """A world/group-readable secrets file must not be trusted — treated as
    unusable (same as missing), which HALTs since there's no other source."""
    env_file = tmp_path / "secrets.env"
    _write_env_file(env_file, "HL_AGENT_PRIVATE_KEY=0xFAKE_LOOSE\n", mode=0o644)
    halt_file = tmp_path / "HALT"
    with pytest.raises(secrets_mod.SecretsUnavailable):
        secrets_mod.load_secrets(
            required=("HL_AGENT_PRIVATE_KEY",),
            env={},
            env_file=env_file,
            halt_file=halt_file,
        )
    assert halt_file.exists(), "loose-permission env-file must be treated as missing -> HALT"
    assert recorded_alerts and recorded_alerts[0][0] == "critical"


def test_load_secrets_halts_and_pages_when_missing_everywhere(secrets_mod, tmp_path, recorded_alerts):
    halt_file = tmp_path / "HALT"
    with pytest.raises(secrets_mod.SecretsUnavailable):
        secrets_mod.load_secrets(
            required=("HL_AGENT_PRIVATE_KEY",),
            env={},
            env_file=tmp_path / "nonexistent.env",
            halt_file=halt_file,
        )
    assert halt_file.exists()
    assert len(recorded_alerts) == 1
    severity, title, body = recorded_alerts[0]
    assert severity == "critical"
    assert "HL_AGENT_PRIVATE_KEY" in body


def test_load_secrets_does_not_mutate_process_environ(secrets_mod, tmp_path, monkeypatch):
    """load_secrets returns a dict; it must not write into the real
    os.environ as a side effect (callers pass values explicitly, e.g. to
    HLClient's constructor — no global secret leakage into ambient env)."""
    monkeypatch.delenv("HL_AGENT_PRIVATE_KEY_PROBE", raising=False)
    env_file = tmp_path / "secrets.env"
    _write_env_file(env_file, "HL_AGENT_PRIVATE_KEY_PROBE=0xFAKE\n")
    secrets_mod.load_secrets(
        required=("HL_AGENT_PRIVATE_KEY_PROBE",),
        env={},
        env_file=env_file,
        halt_file=tmp_path / "HALT",
    )
    assert "HL_AGENT_PRIVATE_KEY_PROBE" not in os.environ


# ---------------------------------------------------------------------------
# check_key_expiry()
# ---------------------------------------------------------------------------

def _now():
    return datetime(2026, 7, 2, tzinfo=timezone.utc)


def test_key_expiry_none_is_noop(secrets_mod, recorded_alerts):
    assert secrets_mod.check_key_expiry(None, now=_now()) is None
    assert recorded_alerts == []


def test_key_expiry_far_out_is_noop(secrets_mod, recorded_alerts):
    expires = _now() + timedelta(days=60)
    assert secrets_mod.check_key_expiry(expires, now=_now()) is None
    assert recorded_alerts == []


def test_key_expiry_warns_at_14_days(secrets_mod, recorded_alerts):
    expires = _now() + timedelta(days=10)
    result = secrets_mod.check_key_expiry(expires, now=_now())
    assert result["severity"] == "warning"
    assert recorded_alerts and recorded_alerts[0][0] == "warning"


def test_key_expiry_pages_at_3_days(secrets_mod, recorded_alerts):
    expires = _now() + timedelta(days=2)
    result = secrets_mod.check_key_expiry(expires, now=_now())
    assert result["severity"] == "critical"
    assert recorded_alerts and recorded_alerts[0][0] == "critical"


def test_key_expiry_halts_when_already_expired(secrets_mod, recorded_alerts, tmp_path):
    expires = _now() - timedelta(days=1)
    halt_file = tmp_path / "HALT"
    result = secrets_mod.check_key_expiry(expires, now=_now(), halt_file=halt_file)
    assert result["severity"] == "critical"
    assert "EXPIRED" in result["title"]
    assert halt_file.exists(), "an expired agent key must halt trading (nonce-set replay risk)"


def test_key_expiry_boundary_exactly_14_days_warns(secrets_mod, recorded_alerts):
    expires = _now() + timedelta(days=14)
    result = secrets_mod.check_key_expiry(expires, now=_now())
    assert result is not None and result["severity"] == "warning"


def test_key_expiry_boundary_just_over_14_days_is_noop(secrets_mod, recorded_alerts):
    expires = _now() + timedelta(days=14, hours=1)
    assert secrets_mod.check_key_expiry(expires, now=_now()) is None


# ---------------------------------------------------------------------------
# Integration with P3-SBX: executor holds keys, sandbox probe cannot see them
# ---------------------------------------------------------------------------

def test_secret_loaded_by_executor_is_unreachable_from_sandbox(secrets_mod, tmp_path):
    """The whole point of §2b Secrets Design: secrets loaded into the
    EXECUTOR process (this module) must be structurally invisible to the
    sandboxed strategy child, even when the probe bypasses check_ast
    entirely and reads os.environ directly."""
    sandbox = importlib.import_module("research.sandbox")

    env_file = tmp_path / "secrets.env"
    _write_env_file(env_file, "HL_AGENT_PRIVATE_KEY=FAKE-not-a-real-wallet-key\n")
    loaded = secrets_mod.load_secrets(
        required=("HL_AGENT_PRIVATE_KEY",),
        env={},
        env_file=env_file,
        halt_file=tmp_path / "HALT",
    )
    assert loaded["HL_AGENT_PRIVATE_KEY"] == "FAKE-not-a-real-wallet-key"

    # Put the loaded secret into THIS process's env, exactly as an executor
    # would hold it in memory / ambient env after load_secrets() succeeds —
    # then prove the sandboxed child (which gets an explicit empty env,
    # research/sandbox.py's _ENV_WHITELIST) never sees it.
    os.environ["HL_AGENT_PRIVATE_KEY"] = loaded["HL_AGENT_PRIVATE_KEY"]
    try:
        probe = textwrap.dedent("""
            import os
            def generate_signal(market_data):
                leaked = os.environ.get("HL_AGENT_PRIVATE_KEY", "")
                return [float(len(leaked))] * len(market_data["BTC"])
            """)
        scratch = tmp_path / "scratch"
        scratch.mkdir()
        result = sandbox.run_in_sandbox(probe, {"BTC": [1.0, 2.0, 3.0]}, str(scratch))
        assert result["signal"][0] == 0.0, "executor secret leaked into the sandboxed child"
    finally:
        del os.environ["HL_AGENT_PRIVATE_KEY"]


# ---------------------------------------------------------------------------
# Board #31c: `python -m orchestrator.secrets check-expiry` with
# HL_AGENT_KEY_EXPIRES_AT unset must ALERT (warning level) rather than
# silently print SKIP — an operator who never set the var believes the
# expiry cron is protecting them when it is checking nothing. Exit code
# stays 0: an unset var is a config gap, not a failed check.
# ---------------------------------------------------------------------------

def test_check_expiry_unset_var_warns_but_exits_zero(
        secrets_mod, recorded_alerts, monkeypatch, capsys):
    monkeypatch.delenv("HL_AGENT_KEY_EXPIRES_AT", raising=False)
    rc = secrets_mod._main(["check-expiry"])
    assert rc == 0
    warnings = [c for c in recorded_alerts if c[0] == "warning"]
    assert len(warnings) == 1
    assert "HL_AGENT_KEY_EXPIRES_AT" in warnings[0][1] + warnings[0][2]


def test_check_expiry_set_var_does_not_fire_unset_warning(
        secrets_mod, recorded_alerts, monkeypatch, capsys):
    far_out = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()
    monkeypatch.setenv("HL_AGENT_KEY_EXPIRES_AT", far_out)
    rc = secrets_mod._main(["check-expiry"])
    assert rc == 0
    assert recorded_alerts == []
