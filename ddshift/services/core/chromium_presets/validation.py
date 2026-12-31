"""Cross-field hardware/OS/GPU/UA/display coherence validation and version pools."""

from __future__ import annotations

import sys
from typing import Any

from .. import config

# Only these fields belong to a generated preset. Never copy descriptive
# metadata into a profile or accidentally overwrite unrelated preferences.
PRESET_FIELDS = (
    "chromium_platform", "chromium_user_agent", "chromium_webgl", "chromium_screen",
    "browser_window_size", "browser_language", "browser_timezone",
    "chromium_hardware_concurrency", "chromium_device_memory",
    "chromium_canvas_noise", "chromium_audio_noise", "geolocation", "webrtc_policy",
)

# Minimum shipping macOS version per Apple Silicon chip generation.
# Prevents impossible hardware/OS combinations (e.g., Apple M4 on macOS 14.6
# or Apple M5 on macOS 15.x).
APPLE_SILICON_MIN_MACOS: dict[str, tuple[int, ...]] = {
    "Apple M1": (11, 0),
    "Apple M1 Pro": (11, 0),
    "Apple M1 Max": (12, 0),
    "Apple M2": (12, 5),
    "Apple M2 Pro": (12, 5),
    "Apple M2 Max": (13, 2),
    "Apple M3": (14, 0),
    "Apple M3 Pro": (14, 0),
    "Apple M3 Max": (14, 1),
    "Apple M4": (15, 0),
    "Apple M4 Pro": (15, 0),
    "Apple M4 Max": (15, 1),
    "Apple M5": (26, 0),
    "Apple M5 Pro": (26, 0),
    "Apple M5 Max": (26, 0),
}

# Valid CPU logical core counts per Apple Silicon GPU model.
APPLE_SILICON_VALID_CORES: dict[str, tuple[int, ...]] = {
    "Apple M1": (8,),
    "Apple M1 Pro": (8, 10),
    "Apple M1 Max": (10,),
    "Apple M2": (8,),
    "Apple M2 Pro": (10, 12),
    "Apple M2 Max": (12,),
    "Apple M3": (8,),
    "Apple M3 Pro": (11, 12),
    "Apple M3 Max": (14, 16),
    "Apple M4": (8, 10),
    "Apple M4 Pro": (12, 14),
    "Apple M4 Max": (14, 16),
    "Apple M5": (10,),
    "Apple M5 Pro": (14,),
    "Apple M5 Max": (16, 18),
}

# Weighted real-world OS version pools so batch-generated profiles reflect
# modern population distributions instead of clustering on one outdated release.
_MACOS_ARM64_VERSION_POOL: tuple[tuple[str, int], ...] = (
    ("macos:14.5.0:arm64", 3),
    ("macos:14.6.0:arm64", 5),
    ("macos:14.7.1:arm64", 6),
    ("macos:15.1.1:arm64", 7),
    ("macos:15.2.0:arm64", 9),
    ("macos:15.3.2:arm64", 12),
    ("macos:15.4.1:arm64", 14),
    ("macos:15.5.0:arm64", 16),
    ("macos:26.1.0:arm64", 8),
    ("macos:26.2.0:arm64", 11),
    ("macos:26.3.0:arm64", 13),
    ("macos:26.4.0:arm64", 15),
    ("macos:27.0.1:arm64", 7),
    ("macos:27.1.0:arm64", 10),
    ("macos:27.2.1:arm64", 12),
)

_WINDOWS_X64_VERSION_POOL: tuple[tuple[str, int], ...] = (
    ("windows:10.0.0:x86_64", 24),
    ("windows:13.0.0:x86_64", 8),
    ("windows:14.0.0:x86_64", 16),
    ("windows:15.0.0:x86_64", 26),
    ("windows:19.0.0:x86_64", 26),
)

_WINDOWS_11_X64_VERSION_POOL: tuple[tuple[str, int], ...] = (
    ("windows:14.0.0:x86_64", 20),
    ("windows:15.0.0:x86_64", 38),
    ("windows:19.0.0:x86_64", 42),
)


def _facade(name: str, default: Any) -> Any:
    """Resolve *name* on the ``chromium_presets`` package facade for monkeypatch transparency."""
    mod = sys.modules.get("ddshift.services.core.chromium_presets")
    return getattr(mod, name, default) if mod is not None else default


def _parse_version_tuple(raw: str) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in (raw or "").strip().split("."):
        if piece.isdigit():
            parts.append(int(piece))
        else:
            break
    return tuple(parts)


def _format_min_version(ver: tuple[int, ...]) -> str:
    return ".".join(str(x) for x in ver)


def _webgl_target_family(webgl: str) -> tuple[str, str]:
    """Return (required_os_family, required_arch_or_empty) for a WebGL preset."""
    if not webgl:
        return "", ""
    label, _, renderer = webgl.partition("|")
    lower = f"{label} {renderer}".lower()
    if label == "Apple GPU (iOS)" or ("apple gpu" in lower and "angle" not in lower):
        return "ios", "arm64"
    if label in APPLE_SILICON_MIN_MACOS or "angle metal renderer: apple m" in lower:
        return "macos", "arm64"
    if "direct3d11" in lower or "d3d11" in lower:
        return "windows", "x86_64"
    if "adreno" in lower or "mali-" in lower:
        return "android", "arm64"
    return "", ""


def compatible_macos_platforms(chip_label: str) -> tuple[tuple[str, int], ...]:
    """Return weighted macOS arm64 platform presets valid for the given Apple Silicon chip."""
    min_ver = APPLE_SILICON_MIN_MACOS.get(chip_label, (11, 0))
    eligible = tuple(
        (plat, weight)
        for plat, weight in _MACOS_ARM64_VERSION_POOL
        if _parse_version_tuple(plat.split(":")[1]) >= min_ver
    )
    return eligible or (("macos:27.2.1:arm64", 1),)


def compatibility_error(
    platform: str,
    webgl: str,
    *,
    hardware_concurrency: int = 0,
    user_agent: str = "",
    chromium_screen: str = "",
    browser_window_size: str = "",
) -> str:
    """Validate cross-field hardware/OS/GPU/UA/display coherence. Empty settings inherit the host."""
    cfg = _facade("config", config)
    plat_parts = platform.split(":") if platform else []
    plat_family = plat_parts[0] if plat_parts else ""
    plat_ver_str = plat_parts[1] if len(plat_parts) > 1 else ""
    plat_arch = plat_parts[2] if len(plat_parts) > 2 else ""

    chip_label = webgl.partition("|")[0] if webgl else ""

    # 1. OS family & architecture vs GPU backend family.
    if webgl:
        req_os, req_arch = _webgl_target_family(webgl)
        if platform:
            if req_os and plat_family and req_os != plat_family:
                return (
                    f"显卡预设「{chip_label}」仅适用于 {req_os} 平台，不能搭配 {platform}。"
                    "请将运行平台或显卡型号调整为同一系统家族。"
                )
            if req_arch and plat_arch and req_arch != plat_arch:
                return (
                    f"显卡预设「{chip_label}」仅支持 {req_arch} 架构，不能搭配 {platform}。"
                )

            # 2. Apple Silicon chip generation vs minimum shipping macOS version.
            if plat_family == "macos" and chip_label in APPLE_SILICON_MIN_MACOS:
                min_ver = APPLE_SILICON_MIN_MACOS[chip_label]
                cur_ver = _parse_version_tuple(plat_ver_str)
                if cur_ver and cur_ver < min_ver:
                    min_text = _format_min_version(min_ver)
                    return (
                        f"{chip_label} 机型最低需要 macOS {min_text}，不能搭配 macOS {plat_ver_str}。"
                        f"请改选 macOS {min_text}+ 或将平台改为跟随系统。"
                    )
        if user_agent and req_os:
            ua_family = infer_os_family(user_agent)
            if ua_family and ua_family != req_os:
                return (
                    f"显卡预设「{chip_label}」仅适用于 {req_os} 平台，与自定义 User-Agent（{ua_family}）冲突。"
                )

    # 3. CPU logical core count vs Apple Silicon / platform hardware bounds.
    if webgl and hardware_concurrency and chip_label in APPLE_SILICON_VALID_CORES:
        valid_cores = APPLE_SILICON_VALID_CORES[chip_label]
        if hardware_concurrency not in valid_cores:
            valid_text = " / ".join(f"{c} 核" for c in valid_cores)
            return (
                f"{chip_label} 机型规格为 {valid_text}，不能搭配 {hardware_concurrency} 核逻辑处理器。"
            )
    if platform and hardware_concurrency:
        if plat_family == "ios" and hardware_concurrency > 6:
            return f"iOS 机型不支持 {hardware_concurrency} 核逻辑处理器（最高 6 核）。"
        if plat_family == "android" and hardware_concurrency > 10:
            return f"Android 机型不支持 {hardware_concurrency} 核逻辑处理器（最高 10 核）。"
        if plat_family == "windows" and hardware_concurrency == 11:
            return "Windows x86_64 机型不存在 11 核逻辑处理器，请改选偶数核心。"

    # 4. Explicit User-Agent OS family vs explicit platform family.
    if platform and user_agent:
        ua_family = infer_os_family(user_agent)
        if ua_family and plat_family and ua_family != plat_family:
            return (
                f"自定义 User-Agent 属于 {ua_family} 系统，与所选运行平台 {platform} 冲突。"
            )

    # 5. Screen preset vs platform form-factor, and window size vs screen work area.
    if chromium_screen:
        is_mobile_screen = chromium_screen in cfg._CHROMIUM_SCREEN_AVAIL_MOBILE
        if plat_family in ("android", "ios") and not is_mobile_screen:
            return f"移动平台 {platform} 不能搭配桌面屏幕预设 {chromium_screen}。"
        if plat_family in ("windows", "macos", "linux") and is_mobile_screen:
            return f"桌面平台 {platform} 不能搭配手机屏幕预设 {chromium_screen}。"
        if browser_window_size and "x" in browser_window_size:
            avail_map = cfg.CHROMIUM_SCREEN_AVAIL.get(
                plat_family or ("android" if is_mobile_screen else "windows"),
                cfg._CHROMIUM_SCREEN_AVAIL_DESKTOP,
            )
            avail_str = avail_map.get(chromium_screen)
            if avail_str and "x" in avail_str:
                try:
                    win_w, win_h = (int(x) for x in browser_window_size.split("x", 1))
                    avail_w, avail_h = (int(x) for x in avail_str.split("x", 1))
                except ValueError:
                    win_w = win_h = avail_w = avail_h = 0
                if win_w > avail_w or win_h > avail_h:
                    return (
                        f"启动窗口尺寸 {browser_window_size} 超过所选屏幕可用工作区 {avail_str}，"
                        "请调小启动窗口尺寸或改选更大屏幕预设。"
                    )

    return ""


def infer_os_family(raw: str) -> str:
    """Parse a platform name or UA for imports and previews, without a default."""
    text = (raw or "").strip().lower()
    if not text:
        return ""
    # Android also mentions Linux, iPhone mentions Mac OS X and Darwin ends in win.
    for family, tokens in (
        ("ios", ("ios", "iphone", "ipad")),
        ("android", ("android",)),
        ("macos", ("mac", "darwin", "osx", "os x")),
        ("windows", ("windows", "win32", "win64", "wow64", "winnt")),
        ("linux", ("linux", "ubuntu", "x11")),
    ):
        if any(token in text for token in tokens):
            return family
    return ""
