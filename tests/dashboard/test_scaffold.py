def test_create_app_returns_flask_instance(app):
    from flask import Flask
    assert isinstance(app, Flask)

def test_legacy_dashboard_module_importable():
    from orchestrator import dashboard_legacy
    assert hasattr(dashboard_legacy, "app")

def test_routes_package_importable():
    from orchestrator.routes import register_blueprints
    assert callable(register_blueprints)
