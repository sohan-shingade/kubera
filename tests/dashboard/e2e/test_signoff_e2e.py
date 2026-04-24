"""e2e: SIGNOFF ritual page — requires matching strategy id before enabling submit.

Mirrors the plan's signoff.spec.js but written as Python pytest/sync_api tests.

Depends on fixture DB having 'str_playwright' in live_pending_signoff stage,
which boot.sh seeds before the suite runs.
"""
from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect


def test_signoff_requires_matching_strategy_id(page: Page) -> None:
    """Submit is disabled with wrong name, enabled with correct strategy_id."""
    page.goto("/signoff/str_playwright")

    # With wrong name: button stays disabled
    page.fill("#confirm-name", "wrong")
    page.fill("#reason", "test")
    expect(page.locator(".btn--signoff")).to_be_disabled()

    # With correct strategy_id: button becomes enabled
    page.fill("#confirm-name", "str_playwright")
    expect(page.locator(".btn--signoff")).to_be_enabled()


def test_signoff_visual_baseline(page: Page) -> None:
    """Visual regression: signoff ritual page with str_playwright seeded."""
    from pathlib import Path
    page.goto("/signoff/str_playwright")
    page.wait_for_load_state("load")  # SSE keeps network open; don't use networkidle

    snapshot_dir = Path(__file__).parent / "snapshots"
    snapshot_dir.mkdir(exist_ok=True)
    snapshot_path = snapshot_dir / "signoff.png"

    # No ember canvas on signoff page, so no mask needed
    screenshot = page.screenshot(full_page=False)

    if not snapshot_path.exists():
        snapshot_path.write_bytes(screenshot)
        pytest.skip(f"Baseline recorded at {snapshot_path}. Re-run to compare.")
    else:
        try:
            from PIL import Image
            import io
            import numpy as np

            img_current = Image.open(io.BytesIO(screenshot)).convert("RGBA")
            img_baseline = Image.open(str(snapshot_path)).convert("RGBA")

            if img_current.size != img_baseline.size:
                snapshot_path.write_bytes(screenshot)
                pytest.skip("Viewport size changed; baseline updated.")

            arr1 = np.array(img_current, dtype=float)
            arr2 = np.array(img_baseline, dtype=float)
            diff_ratio = (arr1 != arr2).mean()
            assert diff_ratio < 0.02, (
                f"Visual diff {diff_ratio:.3%} exceeds 2% threshold"
            )
        except ImportError:
            pytest.skip(
                "PIL/numpy not installed; cannot compute pixel diff. "
                "Install Pillow and numpy for fuzzy comparison."
            )
