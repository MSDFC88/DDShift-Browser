"""Profile duplication, custom display ordering, and daily task check-in routes."""

from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request

from ...core import chromium_presets, config, db, default_browser, security
from ...core.profile_helpers import (
    _set_profile_module,
    get_profile_row,
    new_id,
    serialize_profile,
)
from ...core.schemas import (
    DuplicateProfileRequest,
    ProfileMoveRequest,
    ProfileReorderRequest,
)

router = APIRouter()


@router.post("/api/v1/profiles/{profile_id}/duplicate")
def duplicate_profile(
    profile_id: str,
    randomize_hardware: bool = False,
    payload: DuplicateProfileRequest | None = Body(default=None),
):
    new_profile_id = new_id("pf")
    user_data_dir = config.PROFILES_DIR / new_profile_id
    ts = db.now()
    do_randomize_hw = bool(randomize_hardware or (payload is not None and payload.randomize_hardware))
    req_os = (payload.os_family if payload is not None else None) or ""
    with ExitStack() as cleanup:
        with db.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM profiles WHERE id=?", (profile_id,)).fetchone()
            if row is None:
                raise HTTPException(404, detail={"code": "PROFILE_NOT_FOUND", "message": "环境不存在"})
            hw_platform = row["chromium_platform"]
            hw_webgl = row["chromium_webgl"]
            hw_screen = row["chromium_screen"]
            hw_window = row["browser_window_size"]
            hw_cores = row["chromium_hardware_concurrency"]
            hw_mem = row["chromium_device_memory"]
            hw_ua = row["chromium_user_agent"]
            if do_randomize_hw:
                inferred_os = (
                    (row["chromium_platform"] or "").partition(":")[0]
                    if (row["chromium_platform"] or "")
                    else "auto"
                )
                target_os = req_os or (inferred_os if inferred_os in ("macos", "windows", "linux", "android", "ios") else "auto")
                existing_hw = chromium_presets.load_existing_hardware_signatures(conn)
                try:
                    preset = chromium_presets.generate_chromium_preset(
                        target_os,
                        chromium_version=row["chromium_version"] or "",
                        exclude_signatures=existing_hw or None,
                    )
                except ValueError as exc:
                    raise HTTPException(422, detail={"code": "INVALID_PRESET_REQUEST", "message": str(exc)}) from exc
                hw_platform = preset["chromium_platform"]
                hw_webgl = preset["chromium_webgl"]
                hw_screen = preset["chromium_screen"]
                hw_window = preset["browser_window_size"]
                hw_cores = int(preset["chromium_hardware_concurrency"])
                hw_mem = int(preset["chromium_device_memory"])
                if preset.get("cross_os_simulated"):
                    hw_ua = preset["chromium_user_agent"]
                elif hw_ua and chromium_presets.compatibility_error(
                    hw_platform, hw_webgl, hardware_concurrency=hw_cores, user_agent=hw_ua
                ):
                    hw_ua = ""
            if error := chromium_presets.compatibility_error(
                hw_platform,
                hw_webgl,
                hardware_concurrency=int(hw_cores or 0),
                user_agent=hw_ua or "",
            ):
                raise HTTPException(422, detail={"code": "INCOMPATIBLE_PRESET", "message": error})
            row_locale_auto = int(row["locale_auto"]) if "locale_auto" in row.keys() and row["locale_auto"] is not None else 1
            name = db.available_profile_name(conn, row["name"], " 副本")
            conn.execute(
                "INSERT INTO profiles(id, name, group_id, proxy_id, tags, remark, os, "
                "fingerprint, user_data_dir, headless, status, created_at, updated_at, engine, chromium_version, local_fonts, media_capture, "
                "geolocation, geolocation_latitude, geolocation_longitude, geolocation_accuracy, webrtc_policy, webrtc_public_ip, "
                "startup_page, startup_urls, block_images, chromium_js_heap_mb, chromium_mute_audio, chromium_renderer_limit, "
                "chromium_hardware_concurrency, chromium_device_memory, "
                "browser_language, browser_timezone, locale_auto, browser_window_size, chromium_screen, chromium_platform, chromium_webgl, chromium_canvas_noise, chromium_audio_noise, chromium_speech_factory_only, chromium_do_not_track, chromium_gpu_mode, chromium_user_agent, "
                "preview_platform, preview_platform_version, preview_architecture, canvas_readback, webgl_debug_info, hardware_reporting, badge_text, badge_color) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (new_profile_id, name, row["group_id"], row["proxy_id"], row["tags"], row["remark"], "native",
                 "{}", str(user_data_dir), row["headless"], ts, ts,
                 "chromium", row["chromium_version"], row["local_fonts"], row["media_capture"], row["geolocation"],
                 row["geolocation_latitude"], row["geolocation_longitude"], row["geolocation_accuracy"], row["webrtc_policy"],
                 row["webrtc_public_ip"] if "webrtc_public_ip" in row.keys() else "",
                 row["startup_page"], row["startup_urls"], row["block_images"], row["chromium_js_heap_mb"], row["chromium_mute_audio"],
                 row["chromium_renderer_limit"], hw_cores, hw_mem,
                 row["browser_language"], row["browser_timezone"], row_locale_auto, hw_window,
                 hw_screen, hw_platform, hw_webgl, row["chromium_canvas_noise"], row["chromium_audio_noise"], row["chromium_speech_factory_only"] if "chromium_speech_factory_only" in row.keys() else 0,
                 row["chromium_do_not_track"] if "chromium_do_not_track" in row.keys() else "default",
                 row["chromium_gpu_mode"] if "chromium_gpu_mode" in row.keys() else "default",
                 hw_ua, row["preview_platform"], row["preview_platform_version"], row["preview_architecture"],
                 row["canvas_readback"], row["webgl_debug_info"], row["hardware_reporting"],
                 row["badge_text"] if "badge_text" in row.keys() else "",
                 row["badge_color"] if "badge_color" in row.keys() else ""),
            )
            user_data_dir.mkdir(mode=0o700)
            cleanup.callback(user_data_dir.rmdir)
        cleanup.pop_all()
    with db.session() as conn:
        src = conn.execute("SELECT module FROM profile_modules WHERE profile_id=?", (profile_id,)).fetchone()
        _set_profile_module(conn, new_profile_id, src["module"] if src else "")
        conn.execute(
            "INSERT OR IGNORE INTO profile_extensions(profile_id, ext_id) "
            "SELECT ?, ext_id FROM profile_extensions WHERE profile_id=?",
            (new_profile_id, profile_id),
        )
        next_ord = int(conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM profiles").fetchone()[0])
        conn.execute("UPDATE profiles SET sort_order=? WHERE id=?", (next_ord, new_profile_id))
    db.log("profile.duplicate", new_profile_id, {"from": profile_id, "randomize_hardware": do_randomize_hw})
    return {"data": serialize_profile(get_profile_row(new_profile_id))}


@router.post("/api/v1/profiles/reorder")
def reorder_profiles(payload: ProfileReorderRequest, request: Request):
    """Persist custom display order (序号) for profiles; supports reordering either all or a visible subset."""
    ok_acl, acl_code, acl_msg = security.check_profile_acl(getattr(request.state, "auth", None), payload.ids)
    if not ok_acl:
        raise HTTPException(403, detail={"code": acl_code, "message": acl_msg, "required_scope": "profile-acl"})
    with db.session() as conn:
        rows = conn.execute(
            "SELECT id FROM profiles WHERE id != ? "
            "ORDER BY CASE WHEN sort_order > 0 THEN 0 ELSE 1 END, sort_order ASC, created_at ASC, id ASC",
            (default_browser.DEFAULT_BROWSER_ID,),
        ).fetchall()
        current_order = [str(r["id"]) for r in rows]
        existing_set = set(current_order)
        requested: list[str] = []
        seen: set[str] = set()
        for pid in payload.ids:
            pid_s = str(pid).strip()
            if pid_s in existing_set and pid_s not in seen:
                seen.add(pid_s)
                requested.append(pid_s)
        if not requested:
            return {"data": {"order": current_order}}
        # Replace only the slots occupied by `requested` so filtered/paginated drags keep other rows in place.
        req_set = set(requested)
        req_iter = iter(requested)
        new_order = [next(req_iter) if pid in req_set else pid for pid in current_order]
        for idx, pid in enumerate(new_order, start=1):
            conn.execute("UPDATE profiles SET sort_order=? WHERE id=?", (idx, pid))
    db.log("profile.reorder", None, {"count": len(requested)})
    return {"data": {"order": new_order}}


@router.post("/api/v1/profiles/{profile_id}/move")
def move_profile_position(profile_id: str, payload: ProfileMoveRequest, request: Request):
    """Move a single profile directly to a 1-based display sequence position (clamped to 1..N)."""
    ok_acl, acl_code, acl_msg = security.check_profile_acl(getattr(request.state, "auth", None), [profile_id])
    if not ok_acl:
        raise HTTPException(403, detail={"code": acl_code, "message": acl_msg, "required_scope": "profile-acl"})
    if profile_id == default_browser.DEFAULT_BROWSER_ID:
        raise HTTPException(404, detail={"code": "PROFILE_NOT_FOUND", "message": "环境不存在"})
    with db.session() as conn:
        rows = conn.execute(
            "SELECT id FROM profiles WHERE id != ? "
            "ORDER BY CASE WHEN sort_order > 0 THEN 0 ELSE 1 END, sort_order ASC, created_at ASC, id ASC",
            (default_browser.DEFAULT_BROWSER_ID,),
        ).fetchall()
        current_order = [str(r["id"]) for r in rows]
        if profile_id not in current_order:
            raise HTTPException(404, detail={"code": "PROFILE_NOT_FOUND", "message": "环境不存在"})
        without = [pid for pid in current_order if pid != profile_id]
        target_idx = max(0, min(len(without), int(payload.position) - 1))
        without.insert(target_idx, profile_id)
        for idx, pid in enumerate(without, start=1):
            conn.execute("UPDATE profiles SET sort_order=? WHERE id=?", (idx, pid))
    db.log("profile.reorder", profile_id, {"position": target_idx + 1, "total": len(without)})
    return {"data": {"id": profile_id, "position": target_idx + 1, "total": len(without)}}


def _local_day_utc_bounds(tz_offset_minutes: int | None) -> tuple[datetime, datetime]:
    """Return ``[start_utc, end_utc)`` for the caller's local calendar day.

    ``tz_offset_minutes`` follows JS ``Date.prototype.getTimezoneOffset()`` convention
    (UTC - local, e.g. ``-480`` for UTC+8). Falls back to host local timezone when omitted.
    """
    now_utc = datetime.now(timezone.utc)
    if tz_offset_minutes is None:
        local_now = now_utc.astimezone()
        tzinfo = local_now.tzinfo or timezone.utc
    else:
        clamped = max(-840, min(840, int(tz_offset_minutes)))
        tzinfo = timezone(timedelta(minutes=-clamped))
        local_now = now_utc.astimezone(tzinfo)
    day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    return day_start.astimezone(timezone.utc), day_end.astimezone(timezone.utc)


def _parse_utc_timestamp(raw: str | None) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


@router.patch("/api/v1/profiles/{profile_id}/daily-check")
def set_profile_daily_check(profile_id: str, request: Request, payload: dict[str, Any] = Body(...)):
    ok_acl, acl_code, acl_msg = security.check_profile_acl(getattr(request.state, "auth", None), [profile_id])
    if not ok_acl:
        raise HTTPException(403, detail={"code": acl_code, "message": acl_msg, "required_scope": "profile-acl"})
    checked = bool((payload or {}).get("checked", True))
    ts = db.now()
    checked_at = ts if checked else None
    with db.session() as conn:
        cur = conn.execute(
            "UPDATE profiles SET task_checked_at=?, updated_at=? WHERE id=?",
            (checked_at, ts, profile_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, detail={"code": "PROFILE_NOT_FOUND", "message": "环境不存在"})
    return {"data": serialize_profile(get_profile_row(profile_id))}


@router.post("/api/v1/profiles/daily-check/batch")
def batch_profile_daily_check(request: Request, payload: dict[str, Any] = Body(...)):
    body = payload or {}
    raw_ids = body.get("ids")
    ids = [str(x).strip() for x in raw_ids if str(x).strip()] if isinstance(raw_ids, list) else []
    if not ids:
        raise HTTPException(422, detail={"code": "EMPTY_IDS", "message": "请至少选择 1 个环境"})
    if len(ids) > 5000:
        raise HTTPException(422, detail={"code": "BATCH_TOO_LARGE", "message": "一次最多操作 5000 个环境"})
    ok_acl, acl_code, acl_msg = security.check_profile_acl(getattr(request.state, "auth", None), ids)
    if not ok_acl:
        raise HTTPException(403, detail={"code": acl_code, "message": acl_msg, "required_scope": "profile-acl"})
    checked = bool(body.get("checked", True))
    ts = db.now()
    checked_at = ts if checked else None
    updated = 0
    with db.session() as conn:
        for pid in ids:
            cur = conn.execute(
                "UPDATE profiles SET task_checked_at=?, updated_at=? WHERE id=?",
                (checked_at, ts, pid),
            )
            updated += int(cur.rowcount or 0)
    db.log("profile.daily_check_batch", None, {"checked": checked, "updated": updated})
    return {"data": {"updated": updated, "checked": checked, "task_checked_at": checked_at}}


@router.post("/api/v1/profiles/daily-check/clear-today")
def clear_today_profile_daily_checks(request: Request, payload: dict[str, Any] | None = Body(default=None)):
    body = payload or {}
    tz_raw = body.get("tz_offset_minutes")
    tz_offset = int(tz_raw) if isinstance(tz_raw, (int, float)) and not isinstance(tz_raw, bool) else None
    day_start, day_end = _local_day_utc_bounds(tz_offset)
    auth_ctx = getattr(request.state, "auth", None)
    allowed = security.allowed_profile_ids_for_auth(auth_ctx)
    agent_hdr = request.headers.get("x-ddshift-agent", "").strip()
    blocked_ai = security.blocked_ai_profile_ids() if security.is_external_ai_caller(auth_ctx, agent_hdr) else frozenset()
    ts = db.now()
    cleared_ids: list[str] = []
    with db.session() as conn:
        rows = conn.execute(
            "SELECT id, task_checked_at FROM profiles WHERE task_checked_at IS NOT NULL AND task_checked_at != ''"
        ).fetchall()
        for row in rows:
            pid = str(row["id"])
            if allowed is not None and pid not in allowed:
                continue
            if blocked_ai and pid in blocked_ai:
                continue
            dt = _parse_utc_timestamp(row["task_checked_at"])
            if dt is not None and day_start <= dt < day_end:
                cleared_ids.append(pid)
        for pid in cleared_ids:
            conn.execute(
                "UPDATE profiles SET task_checked_at=NULL, updated_at=? WHERE id=?",
                (ts, pid),
            )
    db.log("profile.daily_check_clear_today", None, {"cleared": len(cleared_ids)})
    return {"data": {"cleared": len(cleared_ids), "ids": cleared_ids}}
