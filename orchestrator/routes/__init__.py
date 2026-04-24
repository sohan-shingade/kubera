"""Route blueprints for the Kubera dashboard."""
from __future__ import annotations

from flask import Flask

from orchestrator.routes import legacy_api, stream


def register_blueprints(app: Flask) -> None:
    app.register_blueprint(legacy_api.bp)
    app.register_blueprint(stream.bp)
