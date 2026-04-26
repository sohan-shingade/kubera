"""Route blueprints for the Kubera dashboard."""
from __future__ import annotations

from flask import Flask

from orchestrator.routes import legacy_api, stream, home, partials, paper, live, agents, log, explainer, kiosk, signoff, command


def register_blueprints(app: Flask) -> None:
    app.register_blueprint(legacy_api.bp)
    app.register_blueprint(stream.bp)
    app.register_blueprint(home.bp)
    app.register_blueprint(partials.bp)
    from orchestrator.routes import cockpit
    app.register_blueprint(cockpit.bp)
    app.register_blueprint(paper.bp)
    app.register_blueprint(live.bp)
    app.register_blueprint(agents.bp)
    app.register_blueprint(log.bp)
    app.register_blueprint(explainer.bp)
    app.register_blueprint(kiosk.bp)
    app.register_blueprint(signoff.bp)
    app.register_blueprint(command.bp)
    # Register paper-related partials now that paper module is imported
    partials._PARTIALS.update({
        "paper_portfolio":  ("partials/paper_portfolio.html",  lambda: {"portfolio": paper._portfolio()}),
        "paper_strategies": ("partials/paper_strategies.html", lambda: {"strategies": paper._paper_strategies()}),
        "killed_sessions":  ("partials/killed_sessions.html",  lambda: {"killed": paper._killed_sessions()}),
    })
