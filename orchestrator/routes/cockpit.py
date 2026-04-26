"""Cockpit zones — fragment-rendered partials for the redesigned home page.

Each zone is its own htmx-polled fragment. Pure-logic helpers (cycle state,
token cost) are kept in this module so they can be unit-tested without
hitting Flask. Spec: docs/superpowers/specs/2026-04-26-home-redesign-cockpit.md.
"""
from __future__ import annotations

import importlib
import sys

from flask import Blueprint

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("cockpit", __name__)


@bp.route("/partials/cockpit/_ping")
def _ping():
    return "pong"
