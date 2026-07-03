"""E10 / board #11 — TestnetFillSource: real HL testnet order placement
behind the PaperFillSource seam (PHASE3_EXIT.md E10, KUBERA_V2_DESIGN.md §4
"Paper Trading = Testnet API").

Bug loop: RED first — paper.engine.TestnetFillSource is a Phase-2 stub
raising NotImplementedError at the time these are written. They fail until
the real implementation lands.

What must hold:

(a) CONFIG GATE — no operator testnet credentials (HL_AGENT_PRIVATE_KEY,
    the same secret orchestrator/secrets.py requires) -> the constructor
    raises a clear TestnetCredentialsMissing error BEFORE any client is
    built, so the paper loop stays on SimFillSource. NEVER silently fake
    testnet (PHASE2_EXIT scope decision: "honestly labeled as sim, never
    faked as testnet").
(b) TESTNET ONLY — testnet base URL is the config DEFAULT; a mainnet base
    URL is refused outright. Paper trading is zero-capital by definition.
(c) REAL ORDER LIFECYCLE — orders route through execution.order_machine
    .OrderMachine (cloid persistence, intent-before-send, state machine)
    and execution.hl_client.HLClient. Real rejections flow through the
    §2b rule-3 taxonomy. Rate-limit budget (execution/ratelimit.py) is
    spent per placed order — real rate-limit semantics.
(d) FILL SEMANTICS per design §4 fill-model table — taker/market = IOC
    marketable limit crossing the real book (never at mark/oracle: the
    venue's book decides, the buffered limit only caps how far we cross);
    maker/limit = resting GTC that fills only when the book trades through.
    Fills persist to paper_fills with is_mock=0 and the venue's real price.
(e) VENUE-TRUTH EQUITY — the returned equity curve is the venue's
    accountValue, not a sim number.

NO live network calls: hyperliquid.exchange.Exchange dials out inside its
own __init__, so it is patched at CLASS level (execution.hl_client.Exchange),
exactly as tests/test_hl_client.py does. All DB writes go to temp ledgers
(tmp_path); firm/ledger.db and firm/market_data.db are never touched.
"""
from __future__ import annotations

import importlib
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

paper_engine = importlib.import_module("paper.engine")

PRIVATE_KEY = "0x" + "11" * 32
CAPITAL = 1000.0
PRICES = {"BTC": 50_000.0, "ETH": 2_500.0}


def price_lookup(market: str) -> float:
    return PRICES[market]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def conn(tmp_path):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = ledger_mod._connect(db_path)
    _seed_strategy(con, "strat_tfs")
    yield con
    con.close()


def _seed_strategy(conn, strategy_id, stage="paper_trading"):
    """Minimal agents + signals + strategies chain so the paper_fills FK
    holds (the standard _connect enforces foreign keys)."""
    conn.execute(
        "INSERT INTO agents (agent_id, role, created_at) "
        "VALUES ('researcher_x', 'researcher', '2026-01-01T00:00:00Z')")
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, "
        "asset_class, artifact_path, status) VALUES (?, 'researcher_x', "
        "'2026-01-01T00:00:00Z', 'crypto', '/tmp/x.py', 'submitted')",
        (f"sig_{strategy_id}",))
    conn.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, created_at, "
        "artifact_path, stage) VALUES (?, ?, '2026-01-01T00:00:00Z', "
        "'/tmp/x.py', ?)",
        (strategy_id, f"sig_{strategy_id}", stage))
    conn.commit()


def _resting_resp(oid=777):
    return {"status": "ok", "response": {"data": {"statuses": [
        {"resting": {"oid": oid}}]}}}


def _filled_resp(oid=778, avg_px="50100.0", total_sz="0.002"):
    return {"status": "ok", "response": {"data": {"statuses": [
        {"filled": {"oid": oid, "avgPx": avg_px, "totalSz": total_sz}}]}}}


def _err_resp(msg):
    return {"status": "ok", "response": {"data": {"statuses": [
        {"error": msg}]}}}


def _user_state(account_value="1000.0", positions=()):
    return {
        "marginSummary": {"accountValue": account_value},
        "assetPositions": [
            {"position": {"coin": coin, "szi": str(szi)}}
            for coin, szi in positions
        ],
    }


@pytest.fixture
def mock_exchange():
    """Class-level patch of the SDK Exchange — its __init__ dials out."""
    with patch("execution.hl_client.Exchange") as MockExchange:
        instance = MockExchange.return_value
        instance.order.return_value = _resting_resp()
        instance.info = MagicMock()
        instance.info.user_state.return_value = _user_state()
        yield MockExchange, instance


def make_source(**kwargs):
    defaults = dict(
        strategy_id="strat_tfs",
        capital_usd=CAPITAL,
        price_lookup=price_lookup,
        private_key=PRIVATE_KEY,
    )
    defaults.update(kwargs)
    return paper_engine.TestnetFillSource(**defaults)


def targets(**weights):
    """One-row target-weight frame (the current desired book)."""
    return pd.DataFrame([weights])


# ---------------------------------------------------------------------------
# (a) Config gate — no credentials -> clear error, loop stays on sim
# ---------------------------------------------------------------------------

def test_no_credentials_raises_clear_error_before_any_client():
    with patch("execution.hl_client.Exchange") as MockExchange:
        with pytest.raises(paper_engine.TestnetCredentialsMissing,
                           match="HL_AGENT_PRIVATE_KEY"):
            make_source(private_key=None, env={})
        MockExchange.assert_not_called()


def test_credentials_from_env_accepted(mock_exchange):
    src = make_source(private_key=None,
                      env={"HL_AGENT_PRIVATE_KEY": PRIVATE_KEY})
    assert isinstance(src, paper_engine.PaperFillSource)


def test_missing_credentials_error_names_the_sim_fallback():
    """The error must tell the operator the loop stays on SimFillSource —
    never silently fake testnet."""
    with pytest.raises(paper_engine.TestnetCredentialsMissing,
                       match="SimFillSource"):
        make_source(private_key=None, env={})


# ---------------------------------------------------------------------------
# (b) Testnet-only base URL
# ---------------------------------------------------------------------------

def test_default_base_url_is_testnet(mock_exchange):
    from hyperliquid.utils.constants import TESTNET_API_URL

    MockExchange, _ = mock_exchange
    make_source()
    args, kwargs = MockExchange.call_args
    assert TESTNET_API_URL in args or kwargs.get("base_url") == TESTNET_API_URL


def test_mainnet_base_url_refused(mock_exchange):
    from hyperliquid.utils.constants import MAINNET_API_URL

    with pytest.raises(ValueError, match="[Tt]estnet"):
        make_source(base_url=MAINNET_API_URL)


# ---------------------------------------------------------------------------
# (c) Real order lifecycle through the state machine
# ---------------------------------------------------------------------------

def test_order_flows_through_state_machine(conn, mock_exchange):
    _, instance = mock_exchange
    src = make_source()
    src.simulate(targets(BTC=0.5), conn=conn, execution_style="taker")

    rows = conn.execute("SELECT * FROM orders").fetchall()
    assert len(rows) == 1
    row = dict(rows[0])
    # Full-SHA256 cloid PK persisted by the machine (rule 1).
    assert len(row["cloid"]) == 64
    assert row["strategy_id"] == "strat_tfs"
    assert row["market"] == "BTC"
    assert row["side"] == "buy"
    assert row["state"] == "acked"  # resting response
    assert row["exchange_oid"] == "777"
    # size: 0.5 weight * $1000 / $50k = 0.01 BTC
    assert row["size"] == pytest.approx(0.01)

    # The wire cloid handed to the SDK is the 16-byte derivation of the PK.
    _, kwargs = instance.order.call_args
    wire = kwargs.get("cloid")
    raw = wire.to_raw() if hasattr(wire, "to_raw") else str(wire)
    assert raw == "0x" + row["cloid"][:32]


def test_fill_persists_real_paper_fill(conn, mock_exchange):
    _, instance = mock_exchange
    instance.order.return_value = _filled_resp(avg_px="50100.0",
                                               total_sz="0.01")
    src = make_source()
    result = src.simulate(targets(BTC=0.5), conn=conn, execution_style="taker")

    order = dict(conn.execute("SELECT * FROM orders").fetchone())
    assert order["state"] == "filled"
    assert order["avg_fill_px"] == pytest.approx(50100.0)

    fills = conn.execute("SELECT * FROM paper_fills").fetchall()
    assert len(fills) == 1
    fill = dict(fills[0])
    assert fill["is_mock"] == 0          # REAL venue fill, honestly labeled
    assert fill["fill_price"] == pytest.approx(50100.0)
    assert fill["strategy_id"] == "strat_tfs"
    assert result.n_trades == 1


def test_rejection_flows_through_taxonomy(conn, mock_exchange):
    _, instance = mock_exchange
    instance.order.return_value = _err_resp(
        "Insufficient margin to place order")
    src = make_source()
    with patch("execution.order_machine.alert") as mock_alert:
        result = src.simulate(targets(BTC=0.5), conn=conn,
                              execution_style="taker")

    order = dict(conn.execute("SELECT * FROM orders").fetchone())
    assert order["state"] == "cancelled"   # definitive rejection
    mock_alert.assert_called_once()        # abort_alert pages
    assert conn.execute("SELECT COUNT(*) FROM paper_fills").fetchone()[0] == 0
    assert result.n_trades == 0


def test_rate_limit_budget_spent_per_order(conn, mock_exchange):
    src = make_source()
    src.simulate(targets(BTC=0.5, ETH=-0.2), conn=conn,
                 execution_style="taker")
    row = conn.execute(
        "SELECT requests_spent FROM rate_limit_budget").fetchone()
    assert row is not None and row[0] == 2


def test_paused_strategy_places_no_orders(conn, mock_exchange):
    _, instance = mock_exchange
    conn.execute(
        "UPDATE strategies SET stage = 'paused' WHERE strategy_id = "
        "'strat_tfs'")
    conn.commit()
    src = make_source()
    src.simulate(targets(BTC=0.5), conn=conn, execution_style="taker")
    instance.order.assert_not_called()
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0


# ---------------------------------------------------------------------------
# (d) §4 fill semantics
# ---------------------------------------------------------------------------

def test_taker_is_ioc_marketable_limit_never_at_mark(conn, mock_exchange):
    _, instance = mock_exchange
    src = make_source()
    src.simulate(targets(BTC=0.5), conn=conn, execution_style="taker")

    args, kwargs = instance.order.call_args
    market, is_buy, size, limit_px, order_type = args[:5]
    assert order_type == {"limit": {"tif": "Ioc"}}
    assert is_buy is True
    # Buffered ABOVE reference for a buy: crosses the real book, never
    # pegged at mark/oracle.
    assert limit_px > PRICES["BTC"]


def test_maker_is_resting_gtc_at_reference(conn, mock_exchange):
    _, instance = mock_exchange
    src = make_source()
    src.simulate(targets(BTC=0.5), conn=conn, execution_style="maker")

    args, _ = instance.order.call_args
    _, _, _, limit_px, order_type = args[:5]
    assert order_type == {"limit": {"tif": "Gtc"}}
    assert limit_px == pytest.approx(PRICES["BTC"])


def test_sell_side_taker_buffers_below_reference(conn, mock_exchange):
    _, instance = mock_exchange
    src = make_source()
    src.simulate(targets(ETH=-0.2), conn=conn, execution_style="taker")

    args, _ = instance.order.call_args
    market, is_buy, size, limit_px, _ = args[:5]
    assert market == "ETH" and is_buy is False
    assert limit_px < PRICES["ETH"]


def test_below_min_notional_delta_is_not_sent(conn, mock_exchange):
    _, instance = mock_exchange
    src = make_source()
    # 0.5% of $1000 = $5 < $10 min order notional.
    src.simulate(targets(BTC=0.005), conn=conn, execution_style="taker")
    instance.order.assert_not_called()


def test_delta_is_vs_existing_venue_position(conn, mock_exchange):
    """Already holding the target -> nothing to send. The venue's position
    (exchange truth), not ledger belief, is the baseline."""
    _, instance = mock_exchange
    instance.info.user_state.return_value = _user_state(
        positions=[("BTC", 0.01)])  # == 0.5 * $1000 / $50k
    src = make_source()
    src.simulate(targets(BTC=0.5), conn=conn, execution_style="taker")
    instance.order.assert_not_called()


# ---------------------------------------------------------------------------
# (e) Venue-truth equity + run_paper_tick integration
# ---------------------------------------------------------------------------

def test_equity_curve_is_venue_account_value(conn, mock_exchange):
    _, instance = mock_exchange
    instance.info.user_state.return_value = _user_state(
        account_value="1234.5")
    src = make_source()
    result = src.simulate(targets(BTC=0.5), conn=conn,
                          execution_style="taker")
    assert float(result.equity_curve.iloc[-1]) == pytest.approx(
        1234.5 / CAPITAL)


def test_run_paper_tick_integration_persists_venue_truth(conn, mock_exchange):
    """The seam holds: run_paper_tick over a TestnetFillSource persists
    venue equity and exactly the REAL fills (no sim-side duplicates)."""
    _, instance = mock_exchange
    instance.order.return_value = _filled_resp(avg_px="50100.0",
                                               total_sz="0.01")
    instance.info.user_state.return_value = _user_state(
        account_value="998.0")
    src = make_source()
    paper_engine.run_paper_tick(
        conn, strategy_id="strat_tfs", positions=targets(BTC=0.5),
        fill_source=src, execution_style="taker",
        initial_capital_usd=CAPITAL)

    eq = conn.execute(
        "SELECT equity FROM paper_equity WHERE strategy_id='strat_tfs'"
    ).fetchall()
    assert len(eq) == 1
    assert eq[0][0] == pytest.approx(998.0)

    fills = conn.execute("SELECT is_mock FROM paper_fills").fetchall()
    assert len(fills) == 1 and fills[0][0] == 0
