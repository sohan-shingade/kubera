import pytest
from pathlib import Path
from orchestrator import strategy_config as sc

def test_load_returns_dict_with_required_top_level_keys():
    cfg = sc.load_config(force_reload=True)
    assert "venues" in cfg and "paper" in cfg and "risk" in cfg and "research" in cfg

def test_drift_is_blocked():
    sc.load_config(force_reload=True)
    assert "drift" in sc.blocked_venues()
    assert sc.is_venue_allowed("drift") is False

def test_hyperliquid_is_allowed():
    sc.load_config(force_reload=True)
    assert "hyperliquid" in sc.allowed_venues()
    assert sc.is_venue_allowed("hyperliquid") is True

def test_default_paper_config_shape():
    sc.load_config(force_reload=True)
    pc = sc.default_paper_config()
    assert pc["initial_capital"] > 0
    assert 0 < pc["max_position_size"] <= 1
    assert 0 < pc["kill_switch_pct"] <= 1

def test_hourly_throttle_seconds_default_3600():
    sc.load_config(force_reload=True)
    assert sc.hourly_throttle_seconds() == 3600

def test_validate_rejects_empty_allowed_venues(tmp_path, monkeypatch):
    bad = tmp_path / "bad.yaml"
    bad.write_text("venues:\n  allowed: []\npaper:\n  initial_capital_usd: 100\n  max_position_size: 0.5\n  kill_switch_pct: 0.1\n")
    monkeypatch.setattr(sc, "CONFIG_PATH", bad)
    with pytest.raises(ValueError, match="allowed"):
        sc.load_config(force_reload=True)
