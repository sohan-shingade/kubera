"""P3-SEC — secrets runtime for orchestrator/executor processes ONLY
(KUBERA_V2_DESIGN.md §2b "Secrets Design"; impl plan D-2).

NEVER imported by, or wired into, research/sandbox.py's sandboxed child —
that subprocess gets an explicitly empty environment regardless of what this
module loads into the parent process (see research/sandbox.py
`_ENV_WHITELIST`). This module is the executor side of the boundary the
design draws: "Doppler injects secrets as env into the orchestrator/executor
processes only (never the sandbox)."

Two independent responsibilities:

  1. load_secrets() — verify required secret env vars are present at process
     start. Doppler CLI injection (`doppler run -- python -m
     orchestrator.scheduler ...`) happens BEFORE Python starts, so there is
     nothing for this module to fetch from Doppler's API directly — its job
     is to detect whether that injection happened. If it didn't (no Doppler,
     or Doppler was unreachable on restart), it falls back to a local
     mode-0600 env-file. If secrets are still missing after both sources,
     the process must not proceed into live trading: touches firm/HALT and
     pages via orchestrator.alerts (§2b: "if Doppler is unreachable on
     restart, processes start in HALT mode and page").

     Returns a plain dict rather than writing into os.environ — callers pass
     values explicitly (e.g. to HLClient's `private_key` constructor arg),
     so a secret loaded via the env-file fallback never has to touch the
     process's ambient environment at all.

  2. check_key_expiry() — HL API wallets expire at a 180-day max validity
     (impl plan D-2; the limit itself lives in execution/hl_client.py
     KEY_VALIDITY_DAYS / HLClient.key_expires_at — this function only
     consumes that value, it doesn't duplicate the constant). Alerts at
     T-14d (warning) and T-3d (critical, pages); an ALREADY-expired key
     pages AND halts, because an expired or pruned agent key drops its
     nonce set — reusing one is a replay risk, not just an inconvenience.
     Reuses orchestrator.alerts.alert() (the P0.2 alert path) rather than a
     new channel.

Operational wiring (no daily-cron scaffold exists yet in this repo to hook
into): run `python -m orchestrator.secrets check-expiry` once a day from
cron/launchd, with `HL_AGENT_KEY_EXPIRES_AT` set in the same secrets source
as the private key (Doppler or the env-file) — see RUNBOOK.md's key-rotation
entry for the full operator runbook.
"""
from __future__ import annotations

import argparse
import os
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from orchestrator import alerts

ROOT = Path(__file__).resolve().parent.parent
FIRM_ROOT = ROOT / "firm"
HALT_FILE = FIRM_ROOT / "HALT"

# The executor's exchange-signing key. Extend this tuple (never remove
# entries silently — a removed requirement is a security regression) as
# further secrets become load-bearing for the executor process.
REQUIRED_SECRETS: tuple[str, ...] = ("HL_AGENT_PRIVATE_KEY",)

DEFAULT_ENV_FILE = FIRM_ROOT / ".env.secrets"

KEY_EXPIRY_WARN_DAYS = 14
KEY_EXPIRY_PAGE_DAYS = 3


class SecretsUnavailable(RuntimeError):
    """Raised when required secrets are missing from both the process env
    (Doppler injection) and the env-file fallback. load_secrets() has
    already touched HALT and paged before this is raised — callers must not
    proceed into live trading after catching it."""


def _read_env_file(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE env file (one per line, '#' comments and
    blank lines skipped). Refuses a file that isn't mode-0600 — a
    world/group-readable secrets file is a bug, not a convenience, so it's
    treated as unusable rather than silently trusted."""
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode != 0o600:
        raise SecretsUnavailable(
            f"{path} must be mode 0600 (got {oct(mode)}) — refusing to read "
            f"a secrets file with loose permissions")
    out: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip()
    return out


def load_secrets(
    required: tuple[str, ...] = REQUIRED_SECRETS,
    env_file: Optional[Path] = None,
    env: Optional[dict] = None,
    halt_file: Optional[Path] = None,
) -> dict[str, str]:
    """Ensure `required` secret env vars are available; return them as a
    dict (never mutates `env`/os.environ).

    Order: (1) already present in `env` (defaults to os.environ — where
    Doppler injection lands when the process was launched via `doppler run`);
    (2) fall back to `env_file` (defaults to firm/.env.secrets, must be mode
    0600) for whatever's still missing.

    Still missing after both -> touches `halt_file` + a critical page via
    orchestrator.alerts, then raises SecretsUnavailable.
    """
    if env is None:
        env = os.environ
    if env_file is None:
        env_file = DEFAULT_ENV_FILE
    if halt_file is None:
        halt_file = HALT_FILE

    found = {k: env[k] for k in required if env.get(k)}
    missing = [k for k in required if k not in found]

    if missing and env_file.exists():
        try:
            file_vals = _read_env_file(env_file)
        except SecretsUnavailable:
            file_vals = {}
        for k in list(missing):
            if file_vals.get(k):
                found[k] = file_vals[k]
                missing.remove(k)

    if missing:
        halt_file.parent.mkdir(parents=True, exist_ok=True)
        halt_file.touch()
        alerts.alert(
            "critical",
            "Secrets unavailable at process start",
            f"Missing required secret(s) {missing} — no Doppler injection "
            f"detected and the env-file fallback ({env_file}) didn't cover "
            f"them. Touched {halt_file}; process must not proceed into live "
            f"trading.",
        )
        raise SecretsUnavailable(f"missing required secrets: {missing}")

    return found


def check_key_expiry(
    key_expires_at: Optional[datetime],
    now: Optional[datetime] = None,
    key_label: str = "HL API wallet agent key",
    halt_file: Optional[Path] = None,
) -> Optional[dict]:
    """Alert on an approaching or passed HL API wallet expiry (impl plan
    D-2: 180-day max validity — see execution/hl_client.py
    HLClient.key_expires_at, the value this function is meant to be called
    with).

    No-op (returns None) when `key_expires_at` is None (unset — no agent key
    approved through this process yet) or more than KEY_EXPIRY_WARN_DAYS out.

      T-14d .. T-3d   -> 'warning' alert.
      T-3d .. expiry  -> 'critical' alert (pages).
      past expiry     -> 'critical' alert AND touches `halt_file`: an
                         expired/pruned agent key drops its nonce set
                         (replay risk) — trading must stop, not just page.

    Returns the {"severity","title","body"} dict sent (or None on no-op).
    """
    if key_expires_at is None:
        return None
    if now is None:
        now = datetime.now(timezone.utc)
    if halt_file is None:
        halt_file = HALT_FILE

    days_left = (key_expires_at - now).total_seconds() / 86400.0

    if days_left <= 0:
        severity = "critical"
        title = f"{key_label} EXPIRED"
        body = (
            f"{key_label} expired at {key_expires_at.isoformat()} "
            f"({-days_left:.1f} days ago). Expired/pruned agent keys drop "
            f"their nonce set — reusing one is a replay risk. Touched "
            f"{halt_file}; trading halted until the key is rotated. See "
            f"RUNBOOK.md key-rotation entry.")
        halt_file.parent.mkdir(parents=True, exist_ok=True)
        halt_file.touch()
    elif days_left <= KEY_EXPIRY_PAGE_DAYS:
        severity = "critical"
        title = f"{key_label} expires in {days_left:.1f} days"
        body = (
            f"{key_label} expires {key_expires_at.isoformat()} "
            f"({days_left:.1f} days away). Rotate now — see RUNBOOK.md "
            f"key-rotation entry.")
    elif days_left <= KEY_EXPIRY_WARN_DAYS:
        severity = "warning"
        title = f"{key_label} expires in {days_left:.1f} days"
        body = (
            f"{key_label} expires {key_expires_at.isoformat()} "
            f"({days_left:.1f} days away). Schedule rotation — see "
            f"RUNBOOK.md key-rotation entry.")
    else:
        return None

    alerts.alert(severity, title, body)
    return {"severity": severity, "title": title, "body": body}


def _main(argv: Optional[list[str]] = None) -> int:
    """Operator entrypoint: `python -m orchestrator.secrets <verify|check-expiry>`.
    Deliberately NOT a `kub` subcommand — orchestrator/cli.py is owned by a
    different workstream; this stays a standalone script cron/launchd can
    invoke directly (documented in RUNBOOK.md)."""
    parser = argparse.ArgumentParser(prog="python -m orchestrator.secrets")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify", help="confirm required secrets are loadable")
    sub.add_parser("check-expiry", help="check HL_AGENT_KEY_EXPIRES_AT and alert if close")
    args = parser.parse_args(argv)

    if args.cmd == "verify":
        load_secrets()
        print("OK: required secrets present")
        return 0

    raw = os.environ.get("HL_AGENT_KEY_EXPIRES_AT", "").strip()
    if not raw:
        # Board #31c: loud, not silent — an operator whose cron runs this
        # without the var set believes key expiry is being watched when
        # nothing is checked. Warning-level alert via the existing path;
        # exit 0 (a config gap, not a failed check — cron must not flap).
        alerts.alert(
            "warning",
            "key-expiry check is checking nothing: HL_AGENT_KEY_EXPIRES_AT unset",
            "python -m orchestrator.secrets check-expiry ran with "
            "HL_AGENT_KEY_EXPIRES_AT unset — the agent-key expiry watchdog "
            "is a no-op until it is set (ISO timestamp; see RUNBOOK.md "
            "key-rotation entry).",
        )
        print("SKIP: HL_AGENT_KEY_EXPIRES_AT not set — nothing to check "
              "(warning alert sent)")
        return 0
    expires_at = datetime.fromisoformat(raw)
    result = check_key_expiry(expires_at)
    print(f"ALERTED: {result}" if result else "OK: no expiry concern")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
