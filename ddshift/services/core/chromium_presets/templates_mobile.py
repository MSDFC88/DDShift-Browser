"""Mobile (Android, iOS) fingerprint templates, registry map, and template validator."""

from __future__ import annotations

from typing import Any

from .. import config
from .templates_desktop import _LINUX_TEMPLATES, _MACOS_TEMPLATES, _WINDOWS_TEMPLATES
from .validation import APPLE_SILICON_VALID_CORES, _facade, compatibility_error

_ANDROID_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "label": "Android 15 · Google Pixel 9",
        "chromium_platform": "android:15.0.0:arm64:Pixel 9",
        "platform_choices": (("android:15.0.0:arm64:Pixel 9", 1),),
        "chromium_webgl": "ARM Mali-G715|ARM|Mali-G715",
        "concurrency_choices": (8,),
        "memory_choices": (8,),
        "screen_window_pairs": (
            ("412x915x24@2.625", "412x915"),
            ("360x780x24@3", "360x780"),
        ),
    },
    {
        "label": "Android 14 · Galaxy S24",
        "chromium_platform": "android:14.0.0:arm64:SM-S921B",
        "platform_choices": (("android:14.0.0:arm64:SM-S921B", 1),),
        "chromium_webgl": "Qualcomm Adreno 740|Qualcomm|Adreno (TM) 740",
        "concurrency_choices": (8,),
        "memory_choices": (8,),
        "screen_window_pairs": (
            ("360x780x24@3", "360x780"),
            ("412x915x24@2.625", "412x915"),
        ),
    },
)

_IOS_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "label": "iOS 18 · iPhone 16 Pro",
        "chromium_platform": "ios:18.2:arm64",
        "platform_choices": (("ios:18.2:arm64", 1),),
        "chromium_webgl": "Apple GPU (iOS)|Apple Inc.|Apple GPU",
        "concurrency_choices": (6,),
        "memory_choices": (8,),
        "screen_window_pairs": (
            ("393x852x24@3", "393x852"),
            ("430x932x24@3", "430x932"),
        ),
    },
    {
        "label": "iOS 17 · iPhone 15",
        "chromium_platform": "ios:17.6:arm64",
        "platform_choices": (("ios:17.6:arm64", 1),),
        "chromium_webgl": "Apple GPU (iOS)|Apple Inc.|Apple GPU",
        "concurrency_choices": (6,),
        "memory_choices": (4, 8),
        "screen_window_pairs": (
            ("390x844x24@3", "390x844"),
            ("393x852x24@3", "393x852"),
        ),
    },
)

TEMPLATES = {
    "macos": _MACOS_TEMPLATES,
    "windows": _WINDOWS_TEMPLATES,
    "linux": _LINUX_TEMPLATES,
    "android": _ANDROID_TEMPLATES,
    "ios": _IOS_TEMPLATES,
}


def validate_template(family: str, template: dict[str, Any]) -> None:
    """Validate every possible choice in a hardware template, not just one seed."""
    cfg = _facade("config", config)
    platform_choices = template.get("platform_choices") or ((template["chromium_platform"], 1),)
    webgl = template["chromium_webgl"]
    if webgl and webgl not in cfg.CHROMIUM_WEBGL_PRESETS:
        raise ValueError("模板中的显卡预设不受支持")
    cores = template["concurrency_choices"]
    memory = template["memory_choices"]
    if not cores or not set(cores).issubset(cfg.CHROMIUM_HARDWARE_CONCURRENCY_VALUES):
        raise ValueError("模板中的处理器数量不受支持")
    if family == "macos" and not set(cores).issubset(APPLE_SILICON_VALID_CORES.get(webgl.partition("|")[0], ())):
        raise ValueError("模板中的机型与处理器数量不匹配")
    if not memory or not set(memory).issubset(cfg.CHROMIUM_DEVICE_MEMORY_VALUES):
        raise ValueError("模板中的网页设备内存不受支持")
    for plat, weight in platform_choices:
        if weight <= 0:
            raise ValueError("模板中的平台权重必须大于 0")
        if plat not in cfg.CHROMIUM_PLATFORM_PRESETS or plat.partition(":")[0] != family:
            raise ValueError(f"模板中的运行平台不受支持: {plat}")
        for core_count in cores:
            if error := compatibility_error(plat, webgl, hardware_concurrency=core_count):
                raise ValueError(error)
    pairs = template["screen_window_pairs"]
    if not pairs:
        raise ValueError("模板没有可用的屏幕和窗口组合")
    for screen, window in pairs:
        work_area = cfg.CHROMIUM_SCREEN_AVAIL[family].get(screen)
        if not work_area or screen not in cfg.CHROMIUM_SCREEN_PRESETS or window not in cfg.CHROMIUM_BROWSER_WINDOW_SIZES:
            raise ValueError("模板中的屏幕或窗口尺寸不受支持")
        width, height = map(int, window.split("x"))
        max_width, max_height = map(int, work_area.split("x"))
        if width > max_width or height > max_height:
            raise ValueError("模板中的启动窗口超出屏幕工作区")
    for variant in template.get("hardware_variants") or ():
        v_cores, v_screen, v_window = variant
        if v_cores not in cores or (v_screen, v_window) not in pairs:
            raise ValueError("模板中的硬件规格变体引用了未声明的核数或屏幕组合")
