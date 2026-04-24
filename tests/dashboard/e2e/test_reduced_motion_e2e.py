"""e2e: Reduced-motion accessibility — ember canvas skips frame() under prefers-reduced-motion.

Mirrors the plan's reduced-motion.spec.js but written as Python pytest/sync_api tests.

Uses `reduced_motion_page` fixture (from conftest.py) which forces
prefers-reduced-motion: reduce in the browser context.
"""
from __future__ import annotations

from playwright.sync_api import Page, expect


def test_canvas_ember_is_blank_under_reduced_motion(reduced_motion_page: Page) -> None:
    """Under reduced motion, the ember canvas does not draw particles.

    Our ember-canvas.js checks matchMedia('(prefers-reduced-motion: reduce)') and
    skips frame() entirely, so the canvas image data should be all-transparent (alpha=0).

    We sample every ~40000th alpha byte (same interval as the spec) to avoid
    a full-buffer read being slow. If any sampled alpha is non-zero the canvas
    is still animating and the test fails.
    """
    reduced_motion_page.goto("/")
    # Give the JS modules time to initialize and run any initial frame attempt
    reduced_motion_page.wait_for_timeout(600)

    # Canvas element must exist
    expect(reduced_motion_page.locator("#ember")).to_be_attached()

    # Check that no particles were drawn: sample alpha channel at intervals
    blank = reduced_motion_page.locator("#ember").evaluate("""el => {
        const ctx = el.getContext('2d');
        if (!ctx) return true;  // canvas not supported → pass
        const d = ctx.getImageData(0, 0, el.width, el.height).data;
        for (let i = 3; i < d.length; i += 40000) {
            if (d[i] !== 0) return false;
        }
        return true;
    }""")

    assert blank, (
        "Ember canvas drew particles even with prefers-reduced-motion: reduce. "
        "Check ember-canvas.js: it should bail before requestAnimationFrame "
        "when matchMedia('(prefers-reduced-motion: reduce)').matches is true."
    )
