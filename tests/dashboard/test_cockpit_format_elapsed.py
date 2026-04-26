"""Direct unit tests for _format_elapsed — pins edge cases."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta

from orchestrator.routes.cockpit import _format_elapsed


def _ts(seconds_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
            ).isoformat(timespec="microseconds").replace("+00:00", "Z")


def test_sub_minute_returns_zero_minutes_seconds():
    s = _format_elapsed(_ts(seconds_ago=42))
    assert s == "0:42" or s == "00:42", f"unexpected: {s!r}"


def test_hour_boundary_renders_with_hour_segment():
    """3601 seconds → 1:00:01 form (NOT 60:01)."""
    s = _format_elapsed(_ts(seconds_ago=3601))
    assert "1:00:01" in s, f"unexpected: {s!r}"


def test_handles_plus_zero_zero_offset_form():
    iso = (datetime.now(timezone.utc) - timedelta(seconds=15)
           ).isoformat(timespec="microseconds")  # leaves '+00:00' suffix
    s = _format_elapsed(iso)
    assert s == "0:15" or s == "00:15", f"unexpected: {s!r}"


def test_negative_elapsed_clamps_to_zero():
    """Clock skew: started_at in the future → 0 elapsed, not negative."""
    future_iso = (datetime.now(timezone.utc) + timedelta(seconds=30)
                  ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    s = _format_elapsed(future_iso)
    assert s.startswith("0:"), f"unexpected: {s!r}"
