"""Pin signal-status pill styling so the signals table differentiates rows."""
from __future__ import annotations

from pathlib import Path

import pytest

CSS_PATH = (Path(__file__).resolve().parent.parent.parent /
            "orchestrator" / "static" / "css" / "components.css")


SIGNAL_STATUSES = [
    "submitted", "under_review", "approved", "rejected",
    "in_implementation", "live", "archived",
]


@pytest.mark.parametrize("status", SIGNAL_STATUSES)
def test_signal_status_has_dedicated_stage_pill_rule(status):
    """Each signal status must have a `.stage-pill[data-stage="X"]` rule
    so the signals table renders differentiated pills."""
    text = CSS_PATH.read_text()
    selector = f'.stage-pill[data-stage="{status}"]'
    assert selector in text, \
        f"signal status {status!r} has no stage-pill CSS rule — falls through to default"
