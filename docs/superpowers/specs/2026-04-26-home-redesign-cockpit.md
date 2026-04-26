# Home Redesign — Cockpit + Pipeline Spine

**Date**: 2026-04-26
**Status**: approved (text), ready for implementation plan
**Audience hypothesis**: industry quant professionals seeing the system for the
first time. They should grasp "autonomous multi-agent firm" in 5 seconds and
recognize specific impressive details inside 30 seconds.

## Goal

Replace the current 11-panel stacked home page with a hero-first, pipeline-spined
cockpit that telegraphs **the firm acting** as the headline. Equity numbers are
supporting context only — this is a POC, fake capital, but live capital will
exist eventually at small scale. Bloomberg-esque density and familiarity throughout.

## Non-goals

- Replace the entire dashboard — only `/` is in scope. `/paper`, `/live`,
  `/agents`, `/log`, `/explainer`, `/kiosk` keep their current shapes (a few
  cross-page cleanups will fall out, called out per zone below).
- Make the dashboard mobile-friendly. The cockpit is desktop-first; minimum
  comfortable width is ~1280px.
- Add real auth or multi-user. Single-operator assumption persists.
- Replace existing themes (A phosphor / B ASCII chrome / C CRT artifacts).
  All new zones inherit those.

## Architecture

A single-page cockpit composed top-to-bottom of four primary zones plus a
strip header. Each zone is a fragment-rendered htmx partial so the existing
poll + WebSocket-poke pattern works unchanged. Order is fixed (no drag-and-drop):
the operator's eye sweep is part of the design. Buttons hit the existing
`/api/command` endpoint — no new backend surfaces beyond the per-zone partials.

```
┌── STATUS STRIP ─────────────────── (existing, kept) ───────────────────┐
│  paper · live cap · sess/hr · pending · halt · clock                   │
└────────────────────────────────────────────────────────────────────────┘

┌── HERO ────────────────────────────────────────────────────────────────┐
│  FIRM ▸ AUTONOMOUS    CYCLE ▸ <state>           <utc clock>            │
│                                                                        │
│  paper book   $X    ▲ pct       signals 24h   N                        │
│  live capital $X    n strats    strategies     N                       │
│  tokens 24h   N · $cost         pending signoff N                      │
│                                                                        │
│  [ FORCE TICK ]   [ HALT ]   [ SIGNOFF QUEUE → ]                       │
└────────────────────────────────────────────────────────────────────────┘

┌── PIPELINE SPINE ──────────────────────────────────────────────────────┐
│  SUBMIT → REVIEW → APPROVED → BACKTESTED → PAPER → LIVE_SIM → SIGNOFF  │
│    n       n         n            n         n         n         n     │
│  last: <signal_id>· <action> · <hh:mm:ss>                              │
└────────────────────────────────────────────────────────────────────────┘

┌── NOW PLAYING ──────────────┐ ┌── AGENTS · LIVE ────────────────────┐
│  ● <session info>            │ │  ▣ researcher_so      <state> <t>   │
│                              │ │  ▣ researcher_alice   <state> <t>   │
│  last activity:              │ │  ▣ qsd_so             <state> <t>   │
│  <ts>  <actor>  ▸  <action>  │ │  ▣ tech_so            <state> <t>   │
│                              │ │  ▣ qt_so              <state> <t>   │
└──────────────────────────────┘ └─────────────────────────────────────┘

┌── TRADING BOOK ────────────────────────────────────────────────────────┐
│  PAPER  active n · equity $X · pnl ▲▼ $X pct · best $X <strat_id>      │
│  ──────────────────────────────────────────────────────────────────    │
│  [paper strategy table — n rows, click → drawer w/ replay]             │
│                                                                        │
│  LIVE   active n · equity $X · pnl ▲▼ $X pct                           │
│  ──────────────────────────────────────────────────────────────────    │
│  [live row(s), or "— no live capital deployed —"]                      │
└────────────────────────────────────────────────────────────────────────┘

┌── SIGNALS · ALL ─────────────┐ ┌── STRATEGIES · ALL ─────────────────┐
│  full signal history          │ │  full strategy history              │
│  filterable by status         │ │  filterable by stage                │
│  click → drawer               │ │  click → drawer                     │
└──────────────────────────────┘ └─────────────────────────────────────┘

┌── RECENT ACTIVITY ──────────┐ ┌── REJECTIONS · LAST 12 ─────────────┐
│  <last 15 transitions>       │ │  category   count                   │
└──────────────────────────────┘ └─────────────────────────────────────┘

┌── FIRM COST LEDGER ────────────────────────────────────────────────────┐
│  today / week / inception · spend per accepted signal · spend per strat│
└────────────────────────────────────────────────────────────────────────┘
```

## Zones

### STATUS STRIP — kept

No changes. Existing partial (`status_strip`) renders unchanged. It is the
Bloomberg-equivalent header — paper equity, live cap, sess/hr, pending,
halt, clock. Already loads via htmx `hx-trigger="every 5s"`.

### HERO — new

A two-row flex band. Left: **FIRM ▸ AUTONOMOUS** (always) and **CYCLE ▸ <state>**.
The cycle state is derived from current activity:

- `IDLE` — no sessions in flight, all queues empty
- `RESEARCHING` — at least one researcher session in flight
- `REVIEWING` — qsd or reviewer session in flight, no researcher
- `IMPLEMENTING` — tech session in flight
- `TRADING` — at least one paper or live session ticking and produced a
  fill in the last 60 seconds
- `AWAITING SIGNOFF` — pending signoff > 0 (overrides everything except
  HALTED)
- `HALTED` — `firm/HALT` exists (overrides all others)

Right: a UTC clock identical to the status-strip clock, repeated here so
the hero is self-contained. Below, three two-column rows of label-value pairs.
Final row is the action bar with the three buttons.

Buttons:

- `FORCE TICK` — POST `/api/command` with `command=tick`. Disabled and dimmed
  during HALTED. Bound to `f` keybinding.
- `HALT` / `RESUME` — toggles based on file presence. POST `/api/command`
  with `command=halt` or `command=resume`. The button label reflects the
  next action it will perform. Bound to `h`.
- `SIGNOFF QUEUE →` — only renders when pending > 0; styled with the
  pending-tone (phosphor-hi text-shadow). Routes to `/kiosk`. Bound to `s`.

Live capital line shows the dollar figure plus strategy count when > 0
(e.g., `$2,500 · 1 strat`); shows `— idle (POC)` when zero. The "(POC)"
parenthetical disappears once any live_real position exists.

Tokens 24h is computed from `sessions.tokens_used` over the last 24 hours
plus a rough cost estimate at $0.000003 per token (Sonnet 4.5 input rate
order of magnitude — exact numbers can be tuned in a const, this is a
"feel" metric not a finance figure).

### PIPELINE SPINE — promoted from a panel to the spine of the page

A single horizontal strip rendering each promotion stage as a slot. Above
each slot label, the count. Click any stage → drawer opens with the list
of items currently in that stage (re-uses existing `home_strategies?stage=`
query). The strip displays a third row: `last: <id> · <action> · <ts>`
sourced from the most recent transition, with the action color-coded —
phosphor-hi for promotion, phosphor-lo for rejection.

The arrows between stages animate on `flint-ws-poke` events (the existing
WebSocket overlay), giving the spine a subtle pulse when the firm acts.
This is the single most-demoable visual element.

Stages and their counts:

```
SUBMIT → REVIEW → APPROVED → BACKTESTED → PAPER → LIVE_SIM → SIGNOFF → LIVE_REAL
```

`SUBMIT` = `signals.status='submitted'`; `REVIEW` = `under_review`;
`APPROVED` = `approved`; rest are `strategies.stage` values. Final stage
`LIVE_REAL` is rendered with phosphor-hi + bloom regardless of count, to
flag where the human is in the loop.

### NOW PLAYING + AGENTS · LIVE — side-by-side

Two compact zones, ~50/50 width.

**NOW PLAYING** shows the most recent in-flight session (if any), or the
last completed session if none in flight. Format:

```
● researcher_alice  ·  sid 23  ·  elapsed 0:14:32
  hyp: BTC funding mean reversion 2-sigma
  last log line: "compute_correlation_to_paper_book: ..."
```

When idle, it falls back to a "last activity" timestamp + actor + target.
The `●` is phosphor-hi pulsing when active, phosphor-lo when idle.

**AGENTS · LIVE** is a 5-row block (one per registered agent), each row
showing the agent id, role, current state (`idle`/`active`/`in flight`),
and time-in-state. Existing `agent_diagram` partial already has most of
this — the redesign trims it to a vertical list with no graph layout.
The current `AGENTS · LIVE TOPOLOGY` panel is removed; the visual graph
moves to `/agents` only. The `AGENTS · ROSTER` and `AGENT HEARTBEAT`
panels are also retired (this strip subsumes them).

### TRADING BOOK — paper + live in one zone

A single panel with two sub-sections, separated by a horizontal rule.

**PAPER** sub-section: header line with active count, total equity,
total PnL with sign-glyph + percent, and best-performing strategy.
Below the header, the existing `paper_strategies.html` table is reused
verbatim (already rich, already row-clickable to drawer).

**LIVE** sub-section: same shape, scaled down. When 0 live strategies,
renders `— no live capital deployed —` as a single muted line. When > 0,
renders one row per live strategy with the same columns. **The user
explicitly noted live capital will exist eventually but small** — the
sub-section ALWAYS renders (never hidden), and the table accommodates
1-3 rows comfortably without growing the panel out of proportion.

The current `PAPER · BOOK SUMMARY` and `LIVE · REAL CAPITAL` panels are
both retired.

### SIGNALS · ALL + STRATEGIES · ALL — side-by-side history

A two-column row holding the full history of both entity types, scrollable
within the panel without growing the page. Per operator request: this
block restores the "everything that's ever happened" view that the
PIPELINE SPINE only shows as counts.

**SIGNALS · ALL** (left) — every row in the `signals` table, newest first.
Columns: id · researcher · status · created · last action ts. A status
chip set at the top (`all · submitted · under_review · approved · rejected ·
in_implementation · live · archived`) filters the table without reloading
the page (htmx with hx-get and hx-target). Rows are click-to-drawer via
the existing `/partials/signal/<id>` route. The panel max-height caps at
~22rem with internal scroll so it doesn't dominate the page when the
ledger grows.

**STRATEGIES · ALL** (right) — every row in the `strategies` table,
newest stage-entered first. Columns: id · strategy_name · stage · OOS
Sharpe · paper PnL · days. A stage chip set filters by stage (re-uses
the `_HOME_STAGES` list and `home_strategies?stage=` route already in
place). PnL column uses the same Flint-overlay pattern from the
2026-04-26 home_strategies fix, so live PnL is current — not the stale
ledger column. Same max-height cap + internal scroll.

Both tables use the existing macros (`m.table_header`, `m.stage_pill`)
so they inherit Theme A/B styling automatically. No new CSS class
beyond a single `.history-panel` for the max-height + overflow.

This block sits **between TRADING BOOK and RECENT ACTIVITY** — read
flow: "what's live now" → "everything ever" → "recent moves" → "cost".

### RECENT ACTIVITY + REJECTIONS — side-by-side

**RECENT ACTIVITY** — the last 15 transitions (existing `audit_recent`
helper). Format: `<hh:mm>  <actor>  ▸  <to_status>  <entity_id>`.
Replaces the `LIVE TICKER` and `AUDIT · LAST 15` panels (they overlap
heavily today; merging is a clean reduction).

**REJECTIONS · LAST 12** — same shape as today's `home_rejections`.
Compact, category + count rollup at top, then a tail of recent
rejection rows. Click a row → drawer for the rejected signal.

### FIRM COST LEDGER — new

The novel zone. A 3×2 stat grid:

```
today        427K tokens  $0.62        spend / accepted signal   $1.85
week       2,100K tokens  $3.05        spend / promoted strat    $7.42
inception 18.4M tokens   $26.74
```

Source: `sessions.tokens_used` aggregated by time window. Cost = tokens ×
$0.000003. Per-acceptance / per-promotion is total / count where count
is `signals where status in (approved, in_implementation, archived from-live, ...)`
or `strategies where stage in (paper_trading, live_simulated, ...)`
respectively.

This zone is the most uniquely-demoable element — "the firm pays for its
own thinking" lands harder than any equity figure for a technical viewer.
No actions, just numbers.

## Buttons / actions inventory

| Where | Label | Backend | Keybinding | Visibility |
|---|---|---|---|---|
| Hero | `FORCE TICK` | POST /api/command `tick` | `f` | always; disabled when HALTED |
| Hero | `HALT` / `RESUME` | POST /api/command `halt`/`resume` | `h` | label flips by file presence |
| Hero | `SIGNOFF QUEUE →` | route to `/kiosk` | `s` | only when pending > 0 |
| Pipeline stage slot | (none — click opens drawer) | reuses `home_strategies?stage=` | — | always |
| Trading-book row | (none — click opens drawer) | existing `/partials/strategy/<id>` | — | always |
| Trading-book row hover | `OPEN REPLAY ↗` | external link to flint `/replay/<paper_session_id>` | — | only paper rows |
| Recent activity row | (none — click opens drawer) | existing `/partials/strategy/<id>` or `/partials/signal/<id>` | — | always |

All new buttons inherit the existing button styling (no new CSS class
beyond `.cockpit-btn` for layout). Keybindings register via the existing
`keyboard-nav.js` module.

## Data flow & polling

Each zone is a partial reachable at `/partials/cockpit/<zone>`. The
`/` route renders the full layout once with embedded fragments; htmx
polls each fragment on its own interval:

- HERO every 5s (cycle state can change quickly)
- PIPELINE every 5s
- NOW PLAYING every 3s (the showpiece)
- AGENTS · LIVE every 5s
- TRADING BOOK every 10s (slow-moving)
- RECENT ACTIVITY every 5s
- REJECTIONS every 15s
- FIRM COST LEDGER every 30s

The existing `flint-ws-poke` event triggers a refresh on PIPELINE,
TRADING BOOK, and NOW PLAYING regardless of poll interval (already
wired in `paper-ws.js`).

## What's removed from `/`

| Old panel | Where the data lives now |
|---|---|
| AGENTS · LIVE TOPOLOGY | retired from `/`; the diagram view stays at `/agents` |
| AGENT HEARTBEAT (4-up grid) | folded into AGENTS · LIVE |
| AGENTS · ROSTER | folded into AGENTS · LIVE |
| LIVE TICKER (4-up grid) | folded into RECENT ACTIVITY |
| VITALS (4-up grid) | hero subsumes the numbers |
| SESSIONS IN FLIGHT (4-up grid) | folded into NOW PLAYING + AGENTS · LIVE |
| SIGNALS table | retained as the left column of the new SIGNALS · ALL + STRATEGIES · ALL block (filterable history) |
| STRATEGIES table | retained as the right column of the new SIGNALS · ALL + STRATEGIES · ALL block (filterable history) |
| PROMOTION PIPELINE (panel) | promoted to PIPELINE SPINE zone |
| PAPER · BOOK SUMMARY | folded into TRADING BOOK |
| LIVE · REAL CAPITAL | folded into TRADING BOOK as sub-section |
| AUDIT · LAST 15 | folded into RECENT ACTIVITY |

Net: 11 panels → 8 zones. No data loss; details still reachable in one
click via the drawer.

## Bloomberg-esque familiarity preserved

- Top status strip stays
- Numeric keyboard shortcuts (1-9 for nav) stay; new `f`/`h`/`s` for
  hero buttons
- Tracked-uppercase labels, tabular numerics, monospace throughout
  (Theme A/B/C inheritance)
- ASCII corners / `│` separators on every panel (Theme B)
- Status color-coding via phosphor brightness (Theme A): brightness
  ladder = state, hue is constant
- Box-drawing rules under tabular headers (Theme B)
- Function-key style call to action: hero buttons get keybinds

## Risks & mitigations

- **Pipeline drawer query reuses `home_strategies?stage=` which ignores
  the SUBMIT/REVIEW/APPROVED stages** (those are signals, not strategies).
  Mitigation: extend the partial to accept either a strategy stage or a
  signal status, dispatch by which one matches.
- **Cycle state derivation could thrash** between IDLE and RESEARCHING
  during sub-second-long mock tasks. Mitigation: sticky window — once
  state changes, hold for at least 3s before flipping back.
- **Force tick spam.** Without rate-limit, an audience member could mash
  the button. Mitigation: 5-second client-side debounce + button text
  flips to `TICKING…` while a tick is in flight.
- **Cost ledger token rate is approximate.** Mitigation: render the
  number with a `~` prefix and the rate constant clearly defined in
  one place so it's tuneable without code spelunking.

## Implementation order (rough; full plan in writing-plans pass)

1. **Hero band + cycle-state derivation** — foundation; everything else
   reads from the helpers it introduces.
2. **Pipeline spine** — the demo centerpiece.
3. **Trading book consolidation** (paper + live in one panel).
4. **NOW PLAYING + AGENTS · LIVE strip** (simultaneously; same domain).
5. **SIGNALS · ALL + STRATEGIES · ALL history block** (filterable, scrollable).
6. **Recent activity + rejections side-by-side**.
7. **Firm cost ledger**.
8. **Button wiring + keybindings**.
9. **Removal pass** — delete retired partials + their CSS.

Each step is its own bug-loop (RED test pinning the rendered HTML
contains the expected zone signature, GREEN implementation, no over-build
beyond the spec).

## Out of scope (call-outs from earlier discussion)

- Full pipeline-as-spine (Direction B) — we use the spine element only,
  not the entire page reflow.
- Per-strategy Sharpe panel (flint v1.5.3 `SharedPortfolioResult`) — not
  needed for current single-strategy paper sessions.
- Real-money live trading wiring — separate spec when capital deploys.
- Mobile / responsive — explicit non-goal.
