# Kubera dashboard rebuild — design spec

- **Date:** 2026-04-24
- **Scope:** Full replacement of `kubera/orchestrator/dashboard.py` plus a new kiosk/demo surface.
- **Design context:** `/Users/sohan/Documents/kubera_dev/.impeccable.md` (CRT / retro-terminal aesthetic; cinematic at rest, cockpit under load).
- **Status:** Draft for user review.

## 1. Summary

Replace the current 1967-line Flask single-file dashboard with a multi-page operator UI and a standalone kiosk surface. Keep the existing ledger, existing domain endpoints, and existing scheduler; rebuild only the presentation layer. Deliver it in three phases (functional parity → signature interactions → cinematic polish) so Phase 1 is a full drop-in replacement and later phases layer on without churning the IA.

Operators use Kubera to run an autonomous multi-agent quant firm. The current dashboard is a conventional dark-admin UI that works but does not match the ambition of the product. The rebuild treats the dashboard as an instrument panel: dense and legible when decisions are firing, atmospheric and cinematic when the firm is quiet, and demo-able on a second monitor without narration.

## 2. Goals & non-goals

**Goals**

- Feature parity with today's dashboard on Phase 1 — nothing the operator relies on disappears.
- A visual identity that reads unmistakably as Kubera: ASCII-chrome panels, amber + phosphor palette, JetBrains Mono, scanlines, reactive ambient motion.
- Real-time UI that reflects ledger state within ~1s of a write, via server-sent events.
- Support for `live_real` strategies (real capital) as a first-class surface, not an afterthought.
- A kiosk mode suitable for a spare monitor: zero chrome, auto-rotating focus, interrupts on high-weight events.
- An explainer surface that teaches how the firm works — both static and as a scripted story-mode replay.
- Keep Kubera's zero-Node-toolchain posture. No npm. No build step. Static assets served directly.

**Non-goals**

- No multi-user / multi-tenant features. Kubera is a single-operator local tool.
- No cloud sync, no remote auth, no mobile layout. Desktop operator console.
- No changes to `ledger.py`, `scheduler.py`, `validators.py`, or agent-invocation logic beyond a small pub/sub notifier described in §7.
- No replacement of existing CLI (`kub`) workflows. Dashboard is view + command palette, not a CLI.
- No changes to `flint/` — that is a separate product in this workspace.

## 3. Users

**Primary user** — a single operator running Kubera. They watch Researcher, QSD, Tech, and QT agents cycle strategies through the pipeline `submitted → approved → backtested → paper_trading → live_simulated → live_pending_signoff → live_real`. Only the last transition requires their signoff. They want to stay in calm control: notice anomalies fast, ignore routine ticks, and trust the firm is behaving.

**Secondary user** — an audience watching over the operator's shoulder. The dashboard doubles as a demo artifact; a stranger should be able to follow what the agents are doing without narration.

## 4. Architecture

**Stack**

- **Server:** Flask + Jinja2. Existing `orchestrator/ledger.py` and `orchestrator/__init__.py` remain the data source. Existing domain endpoints (`human_approve_live`, `kill_session`, `force_tick`, etc.) are preserved.
- **Client:** htmx for partial updates. Vanilla JavaScript ES modules for interactive logic (command palette, kiosk rotation, sound, reactive ASCII, story mode). `<canvas>` for ambient motion. Chart.js kept only for equity curves.
- **Real-time:** new `GET /stream/events` SSE endpoint driven by an in-process ledger pub/sub notifier (§7).
- **No build step.** Static assets in `kubera/orchestrator/static/`. Fonts (JetBrains Mono + Playfair Display italic) self-hosted as woff2 subsets.

**File layout**

```
kubera/orchestrator/
  dashboard.py                    # new app (replaces the single-file version)
  dashboard_legacy.py             # current file, kept only during Phase 1 development
  routes/                         # route modules, one per page
    __init__.py
    home.py
    strategies.py
    paper.py
    live.py
    agents.py
    log.py
    explainer.py
    kiosk.py
    signoff.py
    command.py
    stream.py                     # SSE
    partials.py                   # htmx fragments
  events.py                       # ledger pub/sub
  templates/
    base.html
    macros.html                   # panel(), stat(), stage_pill(), ticker_row(), etc.
    home.html
    strategies.html
    ...
    partials/                     # htmx-swapped fragments
    explainer/story.html
  static/
    css/
      tokens.css
      typography.css
      panel.css
      components.css
      pages/*.css
    js/
      event-bus.js
      command-palette.js
      kiosk-rotator.js
      ember-emitter.js
      story-mode.js
      sound.js
      a11y.js
    fonts/
      jetbrains-mono-*.woff2
      playfair-display-italic.woff2
    explainer/story.json
tests/
  dashboard/
    test_macros.py                # Jinja golden files
    test_partials.py
    test_stream_events.py
    test_command_endpoint.py
    test_signoff_ritual.py
    js/                           # node --test suite
      event-bus.test.js
      command-palette.test.js
      kiosk-rotator.test.js
      ember-emitter.test.js
      story-mode.test.js
    e2e/                          # playwright
      home.spec.js
      kiosk.spec.js
      signoff.spec.js
      reduced-motion.spec.js
    snapshots/                    # visual regression baselines
```

**New URL routes**

```
GET  /                         HOME
GET  /strategies               STRATEGIES + signals
GET  /paper                    PAPER (paper_trading + live_simulated)
GET  /live                     LIVE (live_real book; empty-state when unpopulated)
GET  /agents                   AGENTS roster
GET  /log                      LOG audit trail
GET  /explainer                EXPLAINER (static + story mode)
GET  /kiosk                    KIOSK fullscreen
GET  /signoff/<strategy_id>    signoff ritual page
POST /api/command              command palette actions
GET  /stream/events            SSE
GET  /partials/<name>          htmx fragments
```

Existing `/api/*` endpoints are preserved for compatibility and for any external tooling that already depends on them.

## 5. Information architecture

Top nav across all operational pages, fixed at top of viewport, 7 items + off-nav KIOSK launcher in header-right:

```
KUBERA   HOME · STRAT · PAPER · LIVE · AGENTS · LOG · EXPLAIN      ⎚ KIOSK   12:47:03 UTC
```

Keyboard 1–7 navigate; `k` toggles kiosk; `:` opens command palette; `esc` dismisses overlays; `g h` vim-style HOME; `/` focus search on the current page's primary table.

### HOME (`/`)

Hero page. Panels top-to-bottom:

1. **Promotion pipeline** — horizontal ASCII flow of 7 stages with counts, arrows, color-coded pills. `live_real` column gets phosphor treatment when populated.
2. **Live ticker** (left) — SSE-fed list of the last ~20 transitions with typewriter reveal on new rows. Tones: phosphor for approvals/promotions, loss for rejects/kills, amber neutral.
3. **Vitals** (right) — small stats column: `sessions/hr`, `paper equity`, `live capital` (muted when empty), `pending signoff`, `HALT state`. Layout is stable whether `live_real` is populated or not.
4. **Agent heartbeat** — one-line row of agents with status dots (● active, ○ idle, pulsing amber for in-flight).
5. **Sessions in flight** — active sessions with progress bars (`▁▂▃▄▅▆▇█` block style), elapsed time, current action.

Footer Playfair italic tagline — e.g. "sixty-two sessions today" — fades in during `.idle` body state.

### STRATEGIES (`/strategies`)

- Signals table (submitted, under_review, approved, rejected) — default top.
- Strategies table with stage filter chips (all stages + live/paper subsets).
- Rejection breakdown panel (right sidebar) — QSD rejection categories, counts, click to filter strategies.
- Row click on either table → slide-over drawer with full detail: equity curve (Chart.js in C-voice, clean hairline axes), stage-transition history, QSD reasoning, original signal Python code.

### PAPER (`/paper`)

- Paper portfolio hero — active strategies, total equity, total PnL, PnL %.
- Strategies in `paper_trading` and `live_simulated` table — name, market, initial, equity, PnL $, PnL %, trades, positions, WF Sharpe, status, days.
- Killed paper sessions table — killed-at, name, strategy id, market, trades, final PnL, reason, by.
- Paper PnL aggregate chart.
- `flint serve` health pill in the hero (current dashboard already has this; preserve it).

### LIVE (`/live`)

Always present in nav.

- **Unpopulated state:** hero empty state with the promotion funnel illustrated in ASCII, the current thresholds (OOS Sharpe, paper Sharpe, days), and a "closest to promotion" list: all strategies in `live_pending_signoff`, followed by the top 5 strategies in `live_simulated` ordered by paper Sharpe descending. Reads as an explanation of how live gets populated, not as a broken page.
- **Populated state:** deployed capital, per-venue exposure (Drift / Hyperliquid), open positions, realized + unrealized PnL, live drawdown, per-strategy equity. Persistent red `KILL ALL` affordance in header, confirming through the signoff-ritual flow.

### AGENTS (`/agents`)

- Agent roster: agent_id, role, active/in-flight dot, daily budget (progress bar), daily signal quota (progress bar), today's throughput (submitted / reviewed / rejected), 24h activity sparkline (inline SVG).
- Click agent → drawer with recent sessions list and per-agent rejection-reason breakdown.

### LOG (`/log`)

Searchable audit trail: signoffs, kills, promotions, paper→live transitions, HALT toggles, force-ticks. Dense rows, timestamp left, actor, action, target, reason. Filter chips by event type. Paginated with keyboard `j`/`k` row navigation.

### EXPLAINER (`/explainer`)

Illustrated tour + story mode.

Static content:

1. "What Kubera is" — one-paragraph summary.
2. Agent types as ASCII portraits with job descriptions (Researcher, QSD, Tech, QT, Auto-promoter, Human).
3. Pipeline as a big ASCII flow diagram with thresholds inline.
4. Kill switch / HALT file explanation.
5. Ledger / auditability note.

Story mode (`▶ PLAY` button, 90 seconds): scripted animated walkthrough of a fake `sig_demo` moving through every stage. Driven by `static/explainer/story.json` feeding a state machine in `story-mode.js`. Fake-data safe — never writes to the ledger.

### KIOSK (`/kiosk`)

Fullscreen, zero chrome, cursor hidden. Auto-rotates through scenes every 25 seconds:

1. Pipeline overview (monumental).
2. Last approvals (wall of recent promotions).
3. Live sessions (running agent work with progress bars).
4. Paper PnL (equity curve + top movers).
5. Agent heartbeat.
6. Recent rejections (color-coded).
7. Live book — only when `live_real` is populated.

Interrupt rule: a **high-weight event** hard-cuts to the relevant "breaking" scene for 20 seconds, then resumes rotation. High-weight events are exactly: `human.signoff`, `session.killed`, `firm.halt`, `firm.resume`, and any `transition.stage_changed` where the new stage is `live_real`. Every other event type is low-weight and does not interrupt rotation.

Between scenes: 1.2s fade through black + typewriter reveal of the incoming scene's label.

Controls: `esc` exits, `→`/`←` manual scene step, `space` pauses rotation.

### Signoff ritual (`/signoff/<strategy_id>`)

Full-page takeover, not a modal. Typewriter-reveals a strategy summary (OOS Sharpe, walk-forward Sharpe, paper history, cross-venue exposure, open positions). Lists standard risk disclosures. Operator types the strategy name to confirm, supplies a reason. Submit calls existing `human_approve_live(strategy_id, reason)`. On success, kiosk (if running elsewhere) interrupts with the approval scene.

## 6. Design system

### Tokens

`kubera/orchestrator/static/css/tokens.css`:

```
--void:       #09090b
--surface:    #0e0e12
--panel:      #141418
--panel-hi:   #1a1a1f
--border:     #222228
--border-hi:  #33333d
--amber:      #e8a849
--amber-dim:  #b8842e
--phosphor:   #c8ff57
--phosphor-d: rgba(200,255,87,.15)
--terminal:   #c0c0c8
--ghost:      #78788a
--gain:       #57c84d
--loss:       #e84d4d
--pending:    #fbbf24
--stage-bt, --stage-paper, --stage-livesim,
--stage-pending, --stage-livereal, --stage-paused, --stage-killed
```

### Typography

JetBrains Mono for all UI text, self-hosted woff2 subsets. Playfair Display italic reserved for one atmospheric line per screen maximum (page subtitle / idle tagline). Sizes: 9/10/11 px chrome labels, 12/13 px body, 14–18 px panel headings, 22–28 px primary readouts, 48–96 px kiosk monumentals. Tabular numerals everywhere numbers appear.

### Aesthetic voice

**B-voice (dominant):** ASCII box-drawing chrome, phosphor/amber, DOS-era density. Applied to panel chrome, nav, labels, flow arrows, progress bars.

**C-voice (for data-viz):** clean hairline axes, no gridlines, legible tables, Chart.js tuned. Applied inside the B-framed panels where precision matters (equity curves, sparklines, per-strategy numeric tables).

### Panel chrome

Two panel variants:

- **Standard** — `╭─ TITLE ─────────────╮` corners, title inset into top border. Default.
- **Heavy** — `╔═══╗` double-line. Used for hero, signoff ritual, HALTED banner. Rare, earns attention.

Both rendered via CSS (generated borders + pseudo-element for the title notch) so they scale with panel width. ASCII characters are used for bar charts, flow arrows, and status glyphs inside panel bodies, but panel borders themselves are CSS — not text characters — so responsive resizing stays clean.

### Shared Jinja macros (`templates/macros.html`)

```
panel(title, heavy=False)
stat(label, value, tone='neutral'|'phosphor'|'gain'|'loss'|'pending')
stage_pill(stage)
status_dot(state='active'|'idle'|'in_flight'|'halted')
ticker_row(timestamp, agent, action, target, tone)
progress_bar(value, max, style='block'|'ember')
sparkline(series, height=16)
ascii_flow(stages)
table_header(columns) / table_row(row)
command_palette()
```

### Motion primitives

- Ember canvas (§8), pinned behind all content, `pointer-events: none`.
- Scanline CSS overlay: 2 px repeating gradient, ~1.5% opacity.
- Cursor blink `▊`, 2-step animation, 1s period.
- Idle / active / hot body classes (§8).
- State-change flash: single-frame phosphor (gain), loss (red), amber (neutral) on the affected row, 200ms decay.
- Easing: `ease-out-quart` for reveals, `linear` for typewriter, `steps()` for cursor. No bounce, no elastic.

### Focus & keyboard

Every interactive element gets a 1px amber focus ring (no soft shadows). Global keybinds listed under §5 IA.

### Accessibility posture

Best-effort per design context. `prefers-reduced-motion` honored: canvas disabled, scanlines reduced to static 0.5% opacity, sound disabled, typewriter reveals resolved instantly. Contrast is AA where it lands naturally but not audited. Single-user local tool; no formal a11y compliance claim.

## 7. Data flow & real-time

### Ledger pub/sub

Add an in-process event bus to `orchestrator/ledger.py`:

```python
ledger.subscribe(callback)   # dashboard registers on startup
ledger.emit(event)           # scheduler, cli, dashboard call after writes
```

Every mutation call site (scheduler tick, QSD approval, tech implementation, auto-promoter, human signoff, kill, HALT toggle) emits a structured event after the SQL transaction commits:

```python
{
  "type": "transition.stage_changed" | "signal.submitted" | ...,
  "at":   "2026-04-24T12:47:03.142Z",
  "actor":  "qsd_so" | "auto" | "human" | ...,
  "target": "str_x19" | "sig_a8f" | "sess_7b2" | ...,
  "payload": { ... }        # type-specific
}
```

Closed event-type set:

```
transition.stage_changed
signal.submitted
signal.reviewed
strategy.backtested
session.started
session.ended
session.killed
rejection.recorded
human.signoff
firm.halt
firm.resume
```

### SSE endpoint

`GET /stream/events` per-connection queue. On connect, server pushes a `snapshot` event (current pipeline counts + last 20 transitions + vitals) so the UI has immediate state, then streams deltas. 15s heartbeat comment line. Client reconnects with exponential backoff (1s, 2s, 4s, capped 10s). Disconnect shows an amber `○ RECONNECTING` dot in the header-right.

### Client dispatch

Single module `static/js/event-bus.js` owns the `EventSource`. On each incoming event:

1. Update pipeline counters with count-up animation.
2. Prepend a row to live ticker (typewriter reveal) on HOME and LOG.
3. Flash the affected panel (phosphor / loss / amber).
4. Reset the idle timer.
5. Emit a custom DOM event (`kubera:transition`, `kubera:session:started`, etc.) for any panel that wants to react locally.

### Tabular data

Htmx `hx-get` with `hx-trigger="every 10s"` against `/partials/*` endpoints. Each partial is a Jinja fragment (not a full page) — htmx swaps `<tbody>` or equivalent. Keeps tables fresh without hand-wiring every one to SSE.

### Commands

`POST /api/command` accepts `{action, target, reason}`:

```
approve <strategy_id>     → human_approve_live(strategy_id, reason)
kill <session_id>         → existing kill_session path
pause <strategy_id>       → ledger transition to 'paused'
resume <strategy_id>      → ledger transition out of 'paused'
halt                      → touch firm/HALT
resume-firm               → rm firm/HALT
force-tick                → scheduler force tick (existing endpoint)
```

Returns structured result + the emitted event. Command palette renders result inline. `approve` exits the palette and routes to `/signoff/<strategy_id>`. Idempotent — resubmitting `approve` for the same id returns 409, not a double-transition.

### Error handling

Dashboard is read-mostly. Read failures → degraded panel with `— · unreachable` stat and a tiny retry indicator. Command failures → structured error returned inline to palette, never partial commits (ledger transactions already atomic). SSE disconnect → visible `○ RECONNECTING` dot until restored.

## 8. Signature features

### Idle / active / hot body modes

`event-bus` tracks the last event timestamp. A 1s interval checks:

- `now - last > 30s` → body gains `.idle`. Scanlines brighten 2×, ember calms, Playfair italic tagline fades in on HOME.
- Any event → remove `.idle`, run a 500ms ease-out transition.
- More than 3 events in 10s → body gains `.hot`. Scanlines dim, ember thickens, ticker reveals faster, transition flashes brighter.

Class toggle only — CSS drives the visual shift.

### Command palette (`:`)

Full-width overlay, top-aligned. Fuzzy matches commands + targets (strategy names, session ids, agent ids). History ring on up-arrow. Typing `approve ` shows promotable strategies; typing `kill ` shows running sessions. Confirmations inline. `approve` routes to signoff ritual. Keyboard-only. `esc` dismisses.

### Kiosk auto-rotation

See §5 KIOSK. Interrupt rule implemented in `kiosk-rotator.js`: subscribes to the same `kubera:*` DOM events that panels listen for, filters to the high-weight set defined in §5 KIOSK, cancels the current scene timer, hard-cuts to the relevant breaking scene for 20s, then resumes rotation.

### Reactive ASCII ambient

Single `<canvas>` pinned behind all content. Renders at ~12 fps:

- **Embers layer:** upward-drifting characters (`· . ' ` ∙ ° *`). Emission rate = `f(sessions_in_last_60s, transitions_in_last_60s)`. Idle ≈ 0.5/sec. Active ≈ 20/sec. Color gradient amber → phosphor based on whether recent transitions were promotions (phosphor) or rejects (amber-dim).
- Respects `prefers-reduced-motion`: canvas disabled, replaced by a static 5%-opacity dot texture.

Scanline is CSS, not canvas.

### Sound

Off by default. Toggle in header (speaker glyph) persists in `localStorage`. Pure Web Audio synthesis, no files shipped:

- 50 Hz sine hum, -40 dB, only when sound is on and tab is visible.
- Typewriter click (60 ms noise burst) on ticker row reveals, -30 dB, rate-limited to 1/sec.
- Approval: phosphor ping chord. Kill: low loss note. Both rate-limited.
- Kiosk scene transition: soft tape-head whoosh.
- Disabled entirely when `prefers-reduced-motion` is set.

### Explainer story mode

Scripted 90-second animated walkthrough. Data from `static/explainer/story.json`; playback from `story-mode.js`. Scenes 1–6 cover the full pipeline from signal submission to live_real (detailed sequence in §5 EXPLAINER). Controls: `▶ PLAY`, `space` pause, `→`/`←` step, `esc` return to static. Never writes to ledger.

## 9. Phasing

### Phase 1 — "It reads as Kubera."

Full feature parity + aesthetic + kiosk rotation.

Includes:
- Ledger pub/sub + `/stream/events` SSE.
- `tokens.css`, Jinja macros, typography, palette.
- All 7 operational pages (HOME, STRAT, PAPER, LIVE populated + empty, AGENTS, LOG, EXPLAIN static).
- KIOSK with basic scene rotation (no interrupt rule yet).
- Signoff ritual page.
- Parity with `dashboard_legacy.py`: every existing endpoint and feature reachable.

Exit criteria: Kubera operable end-to-end through only the new dashboard. Legacy dashboard deleted.

### Phase 2 — "It feels alive."

Signature interactions.

Includes:
- Command palette (`:`).
- Idle / active / hot body modes.
- Per-agent sparklines on AGENTS.
- Kiosk interrupt rule.
- Reactive ASCII ember canvas.

Exit criteria: operating the firm feels materially different from Phase 1 — the UI breathes with firm activity.

### Phase 3 — "It is cinema."

Polish layer.

Includes:
- Synthesized sound (off by default).
- Explainer story mode playback.
- Kiosk polish: inter-scene fades, Playfair quotes, LIVE BOOK scene.
- Micro-typography pass across all pages.
- `prefers-reduced-motion` fallback pass.

Exit criteria: KIOSK and EXPLAINER story mode hold up standalone as demo surfaces.

## 10. Testing

Both server-side and UI tests are first-class. Three separate CI steps so failures are attributable.

### Server-side (pytest)

- Jinja macro golden-file tests: `panel`, `stat`, `stage_pill`, `ticker_row`, `ascii_flow`, `status_dot`, `sparkline`.
- Partial endpoint snapshots: every `/partials/*` fragment for representative fixtures (empty pipeline, full pipeline, `live_real` populated, HALT active).
- SSE emitter unit tests: register subscriber, emit events through ledger helpers, assert payloads + ordering.
- Command endpoint: every action path + idempotency (409 on double `approve`).
- Signoff ritual: type-to-confirm gate + reason requirement.

### UI unit (node --test, built-in)

- `event-bus.js`: synthetic SSE → counter updates, idle/hot transitions, reconnect backoff.
- `command-palette.js`: command parsing, fuzzy target matching, history ring.
- `story-mode.js`: state machine steps, play/pause/seek correctness.
- `ember-emitter.js`: rate = f(event counts), decays with mocked clock.
- `kiosk-rotator.js`: rotation interval, interrupt rule on high-weight events, scene ordering.

Coverage target: every `static/js/*.js` module has a matching `*.test.js`.

### Browser e2e (Playwright, headed local, headless CI)

- Walk each page against a fixture ledger — structural assertions + at least one live text value.
- SSE injection hook: fire synthetic event, assert ticker row appears with correct content + `.phosphor-pulse`.
- Idle / active: freeze clock, advance 30s → `body.idle`; fire event → class stripped.
- Command palette: `:approve ` shows promotable list, selection routes to signoff, wrong-name confirm is blocked.
- Kiosk: `K` enters, rotation advances at 25s tick, interrupt fires on synthetic high-weight event, `esc` returns to `/`.
- `prefers-reduced-motion` override: canvas absent/hidden, no CSS animations running.
- Visual regression: snapshot baselines for HOME idle, HOME hot, KIOSK Pipeline, signoff ritual. Baselines under `tests/dashboard/snapshots/`.

### Manual acceptance

Per `kubera/CLAUDE.md`, any bug fix follows the RED → VERIFY RED → GREEN loop. Feature work additionally gets:

- Visual diff checklist at 1280 / 1600 / 1920 widths.
- Kiosk demo on a second monitor for 15 minutes with zero interaction — must hold up the whole time.

## 11. Migration & rollout

- **During Phase 1 development:** keep `dashboard_legacy.py` runnable via `python -m orchestrator.dashboard_legacy` on port 5001. New dashboard runs on port 5000 (unchanged default).
- **At Phase 1 exit:** delete `dashboard_legacy.py`. Operator guide (`OPERATORS_GUIDE.md`) and RUNBOOK updated to reference new URLs, keybindings, and command palette.
- **No ledger migration.** The only `ledger.py` change is the pub/sub notifier — additive, backward-compatible with existing consumers.
- **Existing `/api/*` endpoints preserved.** Any external tooling (e.g. the `kub` CLI) that reads these keeps working unchanged.

## 12. Risks

- **Canvas ember performance on older hardware.** Mitigation: hard-cap at 12 fps, disable on `prefers-reduced-motion`, and fall back to a static texture. Browser e2e includes a reduced-motion test path.
- **SSE connection churn behind reverse proxies.** Not in Kubera's current deployment path (single-operator local), but if ever deployed behind nginx, heartbeat interval may need tuning. Document in RUNBOOK at Phase 1 exit.
- **Story mode drift.** The scripted explainer can fall out of sync with actual ledger semantics if the promotion thresholds change. Mitigation: `story.json` references the same `promotion_rules` table read paths used in the live pipeline diagram, so threshold values are loaded, not hardcoded.
- **Scope ambition.** The full Phase 1 + 2 + 3 is substantial. Each phase is independently shippable; Phase 1 alone is a legitimate replacement. Subsequent phases can be deferred without leaving the operator stranded.

## 13. References

- `/Users/sohan/Documents/kubera_dev/.impeccable.md` — design context (CRT / retro-terminal direction).
- `kubera/CLAUDE.md` — Kubera project conventions, bug-fix discipline.
- `kubera/orchestrator/dashboard.py` — current dashboard being replaced.
- `kubera/orchestrator/ledger.py` — data source, will gain the pub/sub notifier.
- `kubera/RUNBOOK.md`, `kubera/OPERATORS_GUIDE.md` — operational docs to update at Phase 1 exit.
