# Kubera v2 Design — Deep Audit Report (2026-06-10)

Five parallel audits: internal consistency, market landscape, perp-trading domain realism, overengineering, production ops. All against `KUBERA_V2_DESIGN.md` (3,409 lines), cross-checked against v1 code (`orchestrator/`, `RUNBOOK.md`) and live web research (June 2026).

**Verdict:** Architecture is sound and genuinely differentiated — no comparable system uses "LLM authors code offline / deterministic execution / statistical gauntlet / experience memory." Every documented 2025-26 market failure (Alpha Arena losses, TradeTrap, reward hacking, $47k runaway loops, Polymarket paper→live collapse) is an *in-loop-LLM* failure mode Kubera's architecture avoids. Citations verified clean. **But** the doc is a research-firm design, not a trading-operations design: the components that touch money (executor, reconciliation, fees, venue legality, signoff gate) are the least specified, while research-side defenses got over-layered through two review cycles.

---

## TIER 0 — BLOCKERS (design is wrong or illegal as written)

### B1. Venue legality: sole venue excludes US persons; doc has zero jurisdiction analysis
- Hyperliquid ToS §1.5 bars US persons; IP-geofenced; VPN use = ToS breach with assets behind the breach. Phase-2 fallbacks (Binance/OKX) equally US-restricted.
- NEW since design written: CFTC opened US perps May–June 2026 — Coinbase nano BTC/ETH perps (0% maker / 0.03% taker, 10x, 1/100-BTC granularity), Kraken/Bitnomial announced, Kalshi BTCPERP approved.
- **Fix:** Add GAP-0 "Venue & Jurisdiction" section. Decide operator jurisdiction explicitly. If US → re-target executor at Coinbase Derivatives and re-derive fees/funding/leverage/granularity downstream (capacity table flips: nano contracts ≈ $1k granularity → min viable ~$5-10k/strategy). If non-US → state it and pick compliant Phase-2 venues.

### B2. No fee schedule anywhere; cost assumptions below the taker fee alone
- Only cost number in 3,409 lines: "5bps slippage." HL base tier (account never leaves it): taker 4.5bps, maker 1.5bps, on full notional. Realistic taker round trip 19–49bps → doc's "3x cost stress" can be *below* actual 1x.
- Fee-drag math: 1 RT/day taker = ~69% notional/yr ≈ 3.5 Sharpe drag at 20% vol target. Gross Sharpe ~4.3 needed to net the 0.8 gate. Even 1 RT/week ≈ 0.5 Sharpe drag.
- Near-miss example (L1988: Sharpe 1.12 → −0.05 at 3x costs, 342% turnover) is arithmetically impossible — invented, not computed.
- **Fix:** Versioned per-venue fee table; `cost_per_fill = fee + half_spread + impact(size, depth)`; each strategy declares maker/taker and is simulated accordingly; gauntlet prints annualized cost drag next to Sharpe; recompute the example.

### B3. Billing path: code samples contradict the billing claim; pinned model retires in 5 days
- Doc claims usage bills to "Max Agent SDK credit pool" — that regime IS real (confirmed: June 15, 2026 change — Max 20x = $200/mo credit, burned at API rates, hard-stops when exhausted, non-rollover). But every code sample uses raw `anthropic.Anthropic()` Messages API = API-key billing, not the Agent SDK path.
- Doc pins `claude-sonnet-4-20250514` — deprecated, retires 2026-06-15.
- OpenClaw precedent (Apr 2026): Anthropic repriced automated usage with ~zero notice. Billing-regime change belongs in disaster recovery.
- "$155/mo" = 4-week month ($39/wk ≈ $169/mo true); paid data APIs (X stream ~$100-200/mo, Glassnode, Nansen, LunarCrush) entirely absent from cost model — sentiment layer alone could exceed total budget.
- **Fix:** Migrate samples to Claude Agent SDK with subscription auth; verify billing empirically with one metered call pre-Phase-0; repin to current aliases; enforce (not document) token-budget priority reservation since exhaustion hard-stops mid-month; add per-source cost column to sentiment tables; add billing-regime change to DR.

### B4. Human signoff gate undefined for first real money
- Doc's safety thesis (L88): "human signoff gates real capital." Ramp table: paper→micro_live (first real money) auto-promotes on 14d paper + Sharpe>0.8. Signoff appears only at full_live. Silently weakens v1's invariant.
- Compounding: 14-day paper Sharpe>0.8 is statistical noise (SE ≈ 0.27+ at n=14) — weakest gate guards first real dollar.
- **Fix:** Human signoff at paper→micro_live (matches v1 + L88), or rewrite LLM-boundary section honestly. Replace gate with Bayesian P(Sharpe>0)>0.85 or 30-45d / 30-trade minimum.

### B5. Live executor is not a designed component
- No order-state machine, no idempotent client order IDs, no partial-fill handling, no crash-during-place_order recovery, no rejection taxonomy. Order placement appears only as "CCXT, Phase 2."
- **Fix:** New section: client order IDs persisted before send; lifecycle table (intent→sent→acked→filled/cancelled); on restart resolve all `sent` orders against exchange before trading.

### B6. No position reconciliation after restart
- Nowhere does system on startup query exchange for actual positions/orders and diff vs ledger. Post-reboot, DB belief and exchange reality diverge silently; Risk Engine computes CVaR on fiction.
- **Fix:** Startup + every-5-min reconciliation: fetch exchange state → diff → mismatch = halt affected strategies + page.

### B7. LLM-generated strategy code runs unsandboxed with API keys in env
- Pre-flight executes generated code; only safety check is an LLM (Code Reviewer). No subprocess isolation, no egress control. Generated code can read `os.environ` → wallet key. Prompt-injection defenses cover prompts, not process perimeter.
- **Fix:** Separate OS user/container; no env inheritance; egress whitelist; FS read-only except scratch; AST denylist (`os`, `socket`, `subprocess`) as first layer. HL: use API wallet (agent key) that cannot withdraw; funded wallet key never on droplet.

### B8. Dashboard with real-money signoff button publicly exposed, no auth
- Spec: "direct public IP + Caddy/Let's Encrypt." Signoff page lives in it. No auth specified. Flask dev server in v1.
- **Fix:** Tailscale/WireGuard only (already specced for Pi path — extend to all deployments); production WSGI; signoff requires second factor.

---

## TIER 1 — CRITICAL CONSISTENCY DEFECTS (implementer cannot proceed)

### C1. Correlation gate: three incompatible specs
0.4 hard reject (L1182, L3058) vs 0.5 gauntlet gate (L1917, L2084) vs informational flag "not a gate" (L1959). **Fix:** one canonical rule — return-corr >0.4 vs live/paper book = hard reject; update all four sites.

### C2. Gauntlet pass criterion: three incompatible definitions
"All 9 pass" (L571, L1848) vs tiered 4 mandatory / 2-of-3 quality / 2 bonus (L1955) vs classification table. **Fix:** tiered model canonical (also the simpler one); rewrite classification table, Gate 2, calibration prompt.

### C3. Regime-robustness test requires discrete regimes the doc deleted
Test #7 "profitable ≥2/3 regimes" but Section 5 defines only continuous trend + vol_percentile (OE-6 removed buckets). Unimplementable. **Fix:** define test-only discretization (e.g., vol_percentile terciles over backtest window).

### C4. Capital ramp diagram contradicts the formula (again)
Mermaid: DD 5%→50%, halt at 15%. Formula `max(0.1, 1−dd/0.20)`: 5%→75%, halt at 20%. Audit log claims this was fixed — table was, diagram wasn't. **Fix:** redraw mermaid.

### C5. Funding cycle wrong for the venue
Doc assumes 8h settlement; HL settles **hourly**, capped 4%/hr. Data-QA outlier bound (±0.1%/hr) censors legitimate squeeze data — exactly what liquidation strategies need. Breaker in %/8h vs QA in %/hr. **Fix:** per-venue funding spec `{interval: 1h, cap: 4%/hr}`; QA bound = venue cap + z-score; normalize %/hr everywhere; backtest applies funding at actual hourly boundaries as signed cash flow into margin balance (affects liquidation distance).

### C6. Margin model: cross vs isolated never specified
HL default = cross → all strategies share collateral; one blowup cascade-liquidates the book; correlation gate's independence assumption violated at the margin layer. No liquidation-price math anywhere. **Fix:** isolated margin per position or sub-account per strategy (also fixes rate limits, below); deterministic liq-price calc; floor "distance to liq > X × 24h ATR."

### C7. HL rate limits starve small accounts
Address-based: 1 request per $1 cumulative volume, 10k initial buffer, then 1 req/10s. $1k account trading $300/day earns ~300 req/day; naive 1 cancel/replace per minute burns 2,880/day → buffer dead in <1 week → risk engine's "event-driven defensive close" believes capacity that doesn't exist. **Fix:** quota budget manager; sub-account per strategy (separate limits); reserve cancel headroom for emergencies; WS reconnect spec; market data via info endpoints / separate path.

### C8. Deadman switch: process-death only; venue-native primitive unused
HL has `scheduleCancel` (exchange-side dead man's switch: auto-cancels resting orders if heartbeat stops). Doc's flow #13 = Healthchecks.io ping only — alerts a sleeping human while leveraged positions ride unmanaged. **Fix:** 3 legs — (1) `scheduleCancel` refreshed every tick, (2) external heartbeat alert, (3) documented position policy on fire (≤micro size rides; above, watchdog flattens via reduce-only IOC with reserved API budget).

### C9. Multiple-testing correction missing from gauntlet
Firm generating 30-100 hypotheses/week IS a multiple-testing machine; per-strategy Monte Carlo + walk-forward don't correct selection across strategies (Bailey/López de Prado: "most discoveries in empirical finance are false"). This is where GP-era strategy factories died. **Fix:** add Deflated Sharpe Ratio with firm-wide cumulative trial count as N to the gauntlet — single clearest missing test.

### C10. Paper trading fill model unspecified
60s-tick fill-at-mark+5bps structurally overstates: fills at oracle price you can't get; 100% limit-fill assumption while live check itself expects only >95%; misses are disproportionately winners (adverse selection). **Fix:** market orders fill at next-tick best bid/ask from HL L2 + impact; limit fills only when book trades through; venue fee table applied. Define `live_simulated` as HL-testnet-API stage (real order placement, no capital) or delete it.

### C11. Pyth OHLCV ≠ tradeable prices
Primary price source is oracle aggregate; volume synthetic. Backtest signal price vs HL fill price basis silently absorbed by 5bps assumption. **Fix:** HL-native candles/L2 as execution-reference dataset; Pyth volume columns `backtest_excluded` (hard gate, code reviewer already cross-refs quality_notes).

---

## TIER 2 — OVERENGINEERING (cut or defer; observable re-add triggers)

Build estimate as specced: **~20-26 solo-dev weeks** (doc's Gantt says 16-17, excludes Honker/sqlite-vec integration, 10+ sentiment APIs, 27 tables, prompt infra, 21 undesigned flows). Minimal viable cut: **~5-7 weeks**.

| # | Cut | Why | Keep instead | Re-add trigger |
|---|-----|-----|--------------|----------------|
| O1 | Honker (alpha Rust ext in the ACID store) | 1-2ms wake vs 60s poll irrelevant when work unit = minutes-long LLM session + 14-day paper periods. Doc's own 10c-20 concedes polling wasn't bottleneck. Blast radius = entire ledger | v1 polling + ~150-LOC outbox pattern | Measured polling latency cost or real lost-event incident |
| O2 | 3-layer sentiment pipeline (10+ sources, FinBERT, 4 wks Phase 3) | Output is "hypothesis color," not signal. X API ~$100-200/mo unbudgeted. FinBERT doesn't fit 2GB. Creates PIT leak (flow 14) it then must patch | Fear&Greed free REST, 1 day, one line of regime context | A gauntlet-passing hypothesis that needs sentiment input |
| O3 | 7-layer look-ahead mitigation | Layers 2,4,6,7 = same idea (trust post-cutoff only) ×4. Layers 3,5 (ticker-swap, cross-model) are research projects; layer 5 needs a second model vendor, unbudgeted | Abstract-recipe prompting + paper/live-as-ground-truth (both free) + 1-line code-review check | Observed paper collapse consistent with contamination → build temporal-cliff plot first (pure SQL) |
| O4 | 10 monoculture defenses | Corr gate, factor-R², PCA, DD-sync all detect "same bet" at returns level; PCA on 5×N matrix = dressed-up correlation. Factor gate hides 1-2wk crypto factor-series build | ONE pairwise corr hard gate (0.4) + v1 theme/market rotation (already written) | >15 active strategies, or a week where >60% draw down together despite gate |
| O5 | ADWIN+Page-Hinkley+BOCPD voting + Bayesian posterior + 5-component health score | No statistical power at n≈60 daily obs on a 2-5 strategy book; posterior won't leave prior for months. ~2wks work guarding ~$50-200 loss | Rolling 30/90d Sharpe + DD-from-HWM + auto-pause on Sharpe<0 (all already specced in Risk L2) | >10 live strategies or a missed decay at meaningful size |
| O6 | sqlite-vec + embeddings + 4-signal weighted retrieval | Corpus = 50 rows day one, ~1000 after a year. Doc's own 10c-21: brute-force NumPy <10ms. At <200 lessons plain SQL retrieval suffices | `WHERE type=? AND family=? ORDER BY importance, recency LIMIT 5`; one half-life default | Citation rate flat/falling as corpus passes ~300 |
| O7 | Prompt golden-set + A/B + 20% canary | 20% of 37 sessions/wk over 48h = 1-2 sessions. Statistically meaningless | Git-tracked prompts + prompt_version column + weekly yield review | >200 sessions/week |
| O8 | CCXT multi-venue (Phase 2 "critical," 14 days) | Venue risk on $1-10k fully mitigated by "cap at lockable amount" (already specced, free) | Exposure cap + existing breakers | >$10k on venue or HL distress signals |
| O9 | 4-stage capital ramp | Micro/small/full distinguish $50 vs $500 positions; PSR-over-100-trades at $2.5k measures noise. Ramp wall-clock (3.5-7.5 mo) exceeds doc's own alpha lifetime example (~4 mo) | Two stages: paper → live (human signoff), inverse-ramp formula governs size | Capital >$25k |
| O10 | Data Agent LLM role | 2 sessions/week; operator writes ETL in 20-min interactive session | Defer role | Data requests >1/day |
| O11 | LLM lesson extraction (contrastive + causal-verification pass) | Gauntlet-failure lessons are already structured data (failed test + margin) | Deterministic templating from scorecard; hand-write deep lessons | Outcome volume exceeds template coverage |
| O12 | Trace/span parent-child hierarchy | One-shot calls = flat 3-5 span sequences | traced_agent_call wrapper + one spans table + cost tracking + alerts | Genuine multi-step nesting |

v2.0 ships **2 LLM roles** (Researcher, Code Reviewer). Modeled spend drops ~$39 → ~$32/wk.

**Throughput reality check (O9 detail):** bootstrap tier → 1.3-3.5 strategies/month reach first real dollar; idea-to-full-capital 3.5-7.5 months; correlation gate makes pass rates *fall* as book grows (SysTradeBench: LLMs produce near-identical code — convergence is worse than assumed). Funnel numbers (5-10% → 50% → 50%) have zero external validation; instrument as falsifiable hypotheses from Phase 0.

---

## TIER 3 — UNDER-ENGINEERED (glaring, cheap, must build)

1. **Deadman switch** — doc calls it "single most valuable missing alert," leaves it undesigned. 30 min work. Phase 0 day 1. Plus: alerter currently shares fate with monitored process — external heartbeat mandatory.
2. **Portfolio capital allocator** — nothing enforces Σ ≤ 100%; over-leverage bug waiting. Must be margin-aware (cross-margin collateral sharing), not just Σpct. 2-3 days.
3. **Gauntlet threshold calibration** — 0.8 OOS Sharpe admitted guess. Run gauntlet retroactively over v1 submission history during Phase 0.
4. **WAL mode + busy_timeout** — verified ABSENT in v1 (`ledger.py` sets only foreign_keys). Concurrent writers on default journal = locked-DB errors → spurious dead-letters. Connection factory enforcing WAL/busy_timeout=5000/synchronous=NORMAL + startup assertion.
5. **Hard LLM spend breaker** — existing protection alert-shaped; successful-loop bug trips nothing. `if spend_today > $X or sessions_today > N: HALT + page`. ($47k LangChain postmortem, Nov 2025.)
6. **Backups** — "RPO 1h" with daily backups = off by 24x. Litestream for ledger (RPO≈seconds, fits 2GB); naive cp of live SQLite can corrupt — `VACUUM INTO`. DuckDB weekly. Flow #3 unresolved.
7. **Schema migration mechanism** — 27 new tables, no version table, no deploy-with-open-positions procedure.
8. **Process supervision** — no restart policies, healthchecks, graceful drain (refuse shutdown while order in `sent` state).
9. **OOM math** — steady state 1.0-1.3GB fits 2GB; backtest (DuckDB defaults to ~80% system RAM) + FinBERT batch = OOM-when-not-if. Required: DuckDB `memory_limit='512MB'`, backtest concurrency 1, FinBERT→Haiku-only, swapfile, CPU-only torch.
10. **Sentiment-text injection surface** — adversarial-headline research (arXiv 2601.13082) shows text streams flip LLM decisions; prompt-injection section covers tool outputs, not ingested tweets. (Moot if O2 deferred.)

---

## TIER 4 — CONSISTENCY/SPEC DEFECTS (fix in doc pass)

Schema/data-model:
- Provenance columns ("on every write") in zero CREATE TABLEs; `conflicts` table used, never defined, absent from migration list
- `system_metrics` weekly PK can't store daily spend the alerting needs
- `gauntlet_results` PK=strategy_id forbids re-runs (golden set, recalibration)
- `signals.idempotency_key` column never migrated; run_id vs idempotency key = same SHA256, two names
- Table count wrong (27 claimed; lessons_vec double-counted, forbidden_vec + conflicts missing)
- `data_catalog` ALTER precedes CREATE that omits the column; table doesn't exist in v1
- `sentiment_signals` mutable z-score recompute makes PIT storage impossible (schema actively prevents flow-14's own fix)
- `raw_sentiment_text` no retention → unbounded growth on 25GB disk
- `min_capital_usd` not in required schema fields though deferral logic keys on it; `regime_at_submission` should be server-stamped, not LLM-supplied
- `lessons.half_life_days DEFAULT 90` matches no defined lesson type

Tool tables:
- Researcher required to run `prelim_backtest` + bridge check but has no backtest tool
- `request_data`, `read_sentiment` defined but missing from canonical least-privilege table
- Data Agent told to "run the script" with no execution tool
- Analyst investigates `_honker_dead` with no read tool

State machine:
- `deferred` is dead-end (prose says re-eligible later)
- No `paused` state though Risk Engine auto-pauses
- No demotion edges; small-live demotion (DD 10% from entry) vs inverse ramp (DD 10% → 50%) overlap with no precedence, different HWM baselines

Numbers:
- Visibility timeout 300s vs 30-min v1 sessions → guaranteed duplicate dispatch (LLM spend duplicated even if write deduped). Set >45min or heartbeat lease
- Code-review pass rate: 80% one place, ~90% another
- Analyst: Sonnet/$1 in cost model, Opus/10%-reserved elsewhere
- AST complexity "< threshold" — number never given (researcher prompt would inject the word "threshold")
- CVaR "alert if > threshold" — no number
- USDC depeg breaker missing from breaker table (violates own "every breaker has recovery conditions" invariant)
- Real-time risk: "event-driven (every fill+price)" requires a WS listener that exists in no component table or phase
- Whale Alert: WS in source table, 1-min cron in scheduler
- Breaker resume: fixed 15-min pause vs exponential backoff, 3 lines apart
- Weighted round-robin weight-update rule unspecified (MAB removed, replacement never defined)
- GAP-4 means two different things; GAP-1..20 / OE-1..8 lists never enumerated → add appendix
- FinMem claim self-contradicts (L277 vs L2297)
- Phase plan omits its own CRITICALs: SDK migration, Code Reviewer, observability, retrieval, capital allocator, deadman never scheduled in any phase
- v1 attribution errors: quota is 50 not 10; v1 had no gauntlet (rejection was QSD+validation)
- Pre-flight "fix in same session" vs "one-shot call" — reconcile: pre-flight runs inside submit tool, returns structured failure, bounded 2 resubmits
- Mode-level niche assignment incompatible with what modes B/C do — assign per dispatch
- Position sizing: rebalance deltas on $500 book = $5-10, below HL $10 min order → vol drifts from target, paper-live check fails for non-strategy reasons. Min viable ≈ $1.5-2.5k/strategy on HL. Round-to-executable + drift-triggered rebalance
- Universe survivorship: no PIT listings table; HL has no historical liquidations endpoint (doc's flagship data-request example unfulfillable as hinted — forward WS collection or Coinglass)

---

## UNDESIGNED FLOWS — RANKED (21 known + 11 new)

**Tier 1 (before any launch):** #1 dispatch trigger, #20 Honker decision (→ polling+outbox), #13 deadman (→ 3-leg version), #2 Flint health (known v1 hang, RUNBOOK §9.1), #19 retry bounds, #3 DuckDB backup.

**Tier 2 (before first real dollar):** #11 capital allocator, #16 breaker composition (venue down + "close positions" = undefined), #4 concentration race, #15 UTC+NTP, #8 operator override from phone, #12 live_simulated definition, #17 zero-strategies floor.

**Tier 3 (phase-gated):** #5 FinBERT (→ Haiku-only), #6, #7, #9, #10, #14 sentiment PIT, #18 calibration, #21 sqlite-vec (→ brute force).

**New flows the list missed (#22-32):** position/order reconciliation (B6), executor order-state machine (B5), schema migrations + deploy-with-positions, code sandboxing (B7), dashboard auth (B8), disk retention, process supervision, hard spend kill switch + billing verification, alert-channel failure handling, embedding provider (+key/cost/outage — 1536 dims implies OpenAI = unbudgeted second vendor), secrets runtime design (withdrawal-disabled API wallet, rotation, SSH hardening).

---

## WHAT THE DOC GETS RIGHT (external validation)

- Architecture independently converges with Anthropic's own long-running-agent guidance (stateless sessions + external state)
- All spot-checked citations real; FactorMiner 3x yield = real ablation (60% vs 20%)
- Ack-inside-transaction queue layer is genuinely strong
- Cost-sensitivity testing, funding-bleed monitor, CVaR>VaR, USDC monitor, honest paper-live-gap section, meta-look-ahead treatment current with literature
- 21 self-flagged gaps = unusual honesty; audit's message: the 11 it didn't find cluster exactly where the money is
- Top funds (Bridgewater AIA, Balyasny) all keep human veto on AI trades — validates Gate 5
- No public evidence anywhere of live-profitable LLM-generated strategies as of June 2026 — Kubera attempts something with zero existence proof; "Cold Start Reality" honesty is appropriate, funnel numbers are hypotheses to instrument

---

## RECOMMENDED PRE-LAUNCH GATE (minimum before micro-live)

B1 venue decision · B2 fee model · B3 billing verified · B4 signoff at first real dollar · B5 idempotent order layer · B6 reconciliation · B7 keys out of strategy env + egress firewall · B8 dashboard behind Tailscale · C5 hourly funding · C6 isolated margin/sub-accounts · C8 scheduleCancel deadman · WAL enforced · hard spend breaker · flows #11/#16/#8.
