"""Kubera dashboard — app factory.

Composes route blueprints, serves the operator UI and the /api surface.
Replaces dashboard_legacy.py in phases; see
docs/superpowers/specs/2026-04-24-kubera-dashboard-rebuild-design.md.
"""
from __future__ import annotations

from flask import Flask

from orchestrator.routes import register_blueprints


def create_app(*, testing: bool = False) -> Flask:
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config["TESTING"] = testing
    register_blueprints(app)
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, threaded=True)
