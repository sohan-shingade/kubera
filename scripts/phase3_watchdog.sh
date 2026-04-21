#!/bin/bash
# Phase 3 watchdog — runs in background while the scheduler ticks.
# Writes a human-readable status to firm/phase3_status.txt every ~60s.
# Self-halts the scheduler if any abort criterion trips.
#
# Abort criteria (all from LAUNCH_PLAN §Phase 3):
#   - Token burn > 1.5M (well below the 2M Max-20x ceiling but leaves buffer)
#   - Any strategy reaches live_pending_signoff (auto-promoter broken)
#   - Any Python traceback in scheduler log
#   - Any scheduler session exit_code != 0 with no success after (stuck)

set -u
ROOT="/Users/sohan/Documents/kubera_dev/kubera"
cd "$ROOT"

SCHED_LOG="${1:-/private/tmp/claude-501/-Users-sohan-Documents-kubera-dev/97a286e0-ec68-4f09-9079-f2b659c1ed7e/tasks/bql8979sd.output}"
STATUS_FILE="firm/phase3_status.txt"
WATCHDOG_LOG="firm/phase3_watchdog.log"

log_wd() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$WATCHDOG_LOG"; }
log_wd "Watchdog started. scheduler_log=$SCHED_LOG"

BUDGET_CEIL=10000000  # raised 2026-04-19 — original 1.5M tripped on cumulative lifetime tokens (bug); user de-prioritized token frugality
DEADLINE=$(($(date +%s) + 6 * 3600))  # 6 hour deadline

while [ $(date +%s) -lt $DEADLINE ]; do
  # --- Read state ---
  scheduler_running=$(ps aux | grep -v grep | grep -c "orchestrator.scheduler" || echo 0)
  if [ -f firm/HALT ]; then
    halt_state="HALT_ACTIVE"
  else
    halt_state="running"
  fi

  funnel=$(sqlite3 firm/ledger.db "SELECT status, COUNT(*) FROM signals GROUP BY status" 2>/dev/null | tr '\n' ' ')
  stages=$(sqlite3 firm/ledger.db "SELECT stage, COUNT(*) FROM strategies GROUP BY stage" 2>/dev/null | tr '\n' ' ')
  sessions=$(sqlite3 firm/ledger.db "SELECT COUNT(*) FROM sessions" 2>/dev/null)
  tokens=$(sqlite3 firm/ledger.db "SELECT COALESCE(SUM(tokens_used), 0) FROM sessions" 2>/dev/null)
  pending_live=$(sqlite3 firm/ledger.db "SELECT COUNT(*) FROM strategies WHERE stage = 'live_pending_signoff'" 2>/dev/null)
  last_log=$(tail -1 "$SCHED_LOG" 2>/dev/null | head -c 200)
  tracebacks=$(grep -c "Traceback" "$SCHED_LOG" 2>/dev/null || echo 0)

  # --- Stall detection ---
  # If scheduler is alive but hasn't written a new log line in > 2*interval
  # (= 3600s for interval=1800), it's either Mac-sleep-frozen (benign) or
  # network-hung (concerning). We don't abort — just surface in status so
  # the operator can differentiate.
  log_mtime=$(stat -f %m "$SCHED_LOG" 2>/dev/null || echo 0)
  now_epoch=$(date +%s)
  log_age=$(( now_epoch - log_mtime ))
  stall_flag=""
  if [ "${scheduler_running:-0}" -gt 0 ] && [ "$log_age" -gt 3600 ]; then
    stall_flag="STALLED (${log_age}s since last log line — Mac sleep or network hang?)"
  fi

  # --- Abort checks ---
  abort_reason=""
  if [ "${tokens:-0}" -gt $BUDGET_CEIL ]; then
    abort_reason="token budget exceeded: $tokens > $BUDGET_CEIL"
  elif [ "${pending_live:-0}" -gt 0 ]; then
    abort_reason="strategy reached live_pending_signoff in Phase 3 — auto-promoter too loose"
  elif [ "${tracebacks:-0}" -gt 0 ]; then
    abort_reason="Python traceback in scheduler log"
  fi

  if [ -n "$abort_reason" ] && [ ! -f firm/HALT ]; then
    log_wd "ABORT TRIGGERED: $abort_reason"
    touch firm/HALT
    echo "ABORT: $abort_reason" > "$STATUS_FILE"
  fi

  # --- Write status ---
  cat > "$STATUS_FILE" <<STATUS
=== Phase 3 status @ $(date '+%Y-%m-%d %H:%M:%S') ===

scheduler_process:  $scheduler_running
halt_file:          $halt_state
budget_tokens:      $tokens / $BUDGET_CEIL ceiling
funnel:             $funnel
strategies:         $stages
sessions_total:     $sessions
tracebacks_in_log:  $tracebacks
last_log_age_s:     $log_age
stall_flag:         ${stall_flag:-ok}
last_scheduler_log: $last_log

$([ -n "$abort_reason" ] && echo "*** ABORT: $abort_reason ***")
STATUS

  # Exit if scheduler done (finished all 10 ticks or crashed or halted)
  if [ "$scheduler_running" -eq 0 ]; then
    log_wd "Scheduler process ended. Watchdog exiting."
    echo "" >> "$STATUS_FILE"
    echo "=== SCHEDULER ENDED ===" >> "$STATUS_FILE"
    echo "Final funnel: $funnel" >> "$STATUS_FILE"
    echo "Final tokens: $tokens" >> "$STATUS_FILE"
    break
  fi

  sleep 60
done

log_wd "Watchdog exiting."
