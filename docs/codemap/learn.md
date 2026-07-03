# codemap: learn/
generated from eed35fe by scripts/codemap.py — regen after merges; if HEAD has moved far past this hash, regenerate before trusting.

## learn/__init__.py
> Kubera v2 Phase 2 learn module (lesson extraction/decay/retrieval, §6).

## learn/analyst.py
> Analyst (learn mode): extract structured lessons from an outcome (§6, E10).
imports: learn, orchestrator.agent_runtime
- `def _resolve_prompt_version(conn) -> str`
- `def _load_system_prompt(conn) -> str`
- `def _build_user_message(outcome) -> str` — Render the per-outcome user message (deterministic; no LLM).
- `def _store_candidates(conn, outcome, candidates) -> None`
- `def extract_lessons(conn, outcome, *, model=None) -> dict` — Extract + store structured lessons from one outcome (the §6 loop).

## learn/lessons.py
> Lesson store, temporal decay, and K=5 x 3-layer retrieval (§6, E10).
- `def _now_iso() -> str`
- `def _parse_iso(ts) -> datetime`
- `def temporal_score(half_life_days, last_validated, now=None) -> float` — ``exp(-ln2 * days_since(last_validated) / half_life_days)``.
- `def insert_lesson(conn, *, lesson_type, title, observation, hypothesis, prescription, conditions, source_type, source_ids, importance=DEFAULT_IMPORTANCE, confidence=0.5, failure_margin=None, causal_verified=False, created_at=None, last_validated=None) -> str` — Insert a lesson; ``half_life_days`` is derived FROM ``lesson_type``.
- `def adjust_importance(conn, lesson_id, delta) -> None` — Up/down-vote a lesson's importance (§6 Quality Scoring).
- `def purge_dead_lessons(conn) -> int` — Delete lessons at ``importance <= 0`` (§6 purge). Returns count removed.
- `def _row_to_dict(row, score) -> dict[str, Any]`
- `def get_lessons_for_prompt(conn, now=None) -> dict[str, list[dict]]` — K=5 x 3-layer retrieval, ranked ``importance DESC, temporal_score DESC``.
- `def _direction_description(outcome) -> str`
- `def populate_forbidden_directions(conn, outcome) -> Optional[str]` — Seed/upvote a forbidden direction from a GARBAGE gauntlet outcome (§3b Fix 7).
- `def record_outcome(conn, *, strategy_id, outcome_stage, hypothesis=None, strategy_family=None, metrics=None, failure_reasons=None, market_regime=None, created_at=None) -> str` — Insert a ``strategy_outcomes`` row. Returns the ``outcome_id``.
- `def mark_outcome_extracted(conn, outcome_id) -> None`
