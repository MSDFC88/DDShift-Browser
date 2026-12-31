"""Self-consistent real-world Chromium fingerprint templates and coherence validator."""

from __future__ import annotations

import os
import sys

from ddshift._chromium import native as chromium_native
from ddshift._platforms import current as host_platform

from .. import config, geoip
from .generator import (
    count_collision_pairs,
    enumerate_hardware_candidates,
    generate_chromium_preset,
    hardware_signature,
    hardware_tuple_signature,
    load_existing_hardware_signatures,
)
from .host_env import (
    _apply_low_spec_host_cap,
    _host_display_scale_factor,
    _host_hardware_capacity,
    _host_is_windows_11,
    _installed_kernels_by_major,
    _installed_major_version,
    _pick_weighted_platform,
    _reduced_user_agent,
    _screen_dpr,
    resolve_os_family,
)
from .templates_desktop import (
    _LINUX_TEMPLATES,
    _MAC_DESKTOP_SCREENS,
    _MACOS_TEMPLATES,
    _MBA_13_SCREENS,
    _MBA_136_15_SCREENS,
    _MBP_14_SCREENS,
    _MBP_16_SCREENS,
    _WIN_DESKTOP_SCREENS,
    _WIN_LAPTOP_SCREENS,
    _WIN_OFFICE_SCREENS,
    _WINDOWS_TEMPLATES,
    _expand_variants,
    _macos_template,
)
from .templates_mobile import (
    _ANDROID_TEMPLATES,
    _IOS_TEMPLATES,
    TEMPLATES,
    validate_template,
)
from .validation import (
    _MACOS_ARM64_VERSION_POOL,
    _WINDOWS_11_X64_VERSION_POOL,
    _WINDOWS_X64_VERSION_POOL,
    APPLE_SILICON_MIN_MACOS,
    APPLE_SILICON_VALID_CORES,
    PRESET_FIELDS,
    _format_min_version,
    _parse_version_tuple,
    _webgl_target_family,
    compatibility_error,
    compatible_macos_platforms,
    infer_os_family,
)

__all__ = [
    "APPLE_SILICON_MIN_MACOS",
    "APPLE_SILICON_VALID_CORES",
    "PRESET_FIELDS",
    "TEMPLATES",
    "_ANDROID_TEMPLATES",
    "_IOS_TEMPLATES",
    "_LINUX_TEMPLATES",
    "_MACOS_ARM64_VERSION_POOL",
    "_MACOS_TEMPLATES",
    "_MAC_DESKTOP_SCREENS",
    "_MBA_136_15_SCREENS",
    "_MBA_13_SCREENS",
    "_MBP_14_SCREENS",
    "_MBP_16_SCREENS",
    "_WINDOWS_11_X64_VERSION_POOL",
    "_WINDOWS_TEMPLATES",
    "_WINDOWS_X64_VERSION_POOL",
    "_WIN_DESKTOP_SCREENS",
    "_WIN_LAPTOP_SCREENS",
    "_WIN_OFFICE_SCREENS",
    "_apply_low_spec_host_cap",
    "_expand_variants",
    "_format_min_version",
    "_host_display_scale_factor",
    "_host_hardware_capacity",
    "_host_is_windows_11",
    "_installed_kernels_by_major",
    "_installed_major_version",
    "_macos_template",
    "_parse_version_tuple",
    "_pick_weighted_platform",
    "_reduced_user_agent",
    "_screen_dpr",
    "_webgl_target_family",
    "chromium_native",
    "compatibility_error",
    "compatible_macos_platforms",
    "config",
    "count_collision_pairs",
    "enumerate_hardware_candidates",
    "generate_chromium_preset",
    "geoip",
    "hardware_signature",
    "hardware_tuple_signature",
    "host_platform",
    "infer_os_family",
    "load_existing_hardware_signatures",
    "os",
    "resolve_os_family",
    "sys",
    "validate_template",
]
