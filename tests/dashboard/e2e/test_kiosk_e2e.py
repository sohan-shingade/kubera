"""e2e: KIOSK page — entry, scene rotation, keyboard shortcuts.

Mirrors the plan's kiosk.spec.js but written as Python pytest/sync_api tests.
"""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect


def test_k_enters_kiosk_esc_returns_home(page: Page) -> None:
    """'K' enters kiosk; pipeline scene is visible; Esc returns home."""
    page.goto("/")
    page.keyboard.press("K")
    page.wait_for_url(re.compile(r"/kiosk$"))
    # First scene (pipeline) should be visible
    expect(page.locator('.scene[data-scene="pipeline"]')).to_be_visible()
    # Esc navigates back to /
    page.keyboard.press("Escape")
    page.wait_for_url(re.compile(r"/$"))
    assert page.url.rstrip("/").endswith(("5001", "5000")) or re.search(r"/$", page.url)


def test_kiosk_manual_scene_advance_with_arrow_right(page: Page) -> None:
    """ArrowRight manually advances the kiosk scene."""
    page.goto("/kiosk")
    # Get first visible scene
    first_scene = page.locator(".scene:not([hidden])").first
    first_data_scene = first_scene.get_attribute("data-scene")
    # Advance
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(100)  # let JS run
    second_scene = page.locator(".scene:not([hidden])").first
    second_data_scene = second_scene.get_attribute("data-scene")
    assert second_data_scene != first_data_scene, (
        f"Expected scene to advance past '{first_data_scene}', "
        f"but still showing '{second_data_scene}'"
    )


def test_kiosk_pipeline_scene_baseline(page: Page) -> None:
    """Visual regression: kiosk pipeline scene.

    The ember canvas is masked to avoid flakiness from the particle animation.
    """
    from pathlib import Path
    page.goto("/kiosk")
    page.wait_for_timeout(400)

    snapshot_dir = Path(__file__).parent / "snapshots"
    snapshot_dir.mkdir(exist_ok=True)
    snapshot_path = snapshot_dir / "kiosk-pipeline.png"

    screenshot = page.screenshot(
        mask=[page.locator("#ember")],
        full_page=False,
    )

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
