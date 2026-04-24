"""pytest-playwright conftest for the Kubera dashboard e2e suite.

NOTE: The Python `playwright` package exposes a sync/async API, not a test
runner. These tests use `playwright.sync_api` directly inside pytest fixtures.
This is the zero-Node approach: no npm, no package.json, no npx.

The live server (port 5001) must be started before running these tests:
    bash tests/dashboard/e2e/fixtures/boot.sh &
    sleep 2
    pytest tests/dashboard/e2e/ -v
    kill %1 || true

Alternatively the `live_server` fixture below manages the server automatically
within the pytest session using subprocess so you can run the tests standalone:
    pytest tests/dashboard/e2e/ -v

The fixture DB is rebuilt fresh every run by boot.sh (see boot.sh comments
for the seeded rows required by the suite).
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import Page, sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[4]
E2E_DIR = Path(__file__).resolve().parent
PORT = int(os.environ.get("E2E_PORT", "5001"))
BASE_URL = f"http://127.0.0.1:{PORT}"
BOOT_SH = E2E_DIR / "fixtures" / "boot.sh"


# ---------------------------------------------------------------------------
# Server lifecycle fixture — starts boot.sh, waits for the app to be ready,
# and tears it down after the session.
# ---------------------------------------------------------------------------

def _wait_for_port(port: int, timeout: float = 15.0) -> bool:
    """Poll until port is open or timeout expires."""
    import socket
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.3)
    return False


@pytest.fixture(scope="session")
def live_server():
    """Start the fixture server for the whole pytest session.

    If the port is already open (e.g. you pre-started boot.sh externally),
    this fixture is a no-op and the server process is not owned by pytest.
    """
    import socket
    already_up = False
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.5):
            already_up = True
    except OSError:
        pass

    proc = None
    if not already_up:
        proc = subprocess.Popen(
            ["bash", str(BOOT_SH)],
            env={**os.environ, "KUBERA_TEST": "1", "PORT": str(PORT)},
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        ready = _wait_for_port(PORT, timeout=20.0)
        if not ready:
            stderr = proc.stderr.read(2000) if proc.stderr else b""
            proc.terminate()
            pytest.fail(
                f"Dashboard did not start on port {PORT} within 20s.\n"
                f"boot.sh stderr: {stderr.decode(errors='replace')}"
            )

    yield BASE_URL

    if proc is not None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


# ---------------------------------------------------------------------------
# Playwright browser/page fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def browser_instance():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture(scope="function")
def page(live_server, browser_instance) -> Page:
    """Fresh browser context (and page) per test; base URL pre-configured."""
    ctx = browser_instance.new_context(
        base_url=live_server,
        viewport={"width": 1400, "height": 900},
        # prefers-reduced-motion on by default so canvas is stable for snapshots
        reduced_motion="reduce",
    )
    pg = ctx.new_page()
    yield pg
    ctx.close()


@pytest.fixture(scope="function")
def page_with_motion(live_server, browser_instance) -> Page:
    """Page without reduced-motion — for the explicit reduced-motion test that
    needs to verify behaviour with the media feature *not* forced."""
    ctx = browser_instance.new_context(
        base_url=live_server,
        viewport={"width": 1400, "height": 900},
        reduced_motion="no-preference",
    )
    pg = ctx.new_page()
    yield pg
    ctx.close()


@pytest.fixture(scope="function")
def reduced_motion_page(live_server, browser_instance) -> Page:
    """Page with reduced-motion explicitly forced."""
    ctx = browser_instance.new_context(
        base_url=live_server,
        viewport={"width": 1400, "height": 900},
        reduced_motion="reduce",
    )
    pg = ctx.new_page()
    yield pg
    ctx.close()
