"""
Alert routing skeleton.

alert(severity, title, body) — routes to registered channels.

Current channels:
  - Always: log the alert.
  - severity='critical': Healthchecks.io fail-ping (triggers phone notification).

Structure: channels are a list of callables (severity, title, body) → None.
Phase 3 economic-liveness checks will register additional callables here.
No speculative features (no email, no Telegram, no retry queues).
"""
import logging

from orchestrator import deadman as _dm

_LOG = logging.getLogger(__name__)


def _channel_healthchecks_fail(severity: str, title: str, body: str) -> None:
    """Emit a Healthchecks.io fail-ping for critical alerts only."""
    if severity == "critical":
        _dm.ping(kind="fail")


# Ordered list of channel callables.  Phase 3 appends here.
_CHANNELS = [
    _channel_healthchecks_fail,
]


def alert(severity: str, title: str, body: str) -> None:
    """
    Route an alert to all registered channels.

    severity: 'critical' | 'warning' | 'info'  (open-ended string)
    title:    short one-line summary
    body:     detail text
    """
    _LOG.warning("ALERT [%s] %s — %s", severity.upper(), title, body)
    for channel in _CHANNELS:
        try:
            channel(severity, title, body)
        except Exception as exc:  # noqa: BLE001
            _LOG.warning("alerts: channel %s raised — %s: %s",
                         getattr(channel, "__name__", channel),
                         type(exc).__name__, exc)
