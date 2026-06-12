"""
Tests for orchestrator.deadman and orchestrator.alerts.

Bug loop discipline: RED first — these tests are written before the production
modules exist. They will fail with ImportError / AttributeError until the
implementation is in place.
"""
import importlib
import urllib.request
from unittest.mock import patch, MagicMock

import pytest


# ---------------------------------------------------------------------------
# orchestrator.deadman tests
# ---------------------------------------------------------------------------

class TestDeadmanPing:
    def test_ping_hits_url(self, monkeypatch):
        """ping() makes a GET request to HEALTHCHECKS_PING_URL."""
        monkeypatch.setenv("HEALTHCHECKS_PING_URL", "https://hc-ping.example.com/abc123")
        import orchestrator.deadman as dm
        importlib.reload(dm)  # pick up env var change

        opened_urls = []

        def fake_urlopen(req, timeout):
            opened_urls.append(req if isinstance(req, str) else req.full_url)
            resp = MagicMock()
            resp.__enter__ = lambda s: s
            resp.__exit__ = MagicMock(return_value=False)
            return resp

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        result = dm.ping()
        assert result is True
        assert len(opened_urls) == 1
        assert opened_urls[0].startswith("https://hc-ping.example.com/abc123")

    def test_ping_fail_suffix(self, monkeypatch):
        """ping(kind='fail') appends /fail to the URL."""
        monkeypatch.setenv("HEALTHCHECKS_PING_URL", "https://hc-ping.example.com/abc123")
        import orchestrator.deadman as dm
        importlib.reload(dm)

        opened_urls = []

        def fake_urlopen(req, timeout):
            opened_urls.append(req if isinstance(req, str) else req.full_url)
            resp = MagicMock()
            resp.__enter__ = lambda s: s
            resp.__exit__ = MagicMock(return_value=False)
            return resp

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        dm.ping(kind="fail")
        assert opened_urls[0].endswith("/fail")

    def test_ping_start_suffix(self, monkeypatch):
        """ping(kind='start') appends /start to the URL."""
        monkeypatch.setenv("HEALTHCHECKS_PING_URL", "https://hc-ping.example.com/abc123")
        import orchestrator.deadman as dm
        importlib.reload(dm)

        opened_urls = []

        def fake_urlopen(req, timeout):
            opened_urls.append(req if isinstance(req, str) else req.full_url)
            resp = MagicMock()
            resp.__enter__ = lambda s: s
            resp.__exit__ = MagicMock(return_value=False)
            return resp

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        dm.ping(kind="start")
        assert opened_urls[0].endswith("/start")

    def test_ping_unset_env_noop(self, monkeypatch):
        """ping() returns False and makes NO HTTP call when env var is unset."""
        monkeypatch.delenv("HEALTHCHECKS_PING_URL", raising=False)
        import orchestrator.deadman as dm
        importlib.reload(dm)

        called = []

        def fake_urlopen(req, timeout):
            called.append(True)
            return MagicMock()

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        result = dm.ping()
        assert result is False
        assert called == []

    def test_ping_swallows_http_exception(self, monkeypatch):
        """ping() swallows HTTP errors and does NOT re-raise."""
        monkeypatch.setenv("HEALTHCHECKS_PING_URL", "https://hc-ping.example.com/abc123")
        import orchestrator.deadman as dm
        importlib.reload(dm)

        def fake_urlopen(req, timeout):
            raise OSError("connection refused")

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        # Must not raise
        result = dm.ping()
        assert result is False

    def test_ping_passes_5s_timeout(self, monkeypatch):
        """ping() passes a 5-second timeout to urlopen."""
        monkeypatch.setenv("HEALTHCHECKS_PING_URL", "https://hc-ping.example.com/abc123")
        import orchestrator.deadman as dm
        importlib.reload(dm)

        captured_timeouts = []

        def fake_urlopen(req, timeout):
            captured_timeouts.append(timeout)
            resp = MagicMock()
            resp.__enter__ = lambda s: s
            resp.__exit__ = MagicMock(return_value=False)
            return resp

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        dm.ping()
        assert captured_timeouts == [5]

    def test_enabled_true_when_env_set(self, monkeypatch):
        """enabled() returns True when HEALTHCHECKS_PING_URL is set."""
        monkeypatch.setenv("HEALTHCHECKS_PING_URL", "https://hc-ping.example.com/abc123")
        import orchestrator.deadman as dm
        importlib.reload(dm)
        assert dm.enabled() is True

    def test_enabled_false_when_env_unset(self, monkeypatch):
        """enabled() returns False when HEALTHCHECKS_PING_URL is not set."""
        monkeypatch.delenv("HEALTHCHECKS_PING_URL", raising=False)
        import orchestrator.deadman as dm
        importlib.reload(dm)
        assert dm.enabled() is False


# ---------------------------------------------------------------------------
# orchestrator.alerts tests
# ---------------------------------------------------------------------------

class TestAlerts:
    def test_critical_routes_to_fail_ping(self, monkeypatch):
        """alert(severity='critical', ...) triggers a deadman fail-ping."""
        monkeypatch.setenv("HEALTHCHECKS_PING_URL", "https://hc-ping.example.com/abc123")
        import orchestrator.deadman as dm
        import orchestrator.alerts as al
        importlib.reload(dm)
        importlib.reload(al)

        ping_calls = []

        def fake_ping(kind="success"):
            ping_calls.append(kind)
            return True

        monkeypatch.setattr(dm, "ping", fake_ping)
        # alerts.py must reference the same dm object after monkeypatch
        monkeypatch.setattr(al, "_dm", dm)
        al.alert("critical", "System down", "No ticks in 5 min")
        assert "fail" in ping_calls

    def test_non_critical_does_not_fail_ping(self, monkeypatch):
        """alert(severity='warning', ...) does NOT trigger a fail-ping."""
        monkeypatch.setenv("HEALTHCHECKS_PING_URL", "https://hc-ping.example.com/abc123")
        import orchestrator.deadman as dm
        import orchestrator.alerts as al
        importlib.reload(dm)
        importlib.reload(al)

        ping_calls = []

        def fake_ping(kind="success"):
            ping_calls.append(kind)
            return True

        monkeypatch.setattr(dm, "ping", fake_ping)
        monkeypatch.setattr(al, "_dm", dm)
        al.alert("warning", "Slow tick", "Tick took 30s")
        assert "fail" not in ping_calls
