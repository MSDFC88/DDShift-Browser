"""Chromium fingerprint preset preview, generation, and profile randomization routes."""

from __future__ import annotations

import json
from uuid import uuid4

from fastapi import APIRouter, Body, HTTPException

from ...core import chromium_presets, db, default_browser, launcher
from ...core.profile_helpers import (
    _preview_from_fields,
    get_profile_row,
    serialize_profile,
)
from ...core.schemas import ChromiumPresetRequest, PresetPreviewRequest
from .common import _check_merged_window, _draft_cutoff

router = APIRouter()


@router.post("/api/v1/profile-preset-preview")
def preview_profile_preset(payload: PresetPreviewRequest):
    resolved_os = chromium_presets.resolve_os_family(payload.os)
    key = (str(payload.draft_id), resolved_os)
    with db.session() as conn:
        conn.execute("DELETE FROM profile_preset_drafts WHERE created_at < ?", (_draft_cutoff(),))
        row = conn.execute("SELECT * FROM profile_preset_drafts WHERE id=? AND os=?", key).fetchone()
        preset = json.loads(row["preset"]) if row else {}
        # The requested build is part of the snapshot. Old drafts without a
        # recorded version are regenerated when the user explicitly previews.
        if preset.get("chromium_version") != payload.chromium_version:
            existing_hw = chromium_presets.load_existing_hardware_signatures(
                conn,
                include_drafts=True,
                exclude_draft_id=key[0],
            )
            preset = chromium_presets.generate_chromium_preset(
                resolved_os,
                chromium_version=payload.chromium_version,
                exclude_signatures=existing_hw or None,
            )
            preset["chromium_version"] = payload.chromium_version
            conn.execute(
                "INSERT INTO profile_preset_drafts(id, os, preset, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(id, os) DO UPDATE SET preset=excluded.preset, created_at=excluded.created_at",
                (*key, json.dumps(preset, ensure_ascii=False), db.now()),
            )
            row = None
        # Selecting a cached platform must also make it current. Keep the
        # original expiry time and let clients guard against a stale tab.
        selection_id = (row and row["selection_id"]) or str(uuid4())
        conn.execute(
            "UPDATE profile_preset_drafts SET selection_id=CASE WHEN os=? THEN ? END WHERE id=?",
            (resolved_os, selection_id, key[0]),
        )
    return {
        "data": {
            "draft_id": key[0],
            "preset": {**preset, "preset_selection_id": selection_id},
            "preview": _preview_from_fields(preset),
        }
    }


@router.post("/api/v1/chromium/fingerprint-preset")
def create_chromium_fingerprint_preset(payload: ChromiumPresetRequest = Body(default_factory=ChromiumPresetRequest)):
    px_country = ""
    px_timezone = ""
    px_exit_ip = ""
    exclude_counts: dict[str, int] = {}
    with db.session() as conn:
        if payload.proxy_id:
            p_geo = conn.execute("SELECT country, timezone, exit_ip FROM proxies WHERE id=?", (payload.proxy_id,)).fetchone()
            if p_geo is not None:
                px_country = p_geo["country"] or ""
                px_timezone = p_geo["timezone"] or ""
                px_exit_ip = p_geo["exit_ip"] or ""
        if payload.avoid_existing:
            exclude_counts = chromium_presets.load_existing_hardware_signatures(conn)
    for sig in payload.exclude_signatures:
        if sig:
            exclude_counts[sig] = exclude_counts.get(sig, 0) + 1
    try:
        preset = chromium_presets.generate_chromium_preset(
            payload.os_family,
            chromium_version=payload.chromium_version,
            seed=payload.seed,
            proxy_country=px_country,
            proxy_timezone=px_timezone,
            proxy_exit_ip=px_exit_ip,
            exclude_signatures=exclude_counts or None,
            min_window_size=payload.min_window_size,
            noise_mode=payload.noise_mode or "stealth",
            ua_versions=payload.ua_versions or None,
        )
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "INVALID_PRESET_REQUEST", "message": str(exc)}) from exc
    return {"data": preset}


@router.post("/api/v1/profiles/{profile_id}/randomize-chromium")
def randomize_chromium_profile(
    profile_id: str,
    payload: ChromiumPresetRequest = Body(default_factory=ChromiumPresetRequest),
):
    row = get_profile_row(profile_id)
    if default_browser.is_protected_personal_profile(profile_id):
        raise HTTPException(
            422,
            detail={"code": "PERSONAL_BROWSER_NATIVE", "message": "个人浏览器使用本机真实环境，不支持生成指纹画像"},
        )
    px_country = ""
    px_timezone = ""
    px_exit_ip = ""
    exclude_counts: dict[str, int] = {}
    bound_proxy_id = payload.proxy_id or row["proxy_id"]
    with db.session() as conn:
        if bound_proxy_id:
            p_geo = conn.execute("SELECT country, timezone, exit_ip FROM proxies WHERE id=?", (bound_proxy_id,)).fetchone()
            if p_geo is not None:
                px_country = p_geo["country"] or ""
                px_timezone = p_geo["timezone"] or ""
                px_exit_ip = p_geo["exit_ip"] or ""
        if payload.avoid_existing:
            exclude_counts = chromium_presets.load_existing_hardware_signatures(conn)
    for sig in payload.exclude_signatures:
        if sig:
            exclude_counts[sig] = exclude_counts.get(sig, 0) + 1
    existing_canvas = bool(row["chromium_canvas_noise"])
    existing_audio = bool(row["chromium_audio_noise"])
    eff_noise_mode = payload.noise_mode or ("isolation" if (existing_canvas or existing_audio) else "stealth")
    try:
        preset = chromium_presets.generate_chromium_preset(
            payload.os_family,
            chromium_version=row["chromium_version"],
            seed=payload.seed,
            proxy_country=px_country,
            proxy_timezone=px_timezone,
            proxy_exit_ip=px_exit_ip,
            exclude_signatures=exclude_counts or None,
            noise_mode=eff_noise_mode,
            ua_versions=payload.ua_versions or None,
        )
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "INVALID_PRESET_REQUEST", "message": str(exc)}) from exc
    changes = {k: preset[k] for k in chromium_presets.PRESET_FIELDS}
    if payload.noise_mode is None:
        changes["chromium_canvas_noise"] = existing_canvas
        changes["chromium_audio_noise"] = existing_audio
    row_locale_auto = int(row["locale_auto"]) if "locale_auto" in row.keys() and row["locale_auto"] is not None else 1
    if row_locale_auto == 0:
        changes.pop("browser_language", None)
        changes.pop("browser_timezone", None)
    if row["geolocation"] in ("blocked", "custom"):
        changes.pop("geolocation", None)
    # Preserve the existing WebRTC policy and User-Agent unless the target OS family changes.
    # Randomizing must never silently flip a direct profile from standard WebRTC to proxy or
    # replace an empty/custom UA on same-OS profiles.
    existing_platform = str(row["chromium_platform"] or "").strip()
    existing_os_family = (
        chromium_presets.infer_os_family(existing_platform)
        or chromium_presets.infer_os_family(str(row["chromium_user_agent"] or ""))
        or chromium_presets.host_platform.family
    )
    changes.pop("webrtc_policy", None)
    ua_kernel_matched = bool(payload.ua_versions and preset.get("ua_version_matched_kernel"))
    if ua_kernel_matched and preset.get("matched_chromium_version"):
        changes["chromium_version"] = str(preset["matched_chromium_version"])
    elif str(preset.get("os_family") or "") == existing_os_family:
        changes.pop("chromium_user_agent", None)
    _check_merged_window(row, changes)
    with db.session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if row["status"] == "running" or launcher._active_session(conn, profile_id):
            raise HTTPException(409, detail={"code": "PROFILE_RUNNING", "message": "请先关闭环境再重新生成画像"})
        changes.update(locale_auto=row_locale_auto, updated_at=db.now())
        assignments = ", ".join(f"{key}=?" for key in changes)
        if conn.execute(
            f"UPDATE profiles SET {assignments} WHERE id=? AND updated_at=?",
            (*changes.values(), profile_id, row["updated_at"]),
        ).rowcount == 0:
            raise HTTPException(409, detail={"code": "PROFILE_CHANGED", "message": "环境设置已变更，请刷新后重试。"})
    db.log("profile.randomize_chromium", profile_id, {"template": preset["template_label"]})
    return {"data": serialize_profile(get_profile_row(profile_id))}


@router.post("/api/v1/profiles/{profile_id}/reset-fingerprint")
def reset_fingerprint(
    profile_id: str,
    payload: ChromiumPresetRequest = Body(default_factory=ChromiumPresetRequest),
):
    """重新生成 DDShift Chromium 自洽指纹画像（Cookie 与登录态保留）。"""
    return randomize_chromium_profile(profile_id, payload)
