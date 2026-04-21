# 06 — Open Questions

Deliberately unresolved. Listed so the operator can revisit them; in each case a default has been chosen and the question is "should we change?"

## Q1. When does `reviewer_flint` split into `qsd_flint` + `qt_flint`?

**Default:** Merged. One reviewer reads both research rigor and code quality in one session.

**Revisit when:** reviewer tokens-per-session exceed 80k consistently, or reviewer is clearly bad at one of the two axes (e.g., approves code that doesn't implement the claimed hypothesis). Metric to watch: fraction of approved strategies where the code-vs-hypothesis reviewer-reason column was populated with "looks faithful" vs actually scrutinized.

## Q2. When does Kubera add a second desk?

**Default:** Not until Flint desk has ≥ 3 live_real strategies, > 30 days each, trailing Sharpe ≥ 0.8.

**Revisit when:** the gates are met AND the operator has a concrete alpha hypothesis that requires a different platform's data. "It would be nice to have QC" is not sufficient.

## Q3. Does risk stay as a Python function or upgrade to an agent?

**Default:** Python function. All risk policies Kubera needs today are numeric.

**Revisit when:** the operator writes a risk rule that requires interpreting natural-language context (e.g., "pause if this strategy's mechanism relies on a venue that had an outage today"). Until then, arithmetic suffices.

## Q4. How does the operator handle strategy versioning?

**Default:** Strategies are immutable once filed. Updates produce a new `strategy_id` with `parent_strategy_id` pointing back. The researcher re-submits as a new signal citing the old one via `related_signals_tried`.

**Revisit when:** the operator wants to push a small fix (e.g., constant tweak) without re-running the full promotion pipeline. At that point add a "minor revision" pathway that reuses paper results for version `n-1` if the code diff is limited.

## Q5. Does Kubera support multi-operator / multi-CIO?

**Default:** Single operator. Collaborators = git collaborators.

**Revisit when:** there is actually a second operator asking. Not sooner.

## Q6. Does the scheduler stay a Python `while True` loop or migrate to a workflow engine?

**Default:** Stay `while True`. Current code is < 1500 LOC for the full tick logic.

**Revisit when:** scheduler LOC exceeds ~3000, or debugging a tick becomes consistently hard. At that scale consider Temporal or Dagster.

## Q7. Does Kubera build its own feature library or stay decentralized?

**Default:** Decentralized. Each researcher's strategy.py computes its own rolling stats.

**Revisit when:** ≥ 2 strategies in-tree compute the same feature (rolling funding z-score at 168h is the likely first candidate). At that point extract to `firm/flint/features/` with a README.

## Q8. Should promotion rules vary by strategy category?

**Default:** One rule per stage transition per desk. A single bt_to_paper threshold for all strategies.

**Revisit when:** a market-making strategy proposal is rejected by thresholds calibrated for mean-reversion (MM has higher Sharpe, higher turnover, different DD profile). At that point add `promotion_rules.strategy_category` with fallback to NULL for default.

## Q9. When does Kubera upgrade from free data to paid data?

**Default:** Free data only (Pyth, Hyperliquid public API, Flint providers).

**Revisit when:** reconciler consistently flags drift caused by data-quality issues that the free feeds can't resolve (e.g., missing ticks, pricing errors during venue outages). Measure before deciding.

## Q10. What's the capital deployment schedule?

**Default:** No live capital until Kubera has a strategy with ≥ 60 days in live_simulated at Sharpe > 1.0.

**Revisit when:** that condition is met AND the operator has allocated real capital in an account wired to the desk's venue. This is an operator decision, not an architectural one.

## Q11. How do standing live_real policies get revoked?

**Default:** `kub policy set-live-real <desk> --from <new-yaml>` overwrites. To revoke entirely, delete the file. All strategies already promoted under a revoked policy stay promoted (they're past the gate).

**Revisit when:** the operator wants to recall a specific strategy under a policy they regret. At that point, `kub strategy demote <strat_id> --to <stage>` is the tool.

## Q12. Should the CIO dashboard have a "panic kill everything" button?

**Default:** Yes, implement in B-6. The button writes `firm/HALT` AND sends kill requests for every strategy in `live_real` across all desks.

**Revisit:** this is confirmed, not open. Listed here only to note that it's not yet built.

---

## Questions the architecture deliberately does NOT ask

Not all uncertainty is worth surfacing in a design doc. These are out of scope:

- What specific alpha the research team should pursue — that's their job.
- What Sharpe is "good enough" for live_real — depends on capacity, leverage, correlation, etc. Dashboard shows the numbers; CIO decides.
- Whether to use ML models in strategies — researcher's call. If they import `torch` and the Flint AST validator rejects it, extend the whitelist. One case at a time.
- Whether to trade the operator's personal account vs a separate entity — governance question for the operator, not the architecture.
- Tax treatment — out of scope for this doc, squarely in CIO's lane.
