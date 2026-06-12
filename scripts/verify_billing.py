#!/usr/bin/env python3.11
"""P0.1 billing verification (KUBERA_V2_DESIGN.md §0b, pre-launch checklist item 1).

Makes ONE metered Claude Agent SDK call and records the evidence needed to
confirm the call billed to the Max plan's Agent SDK credit pool, not an API key.

Verification logic:
  1. Hard-fail if ANTHROPIC_API_KEY is set anywhere in our environment —
     the SDK silently prefers it over subscription OAuth.
  2. Run a minimal query() (no tools, 1 turn, $0.50 budget cap).
  3. Record session_id / total_cost_usd / model_usage to the ledger events_log.
  4. Operator then eyeballs https://console.anthropic.com usage for the same
     window: zero API usage there + a completed session here = subscription path.

Run:  python3.11 scripts/verify_billing.py
"""

import asyncio
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "firm" / "ledger.db"

# Canonical model aliases (design rule: aliases, never dated snapshots).
MODELS = {
    "researcher": "opus",
    "qsd": "sonnet",
    "verify": "haiku",  # cheapest path for this test
}


def main() -> int:
    if os.environ.get("ANTHROPIC_API_KEY"):
        print("FAIL: ANTHROPIC_API_KEY is set. The SDK prefers it over subscription "
              "OAuth and would bill to the API account. Unset it and re-run.")
        return 1

    from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

    options = ClaudeAgentOptions(
        model=MODELS["verify"],
        max_turns=1,
        max_budget_usd=0.50,
        allowed_tools=[],
        permission_mode="dontAsk",
        system_prompt="Answer in one word.",
        env={"ANTHROPIC_API_KEY": ""},  # belt-and-suspenders scrub for the CLI subprocess
    )

    result: ResultMessage | None = None

    async def run():
        nonlocal result
        async for message in query(prompt="Reply with the single word: pong", options=options):
            if isinstance(message, ResultMessage):
                result = message

    asyncio.run(run())

    if result is None:
        print("FAIL: no ResultMessage received from SDK.")
        return 1

    evidence = {
        "session_id": result.session_id,
        "is_error": result.is_error,
        "total_cost_usd": result.total_cost_usd,
        "num_turns": result.num_turns,
        "model_usage": result.model_usage,
        "usage": result.usage,
        "result_text": (result.result or "")[:100],
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "api_key_present": False,
    }

    conn = sqlite3.connect(LEDGER)
    conn.execute(
        "INSERT INTO events_log (at, actor, type, target, payload) VALUES (?,?,?,?,?)",
        (evidence["checked_at"], "verify_billing", "billing_verification",
         result.session_id, json.dumps(evidence)),
    )
    conn.commit()
    conn.close()

    print(json.dumps(evidence, indent=2))
    if result.is_error:
        print("\nFAIL: session errored.")
        return 1

    print("\nPASS (SDK leg): call completed via subscription OAuth path "
          f"(cost estimate ${result.total_cost_usd}).")
    print("MANUAL leg: confirm zero usage at console.anthropic.com for this window, "
          "and that Claude usage shows under your Max plan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
