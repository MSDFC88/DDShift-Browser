"""Hardware signature accounting, candidate enumeration, and preset generation."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta, timezone
import json
import os
import random
from typing import Any

from ddshift._platforms import current as host_platform

from .. import config, geoip
from .host_env import (
    _apply_low_spec_host_cap,
    _host_display_scale_factor,
    _host_is_windows_11,
    _installed_kernels_by_major,
    _installed_major_version,
    _reduced_user_agent,
    _screen_dpr,
    resolve_os_family,
)
from .templates_mobile import TEMPLATES, validate_template
from .validation import _facade


def hardware_signature(item: Mapping[str, Any]) -> str:
    """Canonical clustering signature of the visible hardware/OS/display tuple."""
    plat = str(item.get("chromium_platform") or "").strip()
    webgl = str(item.get("chromium_webgl") or "").strip()
    cores = int(item.get("chromium_hardware_concurrency") or 0)
    mem = int(item.get("chromium_device_memory") or 0)
    screen = str(item.get("chromium_screen") or "").strip()
    win = str(item.get("browser_window_size") or "").strip()
    if not any((plat, webgl, screen, win)) and not cores:
        return ""
    return f"{plat}|{webgl}|{cores}|{mem}|{screen}|{win}"


def count_collision_pairs(signatures: Iterable[str]) -> int:
    """Return total unordered colliding pairs sum(c*(c-1)//2) across non-empty signatures."""
    counts = Counter(sig for sig in signatures if sig)
    return sum(c * (c - 1) // 2 for c in counts.values() if c > 1)


def hardware_tuple_signature(item: Mapping[str, Any] | str) -> str:
    """OS-version-independent pure hardware tuple (WebGL|cores|memory|screen|window)."""
    if isinstance(item, str):
        return item.partition("|")[2] if "|" in item else ""
    full = hardware_signature(item)
    return full.partition("|")[2] if full else ""


def load_existing_hardware_signatures(
    conn,
    *,
    exclude_profile_id: str | None = None,
    include_drafts: bool = True,
    exclude_draft_id: str | None = None,
) -> dict[str, int]:
    """Load usage counts of existing profiles (and active preview drafts) for sampling without replacement."""
    counts: dict[str, int] = {}
    try:
        if exclude_profile_id:
            rows = conn.execute(
                """SELECT chromium_platform, chromium_webgl, chromium_hardware_concurrency,
                          chromium_device_memory, chromium_screen, browser_window_size
                   FROM profiles WHERE id != ?""",
                (exclude_profile_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT chromium_platform, chromium_webgl, chromium_hardware_concurrency,
                          chromium_device_memory, chromium_screen, browser_window_size
                   FROM profiles"""
            ).fetchall()
    except Exception:  # noqa: BLE001
        return counts
    for row in rows:
        sig = hardware_signature(dict(row))
        if sig:
            counts[sig] = counts.get(sig, 0) + 1
    if include_drafts:
        try:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
            if exclude_draft_id:
                draft_rows = conn.execute(
                    "SELECT preset FROM profile_preset_drafts WHERE selection_id IS NOT NULL AND created_at >= ? AND id != ?",
                    (cutoff, exclude_draft_id),
                ).fetchall()
            else:
                draft_rows = conn.execute(
                    "SELECT preset FROM profile_preset_drafts WHERE selection_id IS NOT NULL AND created_at >= ?",
                    (cutoff,),
                ).fetchall()
            for drow in draft_rows:
                try:
                    bundle = json.loads(drow["preset"] or "{}")
                except Exception:  # noqa: BLE001
                    continue
                if isinstance(bundle, dict):
                    sig = hardware_signature(bundle)
                    if sig:
                        counts[sig] = counts.get(sig, 0) + 1
        except Exception:  # noqa: BLE001
            pass
    return counts


def enumerate_hardware_candidates(os_family: str = "auto") -> list[tuple[dict[str, Any], float]]:
    """Expand every spec-verified hardware combination for ``os_family`` with its market weight."""
    target_os = _facade("resolve_os_family", resolve_os_family)(os_family)
    templates_map = _facade("TEMPLATES", TEMPLATES)
    validate_fn = _facade("validate_template", validate_template)
    by_sig: dict[str, tuple[dict[str, Any], float]] = {}
    for tmpl in templates_map[target_os]:
        validate_fn(target_os, tmpl)
        tmpl_weight = float(tmpl.get("weight", 1.0))
        plat_choices = tmpl.get("platform_choices") or ((tmpl["chromium_platform"], 1),)
        total_plat_w = sum(float(w) for _, w in plat_choices) or 1.0
        variants = tmpl.get("hardware_variants")
        if variants:
            hw_tuples = list(variants)
        else:
            hw_tuples = [
                (c, s, w)
                for c in tmpl["concurrency_choices"]
                for s, w in tmpl["screen_window_pairs"]
            ]
        mem_choices = list(tmpl["memory_choices"])
        denom = max(1, len(hw_tuples) * len(mem_choices))
        for plat, plat_w in plat_choices:
            p_share = (float(plat_w) / total_plat_w)
            cand_w = (tmpl_weight * p_share) / denom
            for cores, screen, win in hw_tuples:
                for mem in mem_choices:
                    cand = {
                        "template_label": tmpl["label"],
                        "chromium_platform": plat,
                        "chromium_webgl": tmpl["chromium_webgl"],
                        "chromium_hardware_concurrency": int(cores),
                        "chromium_device_memory": int(mem),
                        "chromium_screen": screen,
                        "browser_window_size": win,
                    }
                    sig = hardware_signature(cand)
                    cand["hardware_signature"] = sig
                    if sig in by_sig:
                        prev_cand, prev_w = by_sig[sig]
                        by_sig[sig] = (prev_cand, prev_w + cand_w)
                    else:
                        by_sig[sig] = (cand, cand_w)
    return list(by_sig.values())


def generate_chromium_preset(
    os_family: str = "auto",
    *,
    chromium_version: str = "",
    seed: int | None = None,
    proxy_country: str = "",
    proxy_timezone: str = "",
    proxy_exit_ip: str = "",
    exclude_signatures: Iterable[str] | Mapping[str, int] | None = None,
    min_window_size: str = "",
    noise_mode: str = "stealth",
    ua_versions: Iterable[str | int] | None = None,
) -> dict[str, Any]:
    """Generate a complete, spec-verified Chromium fingerprint bundle.

    When ``exclude_signatures`` is provided (a set/list of used signatures or a
    ``{signature: count}`` mapping), draws **without replacement** weighted by
    real-world market share until every unique hardware combination is exhausted,
    then falls back to the least-used tier and sets ``hardware_pool_exhausted=True``.

    ``noise_mode`` selects the Canvas/Audio perturbation tier:
    - ``"stealth"`` (default): leaves Canvas and Audio noise off so high-sensitivity
      anti-fraud detectors (FingerprintJS Pro, payment/ad risk engines) stay at
      near-zero ML anomaly scores.
    - ``"isolation"``: enables deterministic Canvas + Audio perturbation for
      multi-account same-host hash decorrelation.
    """
    cfg = _facade("config", config)
    geo = _facade("geoip", geoip)
    hp = _facade("host_platform", host_platform)
    norm_noise_mode = str(noise_mode or "stealth").strip().lower()
    if norm_noise_mode not in ("stealth", "isolation"):
        raise ValueError(f"不支持的噪声档位：{noise_mode}")
    enable_noise = norm_noise_mode == "isolation"
    target_os = _facade("resolve_os_family", resolve_os_family)(os_family)
    host_os = hp.family
    cross_os = bool(host_os in ("macos", "windows", "linux") and target_os != host_os)
    rng = random.Random(seed if seed is not None else int.from_bytes(os.urandom(8), "big"))

    candidates = _facade("enumerate_hardware_candidates", enumerate_hardware_candidates)(target_os)
    candidates, host_hw_capped = _facade("_apply_low_spec_host_cap", _apply_low_spec_host_cap)(candidates)
    if target_os == "windows" and _facade("_host_is_windows_11", _host_is_windows_11)():
        win11_only = [
            item for item in candidates if not str(item[0].get("chromium_platform", "")).startswith("windows:10.")
        ]
        if win11_only:
            candidates = win11_only
    if not cross_os and target_os in ("macos", "windows"):
        host_dpr = _facade("_host_display_scale_factor", _host_display_scale_factor)()
        if host_dpr is not None:
            dpr_matched = [
                item for item in candidates
                if (_screen_dpr(str(item[0].get("chromium_screen") or "")) or 0.0)
                and abs((_screen_dpr(str(item[0].get("chromium_screen") or "")) or 0.0) - host_dpr) < 0.06
            ]
            if dpr_matched:
                candidates = dpr_matched
    if min_window_size and "x" in min_window_size:
        try:
            req_w, req_h = (int(x) for x in min_window_size.strip().split("x", 1))
        except ValueError:
            req_w = req_h = 0
        if req_w > 0 and req_h > 0:
            avail_map = cfg.CHROMIUM_SCREEN_AVAIL.get(target_os, {})
            fitting = []
            for item in candidates:
                avail_str = avail_map.get(str(item[0].get("chromium_screen") or ""))
                if avail_str and "x" in avail_str:
                    aw, ah = (int(x) for x in avail_str.split("x", 1))
                    if aw >= req_w and ah >= req_h:
                        fitting.append(item)
            if fitting:
                candidates = fitting
    pool_size = len(candidates)
    used_counts: dict[str, int] = {}
    if isinstance(exclude_signatures, Mapping):
        for k, v in exclude_signatures.items():
            if k and int(v or 0) > 0:
                used_counts[str(k)] = int(v)
    elif exclude_signatures is not None:
        for k in exclude_signatures:
            if k:
                used_counts[str(k)] = used_counts.get(str(k), 0) + 1

    if used_counts:
        min_use = min(used_counts.get(cand["hardware_signature"], 0) for cand, _ in candidates)
        eligible = [(cand, w) for cand, w in candidates if used_counts.get(cand["hardware_signature"], 0) == min_use]
        # Secondary preference: among least-used full signatures, also avoid repeating the
        # pure hardware tuple (WebGL + cores + memory + screen + window) differing only by OS minor version.
        hw_used: dict[str, int] = {}
        for sig, cnt in used_counts.items():
            tkey = hardware_tuple_signature(sig)
            if tkey:
                hw_used[tkey] = hw_used.get(tkey, 0) + cnt
        if hw_used and len(eligible) > 1:
            min_hw_use = min(hw_used.get(hardware_tuple_signature(cand["hardware_signature"]), 0) for cand, _ in eligible)
            hw_eligible = [
                (cand, w)
                for cand, w in eligible
                if hw_used.get(hardware_tuple_signature(cand["hardware_signature"]), 0) == min_hw_use
            ]
            if hw_eligible:
                eligible = hw_eligible
        pool_exhausted = min_use > 0
        collision = min_use > 0
    else:
        eligible = candidates
        pool_exhausted = False
        collision = False

    picked_cand = rng.choices([c for c, _ in eligible], weights=[w for _, w in eligible], k=1)[0]
    chosen_platform = picked_cand["chromium_platform"]
    chosen_webgl = picked_cand["chromium_webgl"]
    concurrency = picked_cand["chromium_hardware_concurrency"]
    memory = picked_cand["chromium_device_memory"]
    screen = picked_cand["chromium_screen"]
    window_size = picked_cand["browser_window_size"]
    hw_sig = picked_cand["hardware_signature"]
    normalized_ua_versions = cfg.normalize_ua_versions(ua_versions) if ua_versions is not None else []
    matched_chromium_version = ""
    if normalized_ua_versions:
        installed_by_major = _facade("_installed_kernels_by_major", _installed_kernels_by_major)()
        eligible_majors = [m for m in normalized_ua_versions if m in installed_by_major]
        if eligible_majors:
            major = rng.choice(eligible_majors)
            matched_chromium_version = installed_by_major[major]
            ua_version_matched_kernel = True
        else:
            # Never fabricate a fake mismatched major UA (e.g. Chrome 134 on a Chromium 159 engine):
            # fall back honestly to the installed kernel major so UA/Sec-CH-UA stay engine-coherent.
            major = _facade("_installed_major_version", _installed_major_version)(chromium_version)
            ua_version_matched_kernel = False
    else:
        major = _facade("_installed_major_version", _installed_major_version)(chromium_version)
        ua_version_matched_kernel = True
    ua = cfg.validate_chromium_user_agent(_reduced_user_agent(target_os, major, chosen_platform))

    # Align website language (and therefore Chromium's default SpeechSynthesis voice)
    # plus timezone strictly to the bound proxy's IP geo when known; otherwise leave
    # empty ("") so DDShift dynamically auto-matches the real proxy/direct exit IP
    # instead of rolling a random unrelated region (Issue #14).
    px_country = (proxy_country or "").strip().upper()
    px_tz = (proxy_timezone or "").strip()
    px_ip = (proxy_exit_ip or "").strip()
    if (not px_country or not px_tz) and px_ip:
        ip_country, ip_tz = geo.country_and_timezone_for_ip(px_ip)
        px_country = px_country or ip_country
        px_tz = px_tz or ip_tz
    if px_country or px_tz:
        derived_lang = geo.locale_for_country(px_country) if px_country else ""
        if derived_lang and derived_lang not in cfg.CHROMIUM_BROWSER_LANGUAGES:
            derived_lang = "en-US"
        derived_tz = px_tz if (px_tz and cfg.valid_browser_timezone(px_tz)) else ""
        if not derived_tz and px_country:
            derived_tz = geo.timezone_for_country(px_country)
        browser_language, browser_timezone = derived_lang, derived_tz
    else:
        browser_language, browser_timezone = "", ""

    tls_native_aligned = target_os != "ios"
    if target_os == "android":
        fidelity_note = (
            "移动端 Chromium 同源画像（BoringSSL JA3/JA4 与 HTTP/2 帧特征和 Android Chrome 原生一致）"
        )
    elif target_os == "ios":
        fidelity_note = (
            "移动端 iOS 兼容模拟（底层 TLS 握手仍为 Chromium BoringSSL 而非 WebKit SecureTransport，高风控站点建议优先选用 Android 画像）"
        )
    elif cross_os:
        fidelity_note = (
            "跨系统兼容模拟（已启用平台字体白名单、WebGL 参数与扩展画像及亚像素防关联微扰，高风控平台优先推荐同系统原生画像）"
            if enable_noise
            else "跨系统兼容模拟（已启用平台字体白名单与 WebGL 参数/扩展画像，高敏风控模式关闭像素与音频噪声；高风控平台优先推荐同系统原生画像）"
        )
    else:
        fidelity_note = (
            "原生同宿主真机规格（已同步芯片代际 OS 版本、核数/屏幕配对、WebGL 参数/扩展与 WebGPU 档位，搭配字体受限可收窄至出厂系统字体集）"
        )
    if normalized_ua_versions and not ua_version_matched_kernel:
        fidelity_note += "；所选 UA 主版本未匹配本机已安装独立内核，已保持本机真实内核主版本以避免 UA 与引擎版本自相矛盾"

    return {
        "os_family": target_os,
        "host_os_family": host_os,
        "cross_os_simulated": cross_os,
        "tls_native_aligned": tls_native_aligned,
        "fidelity_note": fidelity_note,
        "template_label": picked_cand["template_label"],
        "hardware_signature": hw_sig,
        "hardware_pool_size": pool_size,
        "hardware_pool_exhausted": pool_exhausted,
        "hardware_collision": collision,
        "host_hardware_capped": host_hw_capped,
        "noise_mode": norm_noise_mode,
        "ua_version_selected": major,
        "ua_version_matched_kernel": ua_version_matched_kernel,
        "matched_chromium_version": matched_chromium_version,
        "chromium_platform": chosen_platform,
        "chromium_user_agent": ua,
        "chromium_webgl": chosen_webgl,
        "chromium_screen": screen,
        "browser_window_size": window_size,
        "browser_language": browser_language,
        "browser_timezone": browser_timezone,
        "chromium_hardware_concurrency": concurrency,
        "chromium_device_memory": memory,
        "chromium_canvas_noise": enable_noise,
        "chromium_audio_noise": enable_noise,
        "geolocation": "auto",
        "webrtc_policy": "proxy",
    }
