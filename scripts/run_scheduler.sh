#!/bin/bash
# Kubera scheduler launcher — real mode.
# Sources operator secrets (deadman ping URL etc), scrubs API key so the
# Agent SDK bills the Max subscription (KUBERA_V2_DESIGN.md §0b), then runs.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f firm/secrets.env ] && source firm/secrets.env
unset ANTHROPIC_API_KEY
exec /opt/homebrew/bin/python3.11 -m orchestrator.scheduler "$@"
