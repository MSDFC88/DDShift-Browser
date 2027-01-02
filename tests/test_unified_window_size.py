"""启动窗口统一大小：桌面环境一律用 1280x800 打开，不再按各自指纹预设时大时小。"""

from __future__ import annotations

from pathlib import Path

from chromium.native import (
    BRAND_CAPABILITY,
    DESKTOP_CAPABILITIES,
    HARDWARE_PROFILE_CAPABILITY,
    PLATFORM_CAPABILITY,
    SCREEN_AVAIL_CAPABILITY,
    SCREEN_METRICS_CAPABILITY,
    WEBGL_GPU_FAMILIES_CAPABILITY,
    WEBGL_INFO_CAPABILITY,
    WEBGL_PARAMS_CAPABILITY,
    WEBGPU_CAPABILITY,
)
from ddshift.services.core import chromium

_FULL_CAPS = DESKTOP_CAPABILITIES | frozenset({
    WEBGL_GPU_FAMILIES_CAPABILITY,
    BRAND_CAPABILITY,
    HARDWARE_PROFILE_CAPABILITY,
    PLATFORM_CAPABILITY,
    SCREEN_METRICS_CAPABILITY,
    SCREEN_AVAIL_CAPABILITY,
    WEBGL_INFO_CAPABILITY,
    WEBGL_PARAMS_CAPABILITY,
    WEBGPU_CAPABILITY,
})


def _stub_build(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(chromium, "resolve_build", lambda _v: (tmp_path / "Chromium", "159.0.8154.59", _FULL_CAPS))
    monkeypatch.setattr(chromium, "check_access_policies", lambda *a: None)
    monkeypatch.setattr(chromium, "chromium_owns_directory", lambda _p: False)
    monkeypatch.setattr(chromium, "_host_platform_family", lambda: "windows")


def _desktop_args(tmp_path: Path, **kw) -> list[str]:
    kw.setdefault("chromium_platform", "windows:15.0.0:x86_64")
    kw.setdefault("chromium_screen", "1920x1080x24@1")
    args, _ = chromium.prepare_launch(tmp_path / "p", "standard", False, **kw)
    return args


def test_desktop_profiles_open_at_same_window_size(tmp_path, monkeypatch):
    _stub_build(tmp_path, monkeypatch)
    for preset in ("1280x720", "1360x840", "1440x900", "1600x920", "1680x960", "1920x1080"):
        args = _desktop_args(tmp_path, browser_window_size=preset)
        assert "--window-size=1280,800" in args, preset
        assert f"--window-size={preset.replace('x', ',')}" not in args, preset


def test_desktop_profile_without_preset_also_uses_unified_size(tmp_path, monkeypatch):
    _stub_build(tmp_path, monkeypatch)
    args = _desktop_args(tmp_path, browser_window_size="")
    assert "--window-size=1280,800" in args


def test_mobile_preset_keeps_phone_window_size(tmp_path, monkeypatch):
    _stub_build(tmp_path, monkeypatch)
    args = _desktop_args(
        tmp_path,
        chromium_platform="android:15.0.0:arm64:Pixel 9",
        chromium_screen="412x915x24@2.625",
        browser_window_size="412x915",
    )
    assert "--window-size=412,915" in args
    assert "--window-size=1280,800" not in args


def test_headless_launch_still_uses_explicit_clamped_size(tmp_path, monkeypatch):
    _stub_build(tmp_path, monkeypatch)
    args, _ = chromium.prepare_launch(
        tmp_path / "h",
        "standard",
        True,
        chromium_platform="windows:15.0.0:x86_64",
        chromium_screen="1366x768x24@1",
        browser_window_size="1920x1080",
    )
    assert "--window-size=1366,728" in args
