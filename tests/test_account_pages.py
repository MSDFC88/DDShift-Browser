"""授权 / 关于 DD Shift 独立页面（不再弹窗）以及 /api/v1/about 的检查。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from ddshift import __version__
from ddshift.services.core.main import app
from ddshift.services.core import web_templates

APP_DIR = Path(__file__).resolve().parents[1]
WEB = APP_DIR / "web"


def _index_html() -> str:
    return web_templates.render_index_html()


def test_license_and_about_are_full_pages_not_dialogs():
    html = _index_html()
    assert 'id="page-license"' in html and 'data-page="license"' in html
    assert 'id="page-about"' in html and 'data-page="about"' in html
    assert 'id="page-user-settings"' in html
    for gone in ("licenseMask", "aboutMask"):
        assert gone not in html
    for keep in ("licState", "licMachine", "licCopyMachine", "licCode", "licActivate", "licMsg",
                 "abMain", "abView", "abIc", "abL1", "abL2", "abGo", "abNotes", "abUsage", "abLic", "abLicVal", "abBack"):
        assert f'id="{keep}"' in html, keep
    assert f"版本 v{__version__}" in html.split('id="page-about"', 1)[1].split("</section>", 1)[0]


def test_user_settings_page_has_single_full_width_grid():
    css = (WEB / "styles" / "settings.css").read_text(encoding="utf-8")
    assert ":is(#page-user-settings, #page-license, #page-about) .settings-grid" in css
    assert "grid-template-columns: minmax(0, 1fr)" in css
    assert "#page-user-settings .settings-grid > .panel > .panel-body { gap: 10px; }" in css
    html = _index_html()
    section = html.split('id="page-user-settings"', 1)[1].split("</section>", 1)[0]
    assert "panel-head" not in section


def test_account_js_routes_menu_to_pages():
    js = (WEB / "js" / "account.js").read_text(encoding="utf-8")
    assert 'go("license")' in js and 'go("about")' in js
    assert "openModal(" not in js and "closeModal(" not in js
    assert "window.loadLicensePage" in js and "window.loadAboutPage" in js
    core = (WEB / "js" / "core.js").read_text(encoding="utf-8")
    assert 'page === "license"' in core and 'page === "about"' in core
    ws = (WEB / "js" / "workspaces.js").read_text(encoding="utf-8")
    assert '"user-settings", "license", "about"' in ws


def test_about_api_returns_current_version_notes(data_dir):
    from ddshift.services.core.security import get_token

    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {get_token()}"
        r = client.get("/api/v1/about")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["version"] == __version__
    assert isinstance(data["notes"], list) and data["notes"]
    joined = "\n".join(data["notes"])
    assert "**" not in joined and "`" not in joined
    changelog = (APP_DIR / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## {__version__}" in changelog
    assert data["notes"][0] in changelog
