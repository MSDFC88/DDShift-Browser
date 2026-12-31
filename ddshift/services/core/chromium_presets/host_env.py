"""Host environment probing: installed Chromium builds, hardware caps, display DPR, and UA synthesis."""

from __future__ import annotations

import ctypes
import functools
import os
import random
import sys
from typing import Any

from ddshift._chromium import native as chromium_native
from ddshift._platforms import current as host_platform

from .validation import _facade


def _installed_major_version(chromium_version: str = "") -> str:
    native_mod = _facade("chromium_native", chromium_native)
    try:
        if chromium_version:
            return chromium_version.split(".", 1)[0]
        _, default_ver, _ = native_mod.build_catalog()
        if default_ver:
            return default_ver.split(".", 1)[0]
    except Exception:  # noqa: BLE001
        pass
    return "159"


def _installed_kernels_by_major() -> dict[str, str]:
    """Return ``{major: highest_installed_version}`` for all locally installed DDShift Chromium builds."""
    native_mod = _facade("chromium_native", chromium_native)
    try:
        builds, default_ver, _ = native_mod.build_catalog()
    except Exception:  # noqa: BLE001
        return {}
    by_major: dict[str, list[str]] = {}
    for ver in builds:
        major = ver.split(".", 1)[0]
        if major.isdigit():
            by_major.setdefault(major, []).append(ver)
    if default_ver:
        def_major = default_ver.split(".", 1)[0]
        if def_major.isdigit():
            by_major.setdefault(def_major, []).append(default_ver)
    out: dict[str, str] = {}
    for major, vers in by_major.items():
        out[major] = max(vers, key=lambda v: tuple(int(p) for p in v.split(".") if p.isdigit()))
    return out


def _reduced_user_agent(os_family: str, major: str, platform_spec: str = "") -> str:
    if os_family == "android":
        return (
            f"Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
            f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Mobile Safari/537.36"
        )
    if os_family == "ios":
        raw_ver = platform_spec.split(":")[1] if platform_spec and ":" in platform_spec else "18.2"
        ios_token = raw_ver.replace(".", "_") or "18_2"
        return (
            f"Mozilla/5.0 (iPhone; CPU iPhone OS {ios_token} like Mac OS X) AppleWebKit/605.1.15 "
            f"(KHTML, like Gecko) CriOS/{major}.0.0.0 Mobile/15E148 Safari/604.1"
        )
    if os_family == "macos":
        os_token = "Macintosh; Intel Mac OS X 10_15_7"
    elif os_family == "linux":
        os_token = "X11; Linux x86_64"
    else:
        # Chrome freezes desktop Windows UA at Windows NT 10.0 for both Windows 10 and Windows 11;
        # Windows 11 (15.0.0 / 19.0.0) is reported strictly via Sec-CH-UA-Platform-Version.
        os_token = "Windows NT 10.0; Win64; x64"
    return (
        f"Mozilla/5.0 ({os_token}) AppleWebKit/537.36 "
        f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
    )


def _host_is_windows_11() -> bool:
    hp = _facade("host_platform", host_platform)
    if hp.family != "windows":
        return False
    sys_mod = _facade("sys", sys)
    get_win_ver = getattr(sys_mod, "getwindowsversion", None)
    if callable(get_win_ver):
        try:
            ver = get_win_ver()
            return int(getattr(ver, "build", 0) or 0) >= 22000
        except OSError:
            return False
    return False


@functools.lru_cache(maxsize=1)
def _host_hardware_capacity() -> tuple[int, float] | None:
    """Return ``(cpu_count, total_ram_gb)`` for the current host, or None if unavailable/disabled.

    Skips implicit host-capping inside pytest (unless monkeypatched explicitly) or when
    ``DDSHIFT_IGNORE_HOST_HW_CAP=1`` is set.
    """
    if os.getenv("PYTEST_CURRENT_TEST"):
        return None
    if os.getenv("DDSHIFT_IGNORE_HOST_HW_CAP", "").strip().lower() in ("1", "true", "yes", "on"):
        return None
    hp = _facade("host_platform", host_platform)
    cpu_count = int(os.cpu_count() or 0)
    ram_gb = 0.0
    try:
        if hp.family == "linux":
            # Respect cgroup v2/v1 CPU & memory quotas inside containers when tighter than host.
            try:
                for p in ("/sys/fs/cgroup/cpu.max",):
                    if os.path.isfile(p):
                        parts = open(p, encoding="ascii").read().strip().split()
                        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit() and int(parts[1]) > 0:
                            q_cores = max(1, (int(parts[0]) + int(parts[1]) - 1) // int(parts[1]))
                            if cpu_count <= 0 or q_cores < cpu_count:
                                cpu_count = q_cores
            except OSError:
                pass
            try:
                with open("/proc/meminfo", encoding="ascii") as fh:
                    for line in fh:
                        if line.startswith("MemTotal:"):
                            kb = int(line.split()[1])
                            ram_gb = kb / (1024.0 * 1024.0)
                            break
            except (OSError, ValueError):
                pass
            try:
                for p in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
                    if os.path.isfile(p):
                        raw = open(p, encoding="ascii").read().strip()
                        if raw.isdigit():
                            lim_gb = int(raw) / (1024.0 ** 3)
                            if 0.1 < lim_gb < (ram_gb or 1e9):
                                ram_gb = lim_gb
                        break
            except (OSError, ValueError):
                pass
        elif hp.family == "macos":
            libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            val = ctypes.c_uint64(0)
            size = ctypes.c_size_t(ctypes.sizeof(val))
            if libc.sysctlbyname(b"hw.memsize", ctypes.byref(val), ctypes.byref(size), None, 0) == 0 and val.value > 0:
                ram_gb = val.value / (1024.0 ** 3)
        elif hp.family == "windows":
            class _MemStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_uint32),
                    ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64),
                    ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64),
                    ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64),
                    ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64),
                ]

            kernel32 = getattr(ctypes, "windll", None)
            if kernel32 is not None and hasattr(kernel32, "kernel32"):
                st = _MemStatusEx()
                st.dwLength = ctypes.sizeof(st)
                if kernel32.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) and st.ullTotalPhys > 0:
                    ram_gb = st.ullTotalPhys / (1024.0 ** 3)
    except Exception:  # noqa: BLE001
        pass
    if cpu_count <= 0 and ram_gb <= 0.0:
        return None
    return cpu_count, round(ram_gb, 2)


def _apply_low_spec_host_cap(
    candidates: list[tuple[dict[str, Any], float]],
) -> tuple[list[tuple[dict[str, Any], float]], bool]:
    """Keep auto-sampled hardware within a realistic multiple of a low-spec host (Issue #138).

    On normal hosts (>= 4 cores and > 4.5 GB RAM), returns candidates unchanged.
    On constrained containers/VMs (e.g. 2 cores / 4 GB), prefers candidates whose
    hardwareConcurrency <= max(4, host_cores * 2) (or the lowest spec-valid tier
    available for that OS) and deviceMemory <= 4 when RAM <= 4.5 GB.
    """
    cap = _facade("_host_hardware_capacity", _host_hardware_capacity)()
    if cap is None or not candidates:
        return candidates, False
    host_cores, host_ram_gb = cap
    low_cpu = 0 < host_cores < 4
    low_ram = 0.0 < host_ram_gb <= 4.5
    if not low_cpu and not low_ram:
        return candidates, False

    filtered = candidates
    capped = False
    if low_cpu:
        core_ceiling = max(4, host_cores * 2)
        under_cap = [
            item for item in filtered
            if int(item[0].get("chromium_hardware_concurrency") or 0) <= core_ceiling
        ]
        if under_cap:
            if len(under_cap) < len(filtered):
                capped = True
            filtered = under_cap
        else:
            # e.g. Apple Silicon minimum is 8 cores: pick the lowest valid tier rather than 16/18-core Max.
            min_cores = min(int(item[0].get("chromium_hardware_concurrency") or 0) for item in filtered)
            lowest = [
                item for item in filtered
                if int(item[0].get("chromium_hardware_concurrency") or 0) == min_cores
            ]
            if lowest and len(lowest) < len(filtered):
                filtered = lowest
                capped = True
    if low_ram:
        mem_cap = [
            item for item in filtered
            if int(item[0].get("chromium_device_memory") or 0) <= 4
        ]
        if mem_cap:
            if len(mem_cap) < len(filtered):
                capped = True
            filtered = mem_cap
    return filtered, capped


@functools.lru_cache(maxsize=1)
def _host_display_scale_factor() -> float | None:
    """Detect the primary physical monitor DPR on macOS/Windows so same-OS presets
    default to matching display scale (keeping desktop Chrome UI crisp at native 1x/2x)."""
    if os.getenv("PYTEST_CURRENT_TEST"):
        return None
    hp = _facade("host_platform", host_platform)
    try:
        if hp.family == "macos":
            cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            cg.CGMainDisplayID.restype = ctypes.c_uint32
            cg.CGDisplayCopyDisplayMode.argtypes = [ctypes.c_uint32]
            cg.CGDisplayCopyDisplayMode.restype = ctypes.c_void_p
            cg.CGDisplayModeGetWidth.argtypes = [ctypes.c_void_p]
            cg.CGDisplayModeGetWidth.restype = ctypes.c_size_t
            cg.CGDisplayModeGetPixelWidth.argtypes = [ctypes.c_void_p]
            cg.CGDisplayModeGetPixelWidth.restype = ctypes.c_size_t
            cg.CGDisplayModeRelease.argtypes = [ctypes.c_void_p]
            cg.CGDisplayModeRelease.restype = None
            mode = cg.CGDisplayCopyDisplayMode(cg.CGMainDisplayID())
            if not mode:
                return None
            try:
                lw = int(cg.CGDisplayModeGetWidth(mode) or 0)
                pw = int(cg.CGDisplayModeGetPixelWidth(mode) or 0)
            finally:
                cg.CGDisplayModeRelease(mode)
            if lw > 0 and pw > 0:
                return round(pw / lw, 2)
        elif hp.family == "windows":
            user32 = getattr(ctypes, "windll", None)
            if user32 is not None and hasattr(user32, "user32"):
                dpi = int(user32.user32.GetDpiForSystem() or 0)
                if dpi > 0:
                    return round(dpi / 96.0, 2)
    except Exception:  # noqa: BLE001
        return None
    return None


def _screen_dpr(screen_spec: str) -> float | None:
    if "@" not in screen_spec:
        return None
    try:
        return round(float(screen_spec.split("@", 1)[1].split("|", 1)[0].strip()), 2)
    except ValueError:
        return None


def _pick_weighted_platform(rng: random.Random, template: dict[str, Any]) -> str:
    choices = template.get("platform_choices")
    if not choices:
        return str(template["chromium_platform"])
    if _facade("_host_is_windows_11", _host_is_windows_11)():
        win11 = [(plat, weight) for plat, weight in choices if not str(plat).startswith("windows:10.")]
        if win11:
            choices = win11
    platforms = [plat for plat, _ in choices]
    weights = [weight for _, weight in choices]
    return rng.choices(platforms, weights=weights, k=1)[0]


def resolve_os_family(os_family: str = "auto") -> str:
    hp = _facade("host_platform", host_platform)
    normalized = (os_family or "auto").strip().lower()
    if normalized == "auto":
        family = hp.family
        return family if family in ("macos", "windows", "linux") else "windows"
    if normalized == "mobile":
        # Prefer Android Chrome on Chromium so BoringSSL JA3/JA4 & HTTP/2 frames
        # match the JS fingerprint natively without WebKit TLS divergence.
        return "android"
    if normalized not in ("macos", "windows", "linux", "android", "ios"):
        raise ValueError("不支持的画像系统类型，可选 auto / mobile / macos / windows / linux / android / ios")
    return normalized
