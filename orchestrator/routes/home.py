# orchestrator/routes/home.py
from flask import Blueprint, render_template
from orchestrator.routes.partials import (
    _pipeline_counts, _vitals, _ticker, _sessions_in_flight, _agents_heartbeat,
)

bp = Blueprint("home", __name__)


@bp.route("/")
def home():
    return render_template("home.html",
        active_page="home",
        counts=_pipeline_counts(),
        v=_vitals(),
        rows=_ticker(),
        sessions=_sessions_in_flight(),
        agents=_agents_heartbeat(),
    )
