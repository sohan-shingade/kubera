"""Bug-loop: agent prompts must cite flint's authoritative docs.

Discovered 2026-04-25: kubera/.claude/agents/{researcher,reviewer}_flint.md
inline-paraphrase content (Strategy class shape, allowed imports, data
provider list, safety rails) that flint owns canonically in docs/guides/
and docs/validation/. Without explicit cross-references, the prompts
drift from flint's source of truth as flint evolves.

Invariant: each agent prompt names the authoritative flint doc path so
agents reading the prompt know where to verify current rules. Maintainers
who edit the prompt are reminded that flint owns the rule.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESEARCHER = ROOT / ".claude" / "agents" / "researcher_flint.md"
REVIEWER = ROOT / ".claude" / "agents" / "reviewer_flint.md"


def test_researcher_prompt_cites_strategy_authoring_doc():
    text = RESEARCHER.read_text()
    assert "docs/guides/strategy-authoring.md" in text, \
        "researcher_flint.md must cite flint's docs/guides/strategy-authoring.md"


def test_researcher_prompt_cites_data_providers_doc():
    text = RESEARCHER.read_text()
    assert "docs/guides/data-providers.md" in text, \
        "researcher_flint.md must cite flint's docs/guides/data-providers.md"


def test_reviewer_prompt_cites_safety_rails_doc():
    text = REVIEWER.read_text()
    assert "docs/validation/safety-rails.md" in text, \
        "reviewer_flint.md must cite flint's docs/validation/safety-rails.md"


def test_reviewer_prompt_cites_strategy_authoring_doc():
    text = REVIEWER.read_text()
    assert "docs/guides/strategy-authoring.md" in text, \
        "reviewer_flint.md must cite flint's docs/guides/strategy-authoring.md"
