# Contributing to Kubera

## The Bug Loop (Mandatory)

Every bug fix follows the RED → GREEN → REFACTOR loop. No exceptions.

1. **RED** — Write the failing test first. Reproduce the bug.
2. **VERIFY RED** — Run it. Confirm it fails for the right reason.
3. **GREEN** — Minimal fix. No cleanups in this step.
4. **VERIFY GREEN** — Run the new test AND the full suite.
5. **REFACTOR** — Optional, only after green.

See [`CLAUDE.md`](CLAUDE.md) for the full protocol and rationale.

## Development Setup

```bash
# Clone both repos side by side
git clone https://github.com/sohan-shingade/kubera.git
git clone https://github.com/sohan-shingade/flint.git

# Install
cd kubera
pip install -e .
pip install flask

# Run tests (all mocked, no network needed)
pytest tests/ -v

# Smoke test
python smoke_test.py
```

## What to Work On

Check the [RUNBOOK.md](RUNBOOK.md) Section 9 for known failure modes marked as "outstanding."

Areas that need work:
- **Template coverage** — `flint_bridge.py` formula classifier is surface-keyword based. New researcher formulas that don't match existing patterns get rejected. Each mismatch is a new template opportunity.
- **Paper Sharpe computation** — Currently a conservative proxy (`oos_sharpe * 0.9`). Real equity-curve-derived Sharpe would improve promotion accuracy.
- **Alerting** — No webhook notifications yet. Critical events (strategy crashed, paper PnL threshold, quota near limit) are dashboard-only.
- **QT and Risk agents** — Agent prompts exist but the scheduler doesn't dispatch them yet.

## Code Style

- Python 3.11+, no type stubs required
- No comments unless the WHY is non-obvious
- Prefer editing existing files over creating new ones
- No speculative abstraction
- Short imperative commit messages

## Testing

All tests use mocks. No network calls, no API keys, no DuckDB files needed.

```bash
pytest tests/ -v                           # all tests
pytest tests/test_flint_bridge.py -v       # bridge tests
pytest tests/test_scheduler.py -v          # scheduler tests
python smoke_test.py                       # end-to-end mock pipeline
```

## Pull Requests

- One logical change per PR
- Include test coverage for behavioral changes
- Reference the relevant RUNBOOK section if fixing a known failure mode
- Run `pytest tests/ -v` and `python smoke_test.py` before submitting
