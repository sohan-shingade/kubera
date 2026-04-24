from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent.parent / "orchestrator" / "static"

def test_design_token_file_exists_and_declares_core_vars():
    css = (STATIC / "css" / "tokens.css").read_text()
    for name in [
        "--void","--surface","--panel","--panel-hi","--border","--border-hi",
        "--amber","--amber-dim","--phosphor","--phosphor-d",
        "--terminal","--ghost","--gain","--loss","--pending",
        "--stage-bt","--stage-paper","--stage-livesim","--stage-pending",
        "--stage-livereal","--stage-paused","--stage-killed",
    ]:
        assert name in css, f"missing token: {name}"

def test_typography_references_self_hosted_fonts_not_google():
    css = (STATIC / "css" / "typography.css").read_text()
    assert "fonts.googleapis.com" not in css
    assert "url('/static/fonts/jetbrains-mono-regular.woff2')" in css.replace('"',"'")

def test_font_files_are_present():
    for f in ["jetbrains-mono-regular.woff2",
              "jetbrains-mono-bold.woff2",
              "playfair-display-italic.woff2"]:
        p = STATIC / "fonts" / f
        assert p.exists() and p.stat().st_size > 0, f"missing font: {p}"
