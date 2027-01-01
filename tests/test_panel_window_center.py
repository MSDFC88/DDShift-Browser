"""Tests for centering the desktop panel window and clearing stale favicon cache."""

from __future__ import annotations

import json
from pathlib import Path

from chromium import open_panel


def test_panel_preferences_drop_saved_window_placement(tmp_path):
    profile = tmp_path / "manager-desktop"
    default = profile / "Default"
    default.mkdir(parents=True)
    (default / "Preferences").write_text(json.dumps({
        "browser": {
            "theme": {"color_scheme2": 1},
            "app_window_placement": {"127": {"0": {"0": {"1_/": {"left": 10, "top": 10, "right": 1690, "bottom": 990}}}}},
        }
    }), encoding="utf-8")

    open_panel._ensure_panel_preferences(profile, tmp_path)

    prefs = json.loads((default / "Preferences").read_text(encoding="utf-8"))
    assert "app_window_placement" not in prefs["browser"]
    assert prefs["browser"]["theme"]["color_scheme2"] == 1


def test_clear_favicon_cache_removes_cached_icons(tmp_path):
    default = tmp_path / "Default"
    default.mkdir()
    for name in ("Favicons", "Favicons-journal"):
        (default / name).write_bytes(b"old")
    (default / "Preferences").write_text("{}", encoding="utf-8")

    open_panel._clear_favicon_cache(tmp_path)

    assert not (default / "Favicons").exists()
    assert not (default / "Favicons-journal").exists()
    assert (default / "Preferences").exists()


def test_open_manager_centers_panel_window_on_windows(monkeypatch, tmp_path):
    data = tmp_path / "data"
    fake_bin = tmp_path / "chrome.exe"
    fake_bin.write_text("", encoding="utf-8")
    monkeypatch.setattr(open_panel.sys, "platform", "win32")
    monkeypatch.setattr(open_panel, "ensure_service", lambda port, d, log: None)
    monkeypatch.setattr(open_panel, "manager_pid", lambda *a, **kw: None)
    monkeypatch.setattr(open_panel, "_ensure_panel_preferences", lambda *a, **kw: None)
    monkeypatch.setattr(open_panel, "_current_app_version", lambda: "1.0.20")
    monkeypatch.setattr(open_panel, "_centered_panel_position", lambda: (640, 270))
    monkeypatch.setattr(open_panel.native, "default_binary", lambda: fake_bin)
    monkeypatch.setattr(open_panel.native, "probe_capabilities", lambda p: (fake_bin, "159.0.8154.113", frozenset({"ddshift-panel"})))
    monkeypatch.setattr(open_panel.native, "chromium_owns_directory", lambda p: True)

    captured: dict[str, list[str]] = {}

    class _DummyChild:
        def poll(self):
            return None

    def _fake_popen(args, **kwargs):
        captured["args"] = list(args)
        return _DummyChild()

    monkeypatch.setattr(open_panel.subprocess, "Popen", _fake_popen)
    open_panel.open_manager(18765, data)

    assert "--window-position=640,270" in captured["args"]
    assert "--window-size=1280,860" in captured["args"]


def test_daemon_exit_sweep_keeps_move_helper(monkeypatch):
    import sys

    from ddshift.services.core import data_move
    import ddshift._platforms.windows as win_mod

    monkeypatch.setattr(data_move, "_PROTECTED_PIDS", {4242})
    monkeypatch.setattr(open_panel.sys, "platform", "win32")
    monkeypatch.setattr(open_panel, "ROOT", str(Path(sys.executable).resolve().parent))
    captured = {}

    class _FakeWin:
        def pids_under_directory(self, root, exclude_pids=None):
            captured["exclude"] = set(exclude_pids or ())
            return []

    monkeypatch.setattr(win_mod, "WindowsPlatform", _FakeWin)
    open_panel._sweep_bundle_residual_processes()

    assert 4242 in captured["exclude"]
    assert open_panel.os.getpid() in captured["exclude"]
