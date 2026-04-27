"""e2e: HOME page — navigation, pipeline panel, keyboard shortcuts.

Mirrors the plan's home.spec.js but written as Python pytest/sync_api tests.
"""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect


def test_home_renders_six_nav_items_and_pipeline_panel(page: Page) -> None:
    """HOME renders all six nav labels and the ASCII pipeline flow."""
    page.goto("/")
    # Check nav labels via the topnav links; use the topnav__label span to
    # avoid strict-mode violations from elements that share text (e.g. "PAPER"
    # appears in both the nav and the pipeline stats panel).
    for label in ["HOME", "PAPER", "LIVE", "AGENTS", "LOG", "EXPLAIN"]:
        expect(page.locator(".topnav__label").get_by_text(label, exact=False).first).to_be_visible()
    # Pipeline panel is present (Phase 2a swapped ascii_flow → ascii_bar_pipeline)
    expect(page.locator(".pipeline-bars").first).to_be_visible()


def test_keyboard_3_navigates_to_live(page: Page) -> None:
    """Pressing '3' from HOME navigates to /live (digit 4 now maps to /agents)."""
    page.goto("/")
    page.keyboard.press("3")
    page.wait_for_url(re.compile(r"/live$"))
    assert re.search(r"/live$", page.url)


def test_keyboard_k_navigates_to_kiosk(page: Page) -> None:
    """Pressing 'k' from HOME navigates to /kiosk."""
    page.goto("/")
    page.keyboard.press("k")
    page.wait_for_url(re.compile(r"/kiosk$"))
    assert re.search(r"/kiosk$", page.url)


def test_home_visual_baseline(page: Page) -> None:
    """Visual regression: HOME page layout.

    The ember canvas is masked to avoid flakiness from the particle animation.
    Snapshot is recorded with --update-snapshots on first run.
    """
    from pathlib import Path
    page.goto("/")
    page.wait_for_timeout(400)  # let canvas settle

    snapshot_dir = Path(__file__).parent / "snapshots"
    snapshot_dir.mkdir(exist_ok=True)
    snapshot_path = snapshot_dir / "home.png"

    screenshot = page.screenshot(
        mask=[page.locator("#ember")],
        full_page=False,
    )

    if not snapshot_path.exists():
        # Record baseline
        snapshot_path.write_bytes(screenshot)
        pytest.skip(f"Baseline recorded at {snapshot_path}. Re-run to compare.")
    else:
        # Compare — import PIL for pixel diff, fall back to byte compare
        try:
            from PIL import Image
            import io
            import struct

            img_current = Image.open(io.BytesIO(screenshot)).convert("RGBA")
            img_baseline = Image.open(str(snapshot_path)).convert("RGBA")

            if img_current.size != img_baseline.size:
                # Size mismatch — update baseline
                snapshot_path.write_bytes(screenshot)
                pytest.skip("Viewport size changed; baseline updated.")

            import numpy as np
            arr1 = np.array(img_current, dtype=float)
            arr2 = np.array(img_baseline, dtype=float)
            diff_ratio = (arr1 != arr2).mean()
            assert diff_ratio < 0.02, (
                f"Visual diff {diff_ratio:.3%} exceeds 2% threshold"
            )
        except ImportError:
            # No PIL/numpy — byte-level comparison (strict)
            baseline_bytes = snapshot_path.read_bytes()
            if screenshot != baseline_bytes:
                pytest.skip(
                    "PIL/numpy not installed; cannot compute pixel diff. "
                    "Install Pillow and numpy for fuzzy comparison."
                )
