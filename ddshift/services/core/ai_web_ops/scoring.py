"""AI window IP/fingerprint scoring, stability auditing, and dashboard listing."""

from __future__ import annotations

import sqlite3
from typing import Any

from .. import chromium_presets, db, social_accounts
from .catalog import (
    AI_WEB_CATALOG,
    AI_WEB_KEYS,
    _OVERSEAS_AI_BLOCKED_REGIONS,
    _ensure_ai_table,
    _primary_ai_platform,
    _short_hw_label,
)


def _score_tier_meta(score: int) -> tuple[str, str]:
    if score >= 90:
        return ("excellent", "极佳")
    if score >= 75:
        return ("good", "良好")
    if score >= 55:
        return ("fair", "一般")
    return ("risk", "高危")


def _compute_ip_score(
    *,
    plat_key: str,
    has_proxy: bool,
    proxy_status: str,
    country: str,
    ip_type: str,
    ip_lock: bool,
    ip_drifted: bool,
    has_conflict: bool,
    latency_ms: int | None,
) -> int:
    """0–100 IP purity & stability score modeled on Ping0 / IPQualityScore / Scamalytics."""
    is_overseas = plat_key != "deepseek"
    c_up = (country or "").strip().upper()
    region_blocked = bool(is_overseas and c_up in _OVERSEAS_AI_BLOCKED_REGIONS)

    # 1. Region & isolation (40 pts)
    if has_proxy:
        if proxy_status == "failed":
            reg_pts = 0
        elif region_blocked:
            reg_pts = 0
        else:
            reg_pts = 40
    else:
        if not is_overseas:
            reg_pts = 36
        elif region_blocked:
            reg_pts = 4
        else:
            reg_pts = 12

    # 2. ASN / Network purity (30 pts) — datacenter IPs penalized heavily for Claude / OpenAI
    if not has_proxy and is_overseas:
        asn_pts = 10
    elif ip_type == "residential_isp":
        asn_pts = 30
    elif ip_type == "datacenter":
        asn_pts = 6 if plat_key == "claude" else 10
    else:
        asn_pts = 24 if (has_proxy or not is_overseas) else 12

    # 3. Fixed IP lock & multi-account isolation (20 pts)
    if ip_drifted:
        iso_pts = 0
    elif has_conflict:
        iso_pts = 4
    elif has_proxy and ip_lock:
        iso_pts = 20
    elif has_proxy:
        iso_pts = 15
    else:
        iso_pts = 14 if not is_overseas else 6

    # 4. Connectivity & latency (10 pts)
    if has_proxy and proxy_status == "failed":
        lat_pts = 0
    elif latency_ms is not None:
        lat_pts = 10 if latency_ms <= 250 else (7 if latency_ms <= 600 else 4)
    else:
        lat_pts = 8 if (has_proxy or not is_overseas) else 5

    return max(0, min(100, reg_pts + asn_pts + iso_pts + lat_pts))


def _compute_fp_score(
    *,
    plat_key: str,
    webrtc_ok: bool,
    persona_ok: bool,
    cross_os: bool,
    locale_ok: bool,
    fp_mode: str,
    platform_window_count: int,
    hardware_concurrency: int,
    device_memory: int,
    geolocation: str,
) -> int:
    """0–100 browser fingerprint consistency score modeled on BrowserScan / PixelScan / CreepJS."""
    # 1. Host OS & GPU consistency (30 pts)
    os_pts = 30 if persona_ok else (12 if cross_os else 6)
    # 2. WebRTC leak protection (25 pts)
    rtc_pts = 25 if webrtc_ok else 5
    # 3. Locale / timezone / geo alignment (20 pts)
    geo_ok = geolocation in ("auto", "blocked", "custom")
    loc_pts = (15 if locale_ok else 5) + (5 if geo_ok else 2)
    # 4. Anti-degradation / anti-correlation noise policy (15 pts)
    if platform_window_count <= 1:
        noise_pts = 15 if fp_mode == "pure_native" else 11
    else:
        noise_pts = 15 if fp_mode == "isolated_persona" else 10
    # 5. Hardware concurrency & memory realism (10 pts)
    hw_pts = 10 if (hardware_concurrency >= 4 and device_memory >= 4) else 7
    return max(0, min(100, os_pts + rtc_pts + loc_pts + noise_pts + hw_pts))


def _audit_row(
    r: sqlite3.Row,
    plat_key: str,
    shared_ip_peers: list[str],
    platform_window_count: int = 1,
) -> dict[str, Any]:
    issues: list[str] = []
    score = 0

    has_proxy = bool(r["proxy_id"])
    webrtc = str(r["webrtc_policy"] or "standard")
    if has_proxy:
        webrtc_ok = webrtc in ("proxy", "disabled")
        if webrtc_ok:
            score += 25
        else:
            issues.append("WebRTC 未锁代理（存在真实/局域网 IP 泄露风险）")
    else:
        webrtc_ok = webrtc != "proxy"
        if webrtc_ok:
            score += 25
        else:
            issues.append("直连环境未绑定代理却设置了 WebRTC 仅走代理（建议改为标准或绑定代理）")

    raw_plat = str(r["chromium_platform"] or "")
    host_family = chromium_presets.resolve_os_family("auto")
    cross_os = bool(raw_plat and not raw_plat.startswith(host_family))
    # Same-OS profiles intentionally keep chromium_user_agent empty so Chromium emits its native UA.
    persona_ok = bool(raw_plat and not cross_os)
    if persona_ok:
        score += 25
    elif cross_os:
        score += 10
        issues.append("当前使用跨系统模拟指纹（易触发 Turnstile / Sentinel 降智）")
    else:
        issues.append("尚未固化同宿主真机硬件画像")

    locale_auto = bool(int(r["locale_auto"] if r["locale_auto"] is not None else 1))
    lang = str(r["browser_language"] or "")
    zh_mismatch = plat_key != "deepseek" and lang.lower().startswith("zh")
    locale_ok = locale_auto and not zh_mismatch
    if locale_ok:
        score += 15
    else:
        issues.append("浏览器语言/时区未对齐海外代理区域")

    is_overseas_ai = plat_key != "deepseek"
    ip_lock = bool(int(r["ai_ip_lock"] or 0))
    locked_ip = str(r["ai_locked_exit_ip"] or "").strip()
    cur_ip = str(r["proxy_exit_ip"] or "").strip()
    ip_drifted = bool(ip_lock and locked_ip and cur_ip and cur_ip != locked_ip)
    has_conflict = len(shared_ip_peers) > 0

    if not has_proxy:
        if is_overseas_ai:
            issues.append("未绑定独立代理（本机直连易触发地区风控）")
        else:
            score += 25
    else:
        if has_conflict:
            issues.append(f"与同平台窗口「{'、'.join(shared_ip_peers[:2])}」共用代理 IP")
        elif ip_drifted:
            issues.append(f"代理出口 IP 已漂移（当前 {cur_ip} ≠ 锁定 {locked_ip}）")
        else:
            score += 25
            if ip_lock or r["proxy_status"] in ("ok", "slow"):
                score += 10

    score = max(0, min(100, score))
    needs_harden = not (webrtc_ok and persona_ok and locale_ok)

    if has_conflict or ip_drifted or not webrtc_ok or not persona_ok or cross_os:
        grade = "at_risk"
        grade_label = "存在风控隐患"
    elif not has_proxy and is_overseas_ai:
        grade = "needs_proxy"
        grade_label = "指纹已加固 · 待绑代理"
    elif not has_proxy and not is_overseas_ai:
        grade = "hardened"
        grade_label = "国内直连稳态"
    elif score >= 85:
        grade = "hardened"
        grade_label = "高稳态防封"
    else:
        grade = "needs_proxy"
        grade_label = "基础稳态"

    fp_mode = str(r["ai_fp_mode"] or ("isolated_persona" if int(r["chromium_canvas_noise"] or 0) else "pure_native"))
    hw_short = _short_hw_label(str(r["ai_hardware_label"] or ""), str(r["chromium_webgl"] or ""), raw_plat)
    saved_ip_type = str(r["ai_last_ip_type"] or "") if "ai_last_ip_type" in r.keys() else ""
    saved_isp_org = str(r["ai_last_isp_org"] or "") if "ai_last_isp_org" in r.keys() else ""

    ip_score = _compute_ip_score(
        plat_key=plat_key,
        has_proxy=has_proxy,
        proxy_status=str(r["proxy_status"] or ""),
        country=str(r["proxy_country"] or ""),
        ip_type=saved_ip_type,
        ip_lock=ip_lock,
        ip_drifted=ip_drifted,
        has_conflict=has_conflict,
        latency_ms=r["proxy_latency"],
    )
    fp_score = _compute_fp_score(
        plat_key=plat_key,
        webrtc_ok=webrtc_ok,
        persona_ok=persona_ok,
        cross_os=cross_os,
        locale_ok=locale_ok,
        fp_mode=fp_mode,
        platform_window_count=platform_window_count,
        hardware_concurrency=int(r["chromium_hardware_concurrency"] or 8),
        device_memory=int(r["chromium_device_memory"] or 8),
        geolocation=str(r["geolocation"] or "auto"),
    )
    total_score = round(ip_score * 0.55 + fp_score * 0.45)
    score_tier, score_label = _score_tier_meta(total_score)

    return {
        "stability_score": score,
        "ip_score": ip_score,
        "fp_score": fp_score,
        "total_score": total_score,
        "score_tier": score_tier,
        "score_label": score_label,
        "ip_type": saved_ip_type or "unknown",
        "isp_org": saved_isp_org,
        "stability_grade": grade,
        "stability_label": grade_label,
        "needs_harden": needs_harden,
        "webrtc_ok": webrtc_ok,
        "webrtc_policy": webrtc,
        "persona_ok": persona_ok,
        "locale_ok": locale_ok,
        "fp_mode": fp_mode,
        "fp_mode_label": "纯净真机（防降智）" if fp_mode == "pure_native" else "微噪隔离（多号防关联）",
        "hardware_short": hw_short,
        "ip_lock": ip_lock,
        "locked_exit_ip": locked_ip,
        "ip_drifted": ip_drifted,
        "shared_ip_conflict": has_conflict,
        "issues": issues,
    }


def list_dashboard(platform: str = "all", grade_filter: str = "all") -> dict[str, Any]:
    with db.session() as conn:
        _ensure_ai_table(conn)
        rows = conn.execute(
            """
            SELECT p.*,
                   g.name AS group_name,
                   px.name AS proxy_name,
                   px.protocol AS proxy_protocol,
                   px.host AS proxy_host,
                   px.port AS proxy_port,
                   px.exit_ip AS proxy_exit_ip,
                   px.country AS proxy_country,
                   px.status AS proxy_status,
                   px.latency_ms AS proxy_latency,
                   aw.platform AS ai_platform,
                   aw.fp_mode AS ai_fp_mode,
                   aw.ip_lock AS ai_ip_lock,
                   aw.locked_exit_ip AS ai_locked_exit_ip,
                   aw.hardware_label AS ai_hardware_label,
                   aw.last_ip_type AS ai_last_ip_type,
                   aw.last_isp_org AS ai_last_isp_org
              FROM profiles p
              LEFT JOIN groups g ON g.id = p.group_id
              LEFT JOIN proxies px ON px.id = p.proxy_id
              LEFT JOIN ai_web_guards aw ON aw.profile_id = p.id
             ORDER BY CASE WHEN p.sort_order > 0 THEN 0 ELSE 1 END, p.sort_order ASC, p.created_at ASC, p.id ASC
            """
        ).fetchall()

    ai_candidates: list[tuple[sqlite3.Row, str, list[str]]] = []
    counts_by_plat = {k: 0 for k in AI_WEB_KEYS}

    for r in rows:
        plats = social_accounts.parse_platforms(r["social_platform"] or "")
        ai_plats = [k for k in plats if k in AI_WEB_CATALOG]
        has_aw_row = bool(r["ai_platform"])
        if not ai_plats and not has_aw_row:
            continue
        plat_key = _primary_ai_platform(r["social_platform"] or "", r["ai_platform"] or "")
        for ak in (ai_plats or [plat_key]):
            if ak in counts_by_plat:
                counts_by_plat[ak] += 1
        ai_candidates.append((r, plat_key, ai_plats or [plat_key]))

    # Detect same-platform proxy / exit_ip sharing across AI windows
    windows: list[dict[str, Any]] = []
    for r, plat_key, ai_plats in ai_candidates:
        peers: list[str] = []
        if r["proxy_id"]:
            my_ip = str(r["proxy_exit_ip"] or "").strip()
            for other_r, other_plat, other_plats in ai_candidates:
                if other_r["id"] == r["id"] or not other_r["proxy_id"]:
                    continue
                if plat_key != other_plat and plat_key not in other_plats:
                    continue
                other_ip = str(other_r["proxy_exit_ip"] or "").strip()
                if other_r["proxy_id"] == r["proxy_id"] or (my_ip and other_ip and my_ip == other_ip):
                    peers.append(str(other_r["name"]))

        audit = _audit_row(r, plat_key, peers, platform_window_count=counts_by_plat.get(plat_key, 1))

        if platform and platform != "all" and plat_key != platform and platform not in ai_plats:
            continue
        if grade_filter in ("hardened", "healthy") and audit["stability_grade"] != "hardened":
            continue
        if grade_filter in ("needs_proxy", "warn") and audit["stability_grade"] != "needs_proxy":
            continue
        if grade_filter == "at_risk" and audit["stability_grade"] != "at_risk":
            continue

        cat = AI_WEB_CATALOG[plat_key]
        windows.append(
            {
                "profile_id": r["id"],
                "name": r["name"],
                "status": r["status"],
                "hibernated": bool(r["hibernated_at"]),
                "platform": plat_key,
                "platform_label": cat["label"],
                "platform_icon": cat["icon"],
                "platforms": ai_plats,
                "browser_language": r["browser_language"] or "en-US",
                "browser_timezone": r["browser_timezone"] or "跟随代理",
                "group_name": r["group_name"] or "",
                "proxy_id": r["proxy_id"] or "",
                "proxy_name": r["proxy_name"] or "",
                "proxy_exit_ip": r["proxy_exit_ip"] or "",
                "proxy_country": r["proxy_country"] or "",
                "proxy_host": r["proxy_host"] or "",
                "proxy_port": r["proxy_port"] or 0,
                "proxy_protocol": r["proxy_protocol"] or "",
                "proxy_latency": r["proxy_latency"],
                **audit,
            }
        )

    catalog_out = [
        {**meta, "count": counts_by_plat.get(key, 0)}
        for key, meta in AI_WEB_CATALOG.items()
    ]
    return {
        "catalog": catalog_out,
        "total_count": sum(counts_by_plat.values()),
        "windows": windows,
    }
