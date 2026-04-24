# orchestrator/routes/home.py
from flask import Blueprint, render_template, request
bp = Blueprint("home", __name__)

@bp.route("/")
def home():
    return render_template("home.html", active_page="home")
