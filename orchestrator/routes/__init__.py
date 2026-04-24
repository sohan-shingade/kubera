"""Route blueprints for the Kubera dashboard."""
from __future__ import annotations

from flask import Flask

from orchestrator.routes import legacy_api, stream, home, partials, strategies


def register_blueprints(app: Flask) -> None:
    app.register_blueprint(legacy_api.bp)
    app.register_blueprint(stream.bp)
    app.register_blueprint(home.bp)
    app.register_blueprint(partials.bp)
    app.register_blueprint(strategies.bp)
