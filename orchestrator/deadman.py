"""
External deadman / heartbeat integration — Healthchecks.io leg 2.

Usage:
    ping()              # signal a successful scheduler tick
    ping(kind="fail")   # signal an abnormal exit / alert condition
    ping(kind="start")  # signal tick start (optional, for duration tracking)
    enabled()           # True when HEALTHCHECKS_PING_URL is set

All failures are SOFT: any exception is logged and swallowed. This module
must never crash or block the scheduler.

Configuration:
    Set HEALTHCHECKS_PING_URL to your Healthchecks.io ping URL, e.g.
    https://hc-ping.com/<uuid>
    Leave unset (or empty) to disable — no HTTP calls will be made.
"""
import logging
import os
import urllib.request

_LOG = logging.getLogger(__name__)

# Read once at import time; reloading the module re-reads the env var.
_PING_URL: str = os.environ.get("HEALTHCHECKS_PING_URL", "").strip()

if _PING_URL:
    _LOG.info("deadman: Healthchecks.io enabled (%s)", _PING_URL)
else:
    _LOG.info("deadman: HEALTHCHECKS_PING_URL not set — deadman disabled")


def enabled() -> bool:
    """Return True when HEALTHCHECKS_PING_URL is configured."""
    return bool(_PING_URL)


def ping(kind: str = "success") -> bool:
    """
    Send a heartbeat ping to Healthchecks.io.

    kind:
        "success" — normal tick completed (base URL, no suffix)
        "fail"    — abnormal exit; appends /fail
        "start"   — tick beginning; appends /start

    Returns True on a successful HTTP call, False otherwise (disabled,
    network error, etc.). Never raises.
    """
    if not _PING_URL:
        return False

    url = _PING_URL
    if kind == "fail":
        url = _PING_URL.rstrip("/") + "/fail"
    elif kind == "start":
        url = _PING_URL.rstrip("/") + "/start"

    try:
        with urllib.request.urlopen(url, timeout=5):
            pass
        return True
    except Exception as exc:  # noqa: BLE001
        _LOG.warning("deadman: ping(%s) failed — %s: %s", kind, type(exc).__name__, exc)
        return False
