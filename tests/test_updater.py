"""Tests for lossless software update checker, semver comparison, and asset selection."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from ddshift.services.core import db, main, updater
from ddshift.services.core.security import get_token


@pytest.fixture
def api(data_dir):
    db.init_db()
    with TestClient(
        main.app,
        headers={"Authorization": f"Bearer {get_token()}"},
        raise_server_exceptions=True,
    ) as client:
        yield client


def test_semver_ordering_handles_prereleases():
    assert updater.parse_version_key("0.8.0-alpha.2") < updater.parse_version_key("0.9.0-alpha.1")
    assert updater.parse_version_key("0.9.0-alpha.1") < updater.parse_version_key("0.9.0-beta.1")
    assert updater.parse_version_key("0.9.0-beta.1") < updater.parse_version_key("0.9.0-beta.2")
    assert updater.parse_version_key("0.9.0-beta.2") < updater.parse_version_key("0.9.0-beta.3")
    assert updater.parse_version_key("0.9.0-beta.3") < updater.parse_version_key("0.9.0")
    assert updater.parse_version_key("0.9.0") < updater.parse_version_key("0.9.1")
    assert updater.parse_version_key("0.9.0-beta.2") < updater.parse_version_key("0.10.0-beta")
    assert updater.parse_version_key("0.10.0-beta") < updater.parse_version_key("0.10.0-beta.1")
    assert updater.parse_version_key("0.10.0-beta.1") < updater.parse_version_key("0.10.0")
    assert updater.parse_version_key("0.10.0-beta") < updater.parse_version_key("0.11.0-beta")
    assert updater.parse_version_key("0.11.0-beta") < updater.parse_version_key("0.11.0")
    assert updater.parse_version_key("0.9.1") < updater.parse_version_key("1.0.0")


def test_platform_asset_picker():
    assets = [
        {"name": "DDShift-1.0.0-macOS-arm64.dmg", "browser_download_url": "https://ex/mac.dmg", "size": 220000000},
        {"name": "DDShift-1.0.0-macOS-arm64.dmg.sha256", "browser_download_url": "https://ex/mac.dmg.sha256", "size": 104},
        {"name": "DDShift-1.0.0-Windows-x64-Setup.exe", "browser_download_url": "https://ex/win.exe", "size": 190000000},
    ]
    mac_asset, mac_sha = updater._pick_platform_asset(assets, sys_platform="darwin", machine="arm64")
    assert mac_asset is not None and mac_asset["name"] == "DDShift-1.0.0-macOS-arm64.dmg"
    assert mac_sha is not None and mac_sha["name"] == "DDShift-1.0.0-macOS-arm64.dmg.sha256"

    win_asset, win_sha = updater._pick_platform_asset(assets, sys_platform="win32", machine="amd64")
    assert win_asset is not None and win_asset["name"] == "DDShift-1.0.0-Windows-x64-Setup.exe"
    assert win_sha is None


def test_update_check_and_status_endpoints(api, monkeypatch):
    def fake_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {
                    "tag_name": "v2099.1.0101",
                    "name": "DDShift 2099.1.0101 正式版",
                    "draft": False,
                    "prerelease": False,
                    "published_at": "2026-12-05T08:00:00Z",
                    "html_url": "https://github.com/MSDFC88/DDShift-Browser/releases/tag/v2099.1.0101",
                    "body": "## 更新重点\n- 新增一键升级能力\n- 修复若干体验细节",
                    "assets": [
                        {
                            "name": "DDShift-2099.1.0101-macOS-arm64.dmg",
                            "browser_download_url": "https://example.com/Moltskin-2099.1.0101-macOS-arm64.dmg",
                            "size": 231000000,
                        },
                        {
                            "name": "DDShift-2099.1.0101-macOS-arm64.dmg.sha256",
                            "browser_download_url": "https://example.com/Moltskin-2099.1.0101-macOS-arm64.dmg.sha256",
                            "size": 104,
                        },
                    ],
                }
            ],
        )

    orig_client = httpx.Client
    monkeypatch.setattr(updater.sys, "platform", "darwin")
    monkeypatch.setattr(updater.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(
        updater.httpx,
        "Client",
        lambda *args, **kwargs: orig_client(transport=httpx.MockTransport(fake_handler)),
    )

    st = api.get("/api/v1/system/update/status")
    assert st.status_code == 200
    assert st.json()["data"]["current_version"]

    chk = api.post("/api/v1/system/update/check")
    assert chk.status_code == 200
    data = chk.json()["data"]
    assert data["has_update"] is True
    assert data["latest_version"] == "2099.1.0101"
    assert "新增一键升级能力" in data["notes_summary"]


def test_updater_falls_back_to_atom_and_expanded_assets_on_api_rate_limit(api, monkeypatch):
    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>tag:github.com,2008:Repository/123/v2099.1.0101</id>
        <updated>2026-12-08T12:00:00Z</updated>
        <link rel="alternate" type="text/html" href="https://github.com/MSDFC88/DDShift-Browser/releases/tag/v2099.1.0101"/>
        <title>DDShift v2099.1.0101</title>
        <content type="html">&lt;p&gt;支持应用内免跳转自动更新&lt;/p&gt;</content>
      </entry>
    </feed>"""
    expanded_html = """<ul>
      <li><a href="/MSDFC88/DDShift-Browser/releases/download/v2099.1.0101/DDShift-2099.1.0101-macOS-arm64.dmg">dmg</a></li>
      <li><a href="/MSDFC88/DDShift-Browser/releases/download/v2099.1.0101/DDShift-2099.1.0101-macOS-arm64.dmg.sha256">sha</a></li>
      <li><a href="/MSDFC88/DDShift-Browser/releases/download/v2099.1.0101/DDShift-2099.1.0101-Setup-x64.exe">exe</a></li>
    </ul>"""

    def fake_handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if "api.github.com" in u:
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        if u.endswith("releases.atom"):
            return httpx.Response(200, text=atom_xml)
        if "/expanded_assets/v2099.1.0101" in u:
            return httpx.Response(200, text=expanded_html)
        return httpx.Response(404)

    orig_client = httpx.Client
    monkeypatch.setattr(updater.sys, "platform", "darwin")
    monkeypatch.setattr(updater.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(
        updater.httpx,
        "Client",
        lambda *args, **kwargs: orig_client(transport=httpx.MockTransport(fake_handler)),
    )

    chk = api.post("/api/v1/system/update/check")
    assert chk.status_code == 200
    data = chk.json()["data"]
    assert data["has_update"] is True
    assert data["latest_version"] == "2099.1.0101"
    assert data["download_url"].endswith("/DDShift-2099.1.0101-macOS-arm64.dmg")
    assert data["sha256_url"].endswith("/DDShift-2099.1.0101-macOS-arm64.dmg.sha256")
    assert "支持应用内免跳转自动更新" in data["notes_summary"]


def _make_fake_app(root, name: str, bundle_id: str, extensions: tuple[str, ...] = ()):
    import plistlib

    app = root / name
    (app / "Contents").mkdir(parents=True)
    with (app / "Contents" / "Info.plist").open("wb") as fh:
        plistlib.dump({"CFBundleIdentifier": bundle_id, "CFBundleName": name[:-4]}, fh)
    for ext in extensions:
        (app / "Contents" / "Resources" / "app" / "extensions" / ext).mkdir(parents=True)
    return app


def test_custom_pro_edition_blocks_public_oss_update_checks_and_install(api, tmp_path, monkeypatch):
    pro_app = _make_fake_app(tmp_path, "DDShift Pro.app", "org.ddshift.pro", ("sales_pro",))
    monkeypatch.delenv("DDSHIFT_UPDATE_API_URL", raising=False)
    monkeypatch.setattr(updater, "detect_enclosing_app_bundle", lambda *_a, **_kw: pro_app)

    def _forbid_network(*_a, **_kw):
        raise AssertionError("custom/Pro edition must never contact public OSS GitHub feed")

    monkeypatch.setattr(updater.httpx, "Client", _forbid_network)

    st = api.get("/api/v1/system/update/status").raise_for_status().json()["data"]
    assert st["update_channel"] == "custom"
    assert st["channel_isolated"] is True
    assert st["can_auto_replace"] is False

    chk = api.post("/api/v1/system/update/check").raise_for_status().json()["data"]
    assert chk["has_update"] is False
    assert chk["channel_isolated"] is True
    assert chk["download_url"] == ""
    assert chk["message"]

    passive = api.get("/api/v1/system/update-check?force=true").raise_for_status().json()["data"]
    assert passive["has_update"] is False
    assert passive["channel_isolated"] is True

    inst = api.post("/api/v1/system/update/install")
    assert inst.status_code == 409


def test_custom_feed_never_falls_back_to_public_oss_atom(tmp_path, monkeypatch):
    pro_app = _make_fake_app(tmp_path, "DDShift Pro.app", "org.ddshift.pro", ("sales_pro",))
    monkeypatch.setenv("DDSHIFT_UPDATE_API_URL", "https://updates.example.test/pro/releases")
    monkeypatch.setattr(updater, "detect_enclosing_app_bundle", lambda *_a, **_kw: pro_app)

    seen_urls: list[str] = []

    def fake_handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(503)

    orig_client = httpx.Client
    monkeypatch.setattr(
        updater.httpx,
        "Client",
        lambda *args, **kwargs: orig_client(transport=httpx.MockTransport(fake_handler)),
    )

    mgr = updater.UpdateManager()
    with pytest.raises(httpx.HTTPStatusError):
        mgr.check_for_updates()
    assert seen_urls == ["https://updates.example.test/pro/releases"]


def test_macos_dmg_apply_blocks_mismatched_bundle_name_id_and_missing_extensions(tmp_path, monkeypatch):
    from types import SimpleNamespace

    pro_app = _make_fake_app(tmp_path / "apps", "DDShift Pro.app", "org.ddshift.pro", ("sales_pro",))
    mgr = updater.UpdateManager()
    detached: list[str] = []

    def _run_case(mnt_dir, staged_builder, expected_match: str):
        mnt_dir.mkdir(parents=True)
        staged_builder(mnt_dir)
        fake_mnt = f"/Volumes/fake-{mnt_dir.name}"

        def fake_run(cmd, **_kw):
            if cmd[0].endswith("hdiutil") and cmd[1] == "attach":
                return SimpleNamespace(returncode=0, stdout=f"/dev/disk9\t{mnt_dir.as_posix()}\n", stderr="")
            if cmd[0].endswith("hdiutil") and cmd[1] == "detach":
                detached.append(cmd[2])
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            raise AssertionError(f"unexpected subprocess before bundle validation: {cmd}")

        monkeypatch.setattr(updater.subprocess, "run", fake_run)
        with pytest.raises(RuntimeError, match=expected_match):
            mgr._apply_macos_dmg_update(tmp_path / f"{fake_mnt.split('/')[-1]}.dmg", pro_app, "1.0.10")
        assert mnt_dir.as_posix() in detached

    # 1. OSS DMG containing DDShift.app instead of DDShift Pro.app
    _run_case(tmp_path / "Volumes" / "m1", lambda d: _make_fake_app(d, "DDShift.app", "org.ddshift.app"), "未找到 DDShift Pro.app")
    # 2. Same .app filename, wrong CFBundleIdentifier
    _run_case(tmp_path / "Volumes" / "m2", lambda d: _make_fake_app(d, "DDShift Pro.app", "org.ddshift.app", ("sales_pro",)), "Bundle ID 不匹配")
    # 3. Same .app filename and Bundle ID, missing bundled extension
    _run_case(tmp_path / "Volumes" / "m3", lambda d: _make_fake_app(d, "DDShift Pro.app", "org.ddshift.pro", ()), "缺少当前已安装的扩展.*sales_pro")
