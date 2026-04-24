"""Route blueprints for the Kubera dashboard.

Each operational page + API surface lives in its own module. This file
wires them all into the Flask app.
"""
from __future__ import annotations

from flask import Flask


def register_blueprints(app: Flask) -> None:
    """Register every route blueprint. Added incrementally per plan."""
    # Blueprints registered in later tasks. Intentionally empty for scaffold.
    return None
