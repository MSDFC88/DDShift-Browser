"""Desktop (macOS, Windows, Linux) real-world hardware fingerprint templates."""

from __future__ import annotations

from typing import Any

from .validation import (
    _WINDOWS_11_X64_VERSION_POOL,
    _WINDOWS_X64_VERSION_POOL,
    compatible_macos_platforms,
)


def _expand_variants(
    cores: tuple[int, ...],
    screen_windows: tuple[tuple[str, tuple[str, ...]], ...],
) -> tuple[tuple[tuple[str, str], ...], tuple[tuple[int, str, str], ...]]:
    pairs: list[tuple[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    variants: list[tuple[int, str, str]] = []
    for scr, wins in screen_windows:
        for win in wins:
            if (scr, win) not in seen_pairs:
                seen_pairs.add((scr, win))
                pairs.append((scr, win))
            for core in cores:
                variants.append((core, scr, win))
    return tuple(pairs), tuple(variants)


def _macos_template(
    *,
    label: str,
    chip: str,
    default_platform: str,
    weight: float,
    concurrency_choices: tuple[int, ...],
    memory_choices: tuple[int, ...],
    chassis_specs: tuple[tuple[tuple[int, ...], tuple[tuple[str, tuple[str, ...]], ...]], ...],
) -> dict[str, Any]:
    all_pairs: list[tuple[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    all_variants: list[tuple[int, str, str]] = []
    seen_variants: set[tuple[int, str, str]] = set()
    for cores, sw_specs in chassis_specs:
        pairs, variants = _expand_variants(cores, sw_specs)
        for p in pairs:
            if p not in seen_pairs:
                seen_pairs.add(p)
                all_pairs.append(p)
        for v in variants:
            if v not in seen_variants:
                seen_variants.add(v)
                all_variants.append(v)
    return {
        "label": label,
        "weight": weight,
        "chromium_platform": default_platform,
        "platform_choices": compatible_macos_platforms(chip),
        "chromium_webgl": (
            f"{chip}|Google Inc. (Apple)|"
            f"ANGLE (Apple, ANGLE Metal Renderer: {chip}, Unspecified Version)"
        ),
        "concurrency_choices": concurrency_choices,
        "memory_choices": memory_choices,
        "screen_window_pairs": tuple(all_pairs),
        "hardware_variants": tuple(all_variants),
    }


# Real-world chassis-bound display/window profiles (all strictly <= macOS avail work area).
_MBA_13_SCREENS = (
    ("1280x800x24@2", ("1152x720", "1280x720")),
    ("1440x900x24@2", ("1024x768", "1152x720", "1200x760", "1240x780", "1280x720", "1280x760", "1280x800", "1320x820")),
    ("1680x1050x24@2", ("1200x760", "1240x780", "1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920")),
    ("1920x1080x24@1", ("1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("1920x1080x24@2", ("1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("2560x1440x24@1", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
    ("2560x1440x24@2", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
)
_MBA_136_15_SCREENS = (
    ("1280x832x24@2", ("1152x720", "1280x720")),
    ("1440x900x24@2", ("1024x768", "1152x720", "1200x760", "1240x780", "1280x720", "1280x760", "1280x800", "1320x820")),
    ("1470x956x24@2", ("1152x720", "1200x760", "1240x780", "1280x720", "1280x760", "1280x800", "1320x820", "1360x840", "1400x860", "1440x840")),
    ("1680x1050x24@2", ("1200x760", "1240x780", "1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920")),
    ("1710x1112x24@2", ("1240x780", "1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960")),
    ("1920x1080x24@1", ("1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("1920x1080x24@2", ("1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("2560x1440x24@1", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
    ("2560x1440x24@2", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
)
_MBP_14_SCREENS = (
    ("1352x878x24@2", ("1024x768", "1152x720", "1200x760", "1240x780", "1280x720", "1280x760")),
    ("1512x982x24@2", ("1200x760", "1240x780", "1280x760", "1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900")),
    ("1800x1169x24@2", ("1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("1920x1080x24@1", ("1280x800", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("1920x1080x24@2", ("1280x800", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("2304x1296x24@2", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
    ("2560x1440x24@2", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
)
_MBP_16_SCREENS = (
    ("1496x967x24@2", ("1200x760", "1240x780", "1280x760", "1280x800", "1320x820", "1360x840", "1400x860", "1440x840")),
    ("1728x1117x24@2", ("1240x780", "1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("2048x1280x24@2", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
    ("2304x1296x24@2", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
    ("2560x1440x24@2", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
    ("3008x1692x24@2", ("1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
)
_MAC_DESKTOP_SCREENS = (
    ("1920x1080x24@1", ("1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("1920x1080x24@2", ("1280x800", "1320x820", "1360x840", "1400x860", "1440x840", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000")),
    ("2304x1296x24@2", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
    ("2560x1440x24@1", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
    ("2560x1440x24@2", ("1360x840", "1400x860", "1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
    ("3008x1692x24@2", ("1440x900", "1520x900", "1600x920", "1680x960", "1720x1000", "1920x1080")),
)

# Curated real-world hardware templates verified against official vendor spec
# sheets, weighted by approximate real-world Apple Silicon installed-base share
# so mainstream M1/M2/M3/M4 Air & Pro dominate over niche flagship M5 Pro/Max.
_MACOS_TEMPLATES: tuple[dict[str, Any], ...] = (
    _macos_template(
        label='MacBook Air 13" / Mac mini / iMac (Apple M1 · 8核 / 8-16GB)',
        chip="Apple M1",
        default_platform="macos:15.5.0:arm64",
        weight=21.0,
        concurrency_choices=(8,),
        memory_choices=(8,),
        chassis_specs=(
            ((8,), _MBA_13_SCREENS),
            ((8,), _MAC_DESKTOP_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Air 13.6"/15" / Mac mini (Apple M2 · 8核 / 8-16GB)',
        chip="Apple M2",
        default_platform="macos:15.5.0:arm64",
        weight=23.0,
        concurrency_choices=(8,),
        memory_choices=(8,),
        chassis_specs=(
            ((8,), _MBA_136_15_SCREENS),
            ((8,), _MAC_DESKTOP_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" (Apple M1 Pro · 8/10核 / 16GB+)',
        chip="Apple M1 Pro",
        default_platform="macos:15.5.0:arm64",
        weight=7.0,
        concurrency_choices=(8, 10),
        memory_choices=(8,),
        chassis_specs=(
            ((8, 10), _MBP_14_SCREENS),
            ((10,), _MBP_16_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" / Mac Studio (Apple M1 Max · 10核 / 32GB+)',
        chip="Apple M1 Max",
        default_platform="macos:15.5.0:arm64",
        weight=1.5,
        concurrency_choices=(10,),
        memory_choices=(8,),
        chassis_specs=(
            ((10,), _MBP_14_SCREENS),
            ((10,), _MBP_16_SCREENS),
            ((10,), _MAC_DESKTOP_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" (Apple M2 Pro · 10/12核 / 16GB+)',
        chip="Apple M2 Pro",
        default_platform="macos:15.5.0:arm64",
        weight=7.0,
        concurrency_choices=(10, 12),
        memory_choices=(8,),
        chassis_specs=(
            ((10,), _MBP_14_SCREENS),
            ((12,), _MBP_16_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" / Mac Studio (Apple M2 Max · 12核 / 32GB+)',
        chip="Apple M2 Max",
        default_platform="macos:15.5.0:arm64",
        weight=1.5,
        concurrency_choices=(12,),
        memory_choices=(8,),
        chassis_specs=(
            ((12,), _MBP_14_SCREENS),
            ((12,), _MBP_16_SCREENS),
            ((12,), _MAC_DESKTOP_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Air / Pro / iMac (Apple M3 · 8核 / 8-16GB)',
        chip="Apple M3",
        default_platform="macos:15.5.0:arm64",
        weight=21.0,
        concurrency_choices=(8,),
        memory_choices=(8,),
        chassis_specs=(
            ((8,), _MBA_136_15_SCREENS),
            ((8,), _MBP_14_SCREENS),
            ((8,), _MAC_DESKTOP_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" (Apple M3 Pro · 11/12核 / 18GB+)',
        chip="Apple M3 Pro",
        default_platform="macos:15.5.0:arm64",
        weight=6.0,
        concurrency_choices=(11, 12),
        memory_choices=(8,),
        chassis_specs=(
            ((11,), _MBP_14_SCREENS),
            ((12,), _MBP_16_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" (Apple M3 Max · 14/16核 / 36GB+)',
        chip="Apple M3 Max",
        default_platform="macos:15.5.0:arm64",
        weight=1.8,
        concurrency_choices=(14, 16),
        memory_choices=(8,),
        chassis_specs=(
            ((14,), _MBP_14_SCREENS),
            ((14, 16), _MBP_16_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Air / Pro / Mac mini (Apple M4 · 8/10核 / 16GB+)',
        chip="Apple M4",
        default_platform="macos:15.5.0:arm64",
        weight=17.0,
        concurrency_choices=(8, 10),
        memory_choices=(8,),
        chassis_specs=(
            ((10,), _MBA_136_15_SCREENS),
            ((10,), _MBP_14_SCREENS),
            ((8, 10), _MAC_DESKTOP_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" / Mac mini (Apple M4 Pro · 12/14核 / 24GB+)',
        chip="Apple M4 Pro",
        default_platform="macos:26.4.0:arm64",
        weight=4.5,
        concurrency_choices=(12, 14),
        memory_choices=(8,),
        chassis_specs=(
            ((12,), _MBP_14_SCREENS),
            ((14,), _MBP_16_SCREENS),
            ((12, 14), _MAC_DESKTOP_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" / Mac Studio (Apple M4 Max · 14/16核 / 36GB+)',
        chip="Apple M4 Max",
        default_platform="macos:26.4.0:arm64",
        weight=1.8,
        concurrency_choices=(14, 16),
        memory_choices=(8,),
        chassis_specs=(
            ((14,), _MBP_14_SCREENS),
            ((14, 16), _MBP_16_SCREENS),
            ((14, 16), _MAC_DESKTOP_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14" / MacBook Air (Apple M5 · 10核 / 16GB+)',
        chip="Apple M5",
        default_platform="macos:27.2.1:arm64",
        weight=2.2,
        concurrency_choices=(10,),
        memory_choices=(8,),
        chassis_specs=(
            ((10,), _MBA_136_15_SCREENS),
            ((10,), _MBP_14_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" (Apple M5 Pro · 14核 / 24GB+)',
        chip="Apple M5 Pro",
        default_platform="macos:27.2.1:arm64",
        weight=1.1,
        concurrency_choices=(14,),
        memory_choices=(8,),
        chassis_specs=(
            ((14,), _MBP_14_SCREENS),
            ((14,), _MBP_16_SCREENS),
        ),
    ),
    _macos_template(
        label='MacBook Pro 14"/16" / Mac Studio (Apple M5 Max · 16/18核 / 36GB+)',
        chip="Apple M5 Max",
        default_platform="macos:27.2.1:arm64",
        weight=0.7,
        concurrency_choices=(16, 18),
        memory_choices=(8,),
        chassis_specs=(
            ((16,), _MBP_14_SCREENS),
            ((16, 18), _MBP_16_SCREENS),
            ((16, 18), _MAC_DESKTOP_SCREENS),
        ),
    ),
)

_WIN_OFFICE_SCREENS: tuple[tuple[str, str], ...] = (
    ("1366x768x24@1", "1280x720"),
    ("1440x900x24@1", "1280x760"),
    ("1440x900x24@1", "1360x840"),
    ("1536x864x24@1.25", "1240x780"),
    ("1536x864x24@1.25", "1280x760"),
    ("1536x864x24@1.25", "1280x800"),
    ("1600x900x24@1", "1280x800"),
    ("1600x900x24@1", "1360x840"),
    ("1600x900x24@1", "1440x840"),
    ("1920x1080x24@1", "1280x720"),
    ("1920x1080x24@1", "1280x800"),
    ("1920x1080x24@1", "1360x840"),
    ("1920x1080x24@1", "1400x860"),
    ("1920x1080x24@1", "1440x900"),
    ("1920x1080x24@1", "1520x900"),
    ("1920x1080x24@1", "1600x920"),
    ("1920x1080x24@1.25", "1280x760"),
    ("1920x1080x24@1.25", "1280x800"),
    ("1920x1080x24@1.25", "1360x840"),
    ("1920x1080x24@1.25", "1440x900"),
)

_WIN_LAPTOP_SCREENS: tuple[tuple[str, str], ...] = (
    ("1280x800x24@1.5", "1152x720"),
    ("1280x800x24@1.5", "1200x760"),
    ("1366x768x24@1", "1280x720"),
    ("1536x864x24@1.25", "1240x780"),
    ("1536x864x24@1.25", "1280x760"),
    ("1536x864x24@1.25", "1280x800"),
    ("1536x960x24@1.25", "1280x800"),
    ("1536x960x24@1.25", "1360x840"),
    ("1536x960x24@1.25", "1440x900"),
    ("1707x960x24@1.5", "1360x840"),
    ("1707x960x24@1.5", "1440x900"),
    ("1707x960x24@1.5", "1520x900"),
    ("1920x1080x24@1.25", "1280x800"),
    ("1920x1080x24@1.25", "1360x840"),
    ("1920x1080x24@1.25", "1400x860"),
    ("1920x1080x24@1.25", "1440x900"),
    ("1920x1080x24@1.25", "1520x900"),
    ("1920x1080x24@1", "1360x840"),
    ("1920x1080x24@1", "1440x900"),
    ("2048x1152x24@1.25", "1440x900"),
    ("2048x1152x24@1.25", "1600x920"),
    ("2560x1440x24@1.25", "1440x900"),
    ("2560x1440x24@1.25", "1600x920"),
    ("2560x1600x24@1.5", "1440x900"),
    ("2560x1600x24@1.5", "1600x920"),
)

_WIN_DESKTOP_SCREENS: tuple[tuple[str, str], ...] = (
    ("1600x900x24@1", "1360x840"),
    ("1600x900x24@1", "1440x840"),
    ("1707x960x24@1.5", "1440x900"),
    ("1707x960x24@1.5", "1520x900"),
    ("1920x1080x24@1", "1280x800"),
    ("1920x1080x24@1", "1360x840"),
    ("1920x1080x24@1", "1400x860"),
    ("1920x1080x24@1", "1440x900"),
    ("1920x1080x24@1", "1520x900"),
    ("1920x1080x24@1", "1600x920"),
    ("1920x1080x24@1", "1680x960"),
    ("1920x1080x24@1.25", "1440x900"),
    ("1920x1080x24@1.25", "1600x920"),
    ("2048x1152x24@1.25", "1440x900"),
    ("2048x1152x24@1.25", "1600x920"),
    ("2048x1152x24@1.25", "1680x960"),
    ("2560x1440x24@1", "1440x900"),
    ("2560x1440x24@1", "1600x920"),
    ("2560x1440x24@1", "1680x960"),
    ("2560x1440x24@1", "1720x1000"),
    ("2560x1440x24@1", "1920x1080"),
    ("2560x1440x24@1.25", "1600x920"),
    ("2560x1440x24@1.25", "1680x960"),
    ("2560x1440x24@1.25", "1720x1000"),
    ("2560x1440x24@1.25", "1920x1080"),
    ("3840x2160x24@1.5", "1680x960"),
    ("3840x2160x24@1.5", "1920x1080"),
)

_WINDOWS_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "label": "Windows PC (Intel UHD 630 · 4-8核 / 4-8GB)",
        "chromium_platform": "windows:10.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 11.0,
        "chromium_webgl": "Intel UHD 630|Google Inc. (Intel)|ANGLE (Intel, Intel(R) UHD Graphics 630 (0x00003E9B) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (4, 6, 8),
        "memory_choices": (4, 8),
        "screen_window_pairs": _WIN_OFFICE_SCREENS,
    },
    {
        "label": "Windows PC (Intel UHD 730 · 6-12核 / 8GB+)",
        "chromium_platform": "windows:15.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 9.0,
        "chromium_webgl": "Intel UHD 730|Google Inc. (Intel)|ANGLE (Intel, Intel(R) UHD Graphics 730 (0x00004692) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (6, 8, 12),
        "memory_choices": (4, 8),
        "screen_window_pairs": _WIN_OFFICE_SCREENS,
    },
    {
        "label": "Windows Desktop (Intel UHD 770 · 8-16核 / 16GB+)",
        "chromium_platform": "windows:15.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 8.0,
        "chromium_webgl": "Intel UHD 770|Google Inc. (Intel)|ANGLE (Intel, Intel(R) UHD Graphics 770 (0x00004680) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (8, 12, 16),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_DESKTOP_SCREENS,
    },
    {
        "label": "Windows Laptop (Intel Iris Xe · 8/12核 / 8-16GB)",
        "chromium_platform": "windows:15.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 16.0,
        "chromium_webgl": "Intel Iris Xe|Google Inc. (Intel)|ANGLE (Intel, Intel(R) Iris(R) Xe Graphics (0x00009A49) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (8, 12),
        "memory_choices": (4, 8),
        "screen_window_pairs": _WIN_LAPTOP_SCREENS,
    },
    {
        "label": "Windows Ultra Laptop (Intel Arc · 12-16核 / 16GB+)",
        "chromium_platform": "windows:19.0.0:x86_64",
        "platform_choices": _WINDOWS_11_X64_VERSION_POOL,
        "weight": 5.0,
        "chromium_webgl": "Intel Arc Graphics|Google Inc. (Intel)|ANGLE (Intel, Intel(R) Arc(TM) Graphics (0x00007D55) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (12, 14, 16),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_LAPTOP_SCREENS,
    },
    {
        "label": "Windows PC (NVIDIA GTX 1650 · 6-12核 / 8-16GB)",
        "chromium_platform": "windows:10.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 7.0,
        "chromium_webgl": "NVIDIA GeForce GTX 1650|Google Inc. (NVIDIA)|ANGLE (NVIDIA, NVIDIA GeForce GTX 1650 (0x00001F82) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (6, 8, 12),
        "memory_choices": (4, 8),
        "screen_window_pairs": _WIN_OFFICE_SCREENS,
    },
    {
        "label": "Windows Desktop (NVIDIA GTX 1660 SUPER · 6-12核 / 16GB)",
        "chromium_platform": "windows:10.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 6.0,
        "chromium_webgl": "NVIDIA GeForce GTX 1660 SUPER|Google Inc. (NVIDIA)|ANGLE (NVIDIA, NVIDIA GeForce GTX 1660 SUPER (0x000021C4) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (6, 8, 12),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_DESKTOP_SCREENS,
    },
    {
        "label": "Windows Desktop (NVIDIA RTX 2060 · 6-12核 / 16GB)",
        "chromium_platform": "windows:15.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 6.0,
        "chromium_webgl": "NVIDIA GeForce RTX 2060|Google Inc. (NVIDIA)|ANGLE (NVIDIA, NVIDIA GeForce RTX 2060 (0x00001F08) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (6, 8, 12),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_DESKTOP_SCREENS,
    },
    {
        "label": "Windows Desktop (NVIDIA RTX 3060 · 8-16核 / 16GB+)",
        "chromium_platform": "windows:19.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 12.0,
        "chromium_webgl": "NVIDIA GeForce RTX 3060|Google Inc. (NVIDIA)|ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 (0x00002503) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (8, 12, 16),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_DESKTOP_SCREENS,
    },
    {
        "label": "Windows Desktop (NVIDIA RTX 4060 · 8-16核 / 16GB+)",
        "chromium_platform": "windows:19.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 10.0,
        "chromium_webgl": "NVIDIA GeForce RTX 4060|Google Inc. (NVIDIA)|ANGLE (NVIDIA, NVIDIA GeForce RTX 4060 (0x00002882) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (8, 12, 16),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_DESKTOP_SCREENS,
    },
    {
        "label": "Windows Workstation (NVIDIA RTX 4070 · 12/16核 / 32GB)",
        "chromium_platform": "windows:19.0.0:x86_64",
        "platform_choices": _WINDOWS_11_X64_VERSION_POOL,
        "weight": 4.0,
        "chromium_webgl": "NVIDIA GeForce RTX 4070|Google Inc. (NVIDIA)|ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 (0x00002786) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (12, 16),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_DESKTOP_SCREENS,
    },
    {
        "label": "Windows Desktop (AMD Radeon RX 6600 · 8-16核 / 16GB+)",
        "chromium_platform": "windows:19.0.0:x86_64",
        "platform_choices": _WINDOWS_X64_VERSION_POOL,
        "weight": 5.0,
        "chromium_webgl": "AMD Radeon RX 6600|Google Inc. (AMD)|ANGLE (AMD, AMD Radeon RX 6600 (0x00000073) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (8, 12, 16),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_DESKTOP_SCREENS,
    },
    {
        "label": "Windows Ryzen Laptop (AMD Radeon 780M · 12/16核 / 16GB+)",
        "chromium_platform": "windows:19.0.0:x86_64",
        "platform_choices": _WINDOWS_11_X64_VERSION_POOL,
        "weight": 5.0,
        "chromium_webgl": "AMD Radeon 780M|Google Inc. (AMD)|ANGLE (AMD, AMD Radeon 780M Graphics (0x000015BF) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (12, 16),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_LAPTOP_SCREENS,
    },
    {
        "label": "Windows Desktop (AMD Radeon RX 7600 · 8-16核 / 16GB+)",
        "chromium_platform": "windows:19.0.0:x86_64",
        "platform_choices": _WINDOWS_11_X64_VERSION_POOL,
        "weight": 4.0,
        "chromium_webgl": "AMD Radeon RX 7600|Google Inc. (AMD)|ANGLE (AMD, AMD Radeon RX 7600 (0x00007480) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "concurrency_choices": (8, 12, 16),
        "memory_choices": (8,),
        "screen_window_pairs": _WIN_DESKTOP_SCREENS,
    },
)

_LINUX_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "label": "Linux Workstation (8/12核 / 8GB)",
        "chromium_platform": "linux:6.8.0:x86_64",
        "platform_choices": (("linux:6.8.0:x86_64", 1),),
        "chromium_webgl": "",
        "concurrency_choices": (8, 12),
        "memory_choices": (8,),
        "screen_window_pairs": (
            ("1920x1080x24@1", "1440x900"),
            ("2560x1440x24@1", "1920x1080"),
        ),
    },
)
