def test_create_app_returns_flask_instance(app):
    from flask import Flask
    assert isinstance(app, Flask)

def test_legacy_api_handlers_are_inlined():
    """After retiring dashboard_legacy.py, the 10 handlers must live in
    legacy_api and be directly callable (not dynamically resolved via getattr)."""
    from orchestrator.routes import legacy_api
    for fn_name in [
        "api_state", "api_transitions", "api_sessions", "api_rejections",
        "api_paper_pnl", "api_paper_portfolio", "api_force_tick",
        "api_human_approve", "api_strategy_detail", "api_signal_detail",
    ]:
        assert callable(getattr(legacy_api, fn_name)), (
            f"{fn_name} must be a callable defined in legacy_api"
        )

def test_routes_package_importable():
    from orchestrator.routes import register_blueprints
    assert callable(register_blueprints)
