# tests/dashboard/test_strategies_page.py
from orchestrator.ledger import insert_signal, promote_strategy_stage, record_rejection, seed_test_parents


def _seed(db):
    # Seed FK parents for signals and strategies
    seed_test_parents(db, researcher_id="researcher_so", signal_id="sig_sp1", strategy_id="str_sp1")
    seed_test_parents(db, researcher_id="researcher_bob", signal_id="sig_sp2", strategy_id="str_sp2")
    insert_signal(db, "sig_sp1", "researcher_so", {"title": "mr_sol"})
    insert_signal(db, "sig_sp2", "researcher_bob", {"title": "funding_arb"})
    promote_strategy_stage(db, "str_sp1", "backtested", "backtested", "auto")
    promote_strategy_stage(db, "str_sp2", "backtested", "paper_trading", "auto")
    # Seed for rejection: need a signal that exists
    seed_test_parents(db, researcher_id="qsd_so", signal_id="sig_sp3")
    insert_signal(db, "sig_sp3", "qsd_so", {})
    record_rejection(db, "sig_sp3", "qsd_so", "data_leak", "lookahead bias")


def test_strategies_renders_both_tables(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/strategies").get_data(as_text=True)
    assert "SIGNALS" in body and "STRATEGIES" in body
    assert "sig_sp1" in body and "str_sp1" in body


def test_strategies_stage_filter_narrows_to_paper(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/strategies?stage=paper_trading").get_data(as_text=True)
    assert "str_sp2" in body
    assert "str_sp1" not in body


def test_strategies_rejection_breakdown_lists_categories(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/strategies").get_data(as_text=True)
    assert "data_leak" in body
