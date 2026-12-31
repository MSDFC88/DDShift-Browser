"""Batch profile operations and Default Main Browser management routes."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ...core import db, default_browser, launcher, recycle, security
from ...core.profile_helpers import (
    _normalize_modules,
    _set_profile_module,
    raise_launch_error,
)
from ...core.schemas import BatchRequest

router = APIRouter()


@router.post("/api/v1/profiles/batch")
def batch_profiles(payload: BatchRequest, request: Request):
    auth_ctx = getattr(request.state, "auth", None)
    agent_hdr = request.headers.get("x-ddshift-agent", "").strip()
    is_ext_ai = security.is_external_ai_caller(auth_ctx, agent_hdr)
    if payload.apply_all and payload.action == "noise":
        allowed = security.allowed_profile_ids_for_auth(auth_ctx)
        if allowed or (is_ext_ai and security.blocked_ai_profile_ids()):
            raise HTTPException(
                403,
                detail={
                    "code": "PROFILE_ACL_DENIED",
                    "message": "受限令牌或存在防 AI 保护锁窗口时不支持全量存量环境修改，请显式传入授权范围内的环境 ID",
                    "required_scope": "profile-acl",
                },
            )
    else:
        ok_acl, acl_code, acl_msg = security.check_profile_acl(auth_ctx, payload.ids)
        if not ok_acl:
            raise HTTPException(403, detail={"code": acl_code, "message": acl_msg, "required_scope": "profile-acl"})
    action = payload.action
    if action not in ("launch", "stop", "delete", "trash", "move", "module", "tag", "startup", "noise"):
        raise HTTPException(422, detail={"code": "INVALID_ACTION", "message": "不支持的操作"})
    max_batch = 500 if action in ("launch", "stop") else 5000
    if not payload.apply_all and len(payload.ids) > max_batch:
        raise HTTPException(422, detail={"code": "BATCH_TOO_LARGE", "message": f"一次最多操作 {max_batch} 个环境"})

    results: list[dict[str, Any]] = []
    running_affected = 0

    if action == "launch":
        workers = max(1, int(db.get_setting("batch_concurrency", 5)))

        def run(profile_id: str) -> dict[str, Any]:
            try:
                launcher.launch(profile_id)
                return {"id": profile_id, "ok": True}
            except launcher.LaunchError as exc:
                return {"id": profile_id, "ok": False, "error": {"code": exc.code, "message": exc.message}}
            except Exception as exc:  # noqa: BLE001
                return {"id": profile_id, "ok": False, "error": {"code": "INTERNAL", "message": str(exc)}}

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(run, payload.ids))

    elif action == "stop":
        for profile_id in payload.ids:
            with db.session() as conn:
                session = conn.execute(
                    "SELECT id FROM sessions WHERE profile_id=? AND state IN ('starting','running','stopping') "
                    "ORDER BY started_at DESC LIMIT 1",
                    (profile_id,),
                ).fetchone()
            if session is None:
                results.append({"id": profile_id, "ok": False,
                                "error": {"code": "NOT_RUNNING", "message": "该环境未在运行"}})
                continue
            try:
                launcher.stop(session["id"])
                results.append({"id": profile_id, "ok": True})
            except launcher.LaunchError as exc:
                results.append({"id": profile_id, "ok": False,
                                "error": {"code": exc.code, "message": exc.message}})

    elif action == "move":
        target_gid = (payload.group_id or "").strip() or None
        with db.session() as conn:
            if target_gid and not conn.execute("SELECT 1 FROM groups WHERE id=?", (target_gid,)).fetchone():
                raise HTTPException(404, detail={"code": "GROUP_NOT_FOUND", "message": "目标分组不存在"})
            for profile_id in payload.ids:
                cur = conn.execute(
                    "UPDATE profiles SET group_id=?, updated_at=? WHERE id=?",
                    (target_gid, db.now(), profile_id),
                )
                if cur.rowcount > 0:
                    results.append({"id": profile_id, "ok": True, "affected": cur.rowcount})
                else:
                    results.append({
                        "id": profile_id,
                        "ok": False,
                        "affected": 0,
                        "error": {"code": "PROFILE_NOT_FOUND", "message": "环境不存在或已移除"},
                    })

    elif action == "module":
        target_module = _normalize_modules(payload.modules, payload.module)
        with db.session() as conn:
            for profile_id in payload.ids:
                exists = conn.execute("SELECT 1 FROM profiles WHERE id=?", (profile_id,)).fetchone()
                if exists is None:
                    results.append({
                        "id": profile_id,
                        "ok": False,
                        "affected": 0,
                        "error": {"code": "PROFILE_NOT_FOUND", "message": "环境不存在或已移除"},
                    })
                    continue
                _set_profile_module(conn, profile_id, target_module)
                results.append({"id": profile_id, "ok": True, "affected": 1})

    elif action == "tag":
        tag_mode = payload.tag_mode or "replace"
        incoming_tags = [str(t).strip() for t in (payload.tags or []) if str(t).strip()]
        with db.session() as conn:
            for profile_id in payload.ids:
                row = conn.execute("SELECT tags FROM profiles WHERE id=?", (profile_id,)).fetchone()
                if row is None:
                    results.append({
                        "id": profile_id,
                        "ok": False,
                        "affected": 0,
                        "error": {"code": "PROFILE_NOT_FOUND", "message": "环境不存在或已移除"},
                    })
                    continue
                if tag_mode == "clear":
                    next_tags: list[str] = []
                elif tag_mode == "append":
                    try:
                        existing_tags = json.loads(row["tags"] or "[]")
                        if not isinstance(existing_tags, list):
                            existing_tags = []
                    except json.JSONDecodeError:
                        existing_tags = []
                    next_tags = list(dict.fromkeys([*(str(x).strip() for x in existing_tags if str(x).strip()), *incoming_tags]))
                else:
                    next_tags = list(dict.fromkeys(incoming_tags))
                conn.execute(
                    "UPDATE profiles SET tags=?, updated_at=? WHERE id=?",
                    (json.dumps(next_tags, ensure_ascii=False), db.now(), profile_id),
                )
                results.append({"id": profile_id, "ok": True, "affected": 1})

    elif action == "startup":
        page_mode = (payload.startup_page or "").strip()
        if page_mode not in ("default", "dashboard", "blank", "restore", "custom"):
            raise HTTPException(422, detail={"code": "INVALID_STARTUP_PAGE", "message": "请选择有效的启动页模式"})
        urls = list(payload.startup_urls or []) if page_mode == "custom" else []
        if page_mode == "custom" and not urls:
            raise HTTPException(422, detail={"code": "MISSING_STARTUP_URLS", "message": "指定启动网址模式请至少填写一个有效网址（http:// 或 https://）"})
        urls_json = json.dumps(urls, ensure_ascii=False)
        with db.session() as conn:
            for profile_id in payload.ids:
                cur = conn.execute(
                    "UPDATE profiles SET startup_page=?, startup_urls=?, updated_at=? WHERE id=?",
                    (page_mode, urls_json, db.now(), profile_id),
                )
                if cur.rowcount > 0:
                    results.append({"id": profile_id, "ok": True, "affected": cur.rowcount})
                else:
                    results.append({
                        "id": profile_id,
                        "ok": False,
                        "affected": 0,
                        "error": {"code": "PROFILE_NOT_FOUND", "message": "环境不存在或已移除"},
                    })

    elif action == "noise":
        if payload.noise_mode == "stealth":
            target_canvas: int | None = 0
            target_audio: int | None = 0
        elif payload.noise_mode == "isolation":
            target_canvas = 1
            target_audio = 1
        elif payload.chromium_canvas_noise is not None or payload.chromium_audio_noise is not None:
            target_canvas = int(bool(payload.chromium_canvas_noise)) if payload.chromium_canvas_noise is not None else None
            target_audio = int(bool(payload.chromium_audio_noise)) if payload.chromium_audio_noise is not None else None
        else:
            raise HTTPException(
                422,
                detail={
                    "code": "INVALID_NOISE_MODE",
                    "message": "请指定 noise_mode（stealth / isolation）或噪声开关字段",
                },
            )
        enabling_any_noise = bool(target_canvas) or bool(target_audio)
        ts_now = db.now()
        with db.session() as conn:
            active_pids = {
                str(r["profile_id"])
                for r in conn.execute(
                    "SELECT DISTINCT profile_id FROM sessions WHERE state IN ('starting','running','stopping')"
                ).fetchall()
            }
            if payload.apply_all:
                rows = conn.execute(
                    "SELECT id, status, chromium_canvas_noise, chromium_audio_noise FROM profiles ORDER BY created_at ASC"
                ).fetchall()
                for row in rows:
                    pid = str(row["id"])
                    if pid == "pf_default_personal" and enabling_any_noise:
                        continue
                    next_c = target_canvas if target_canvas is not None else int(row["chromium_canvas_noise"] or 0)
                    next_a = target_audio if target_audio is not None else int(row["chromium_audio_noise"] or 0)
                    conn.execute(
                        "UPDATE profiles SET chromium_canvas_noise=?, chromium_audio_noise=?, updated_at=? WHERE id=?",
                        (next_c, next_a, ts_now, pid),
                    )
                    is_run = row["status"] == "running" or pid in active_pids
                    if is_run:
                        running_affected += 1
                    results.append({"id": pid, "ok": True, "affected": 1, "running": is_run})
            else:
                for profile_id in payload.ids:
                    row = conn.execute(
                        "SELECT id, status, chromium_canvas_noise, chromium_audio_noise FROM profiles WHERE id=?",
                        (profile_id,),
                    ).fetchone()
                    if row is None:
                        results.append({
                            "id": profile_id,
                            "ok": False,
                            "affected": 0,
                            "error": {"code": "PROFILE_NOT_FOUND", "message": "环境不存在或已移除"},
                        })
                        continue
                    if profile_id == "pf_default_personal" and enabling_any_noise:
                        results.append({
                            "id": profile_id,
                            "ok": False,
                            "affected": 0,
                            "error": {
                                "code": "PERSONAL_BROWSER_NO_NOISE",
                                "message": "个人主浏览器始终保持纯净原生无噪声模式",
                            },
                        })
                        continue
                    next_c = target_canvas if target_canvas is not None else int(row["chromium_canvas_noise"] or 0)
                    next_a = target_audio if target_audio is not None else int(row["chromium_audio_noise"] or 0)
                    conn.execute(
                        "UPDATE profiles SET chromium_canvas_noise=?, chromium_audio_noise=?, updated_at=? WHERE id=?",
                        (next_c, next_a, ts_now, profile_id),
                    )
                    is_run = row["status"] == "running" or profile_id in active_pids
                    if is_run:
                        running_affected += 1
                    results.append({"id": profile_id, "ok": True, "affected": 1, "running": is_run})

    elif action == "trash":
        for profile_id in payload.ids:
            try:
                recycle.archive(profile_id)
            except HTTPException as exc:
                results.append({"id": profile_id, "ok": False, "error": exc.detail})
            else:
                results.append({"id": profile_id, "ok": True})

    elif action == "delete":
        results = recycle.delete_profiles(payload.ids, payload.delete_data)

    ok_count = sum(1 for r in results if r["ok"])
    failed_items = [r for r in results if not r["ok"]]
    db.log(
        "profiles.batch",
        None,
        {
            "action": action,
            "count": len(results) if payload.apply_all else len(payload.ids),
            "ok": ok_count,
            "failed": len(failed_items),
            "apply_all": bool(payload.apply_all),
        },
    )
    return {
        "data": {
            "results": results,
            "ok": ok_count,
            "affected": ok_count,
            "running_affected": running_affected,
            "failed": len(failed_items),
            "failed_ids": [r["id"] for r in failed_items],
        }
    }


@router.get("/api/v1/default-browser")
def api_get_default_browser(request: Request, create_if_missing: bool = True):
    target_pid = default_browser.get_default_browser_id() or default_browser.DEFAULT_BROWSER_ID
    auth = getattr(getattr(request, "state", None), "auth", None)
    ok, code, msg = security.check_profile_acl(auth, [target_pid])
    if not ok:
        raise HTTPException(403, detail={"code": code, "message": msg})
    return {"data": default_browser.get_default_browser_state(create_if_missing=create_if_missing)}


@router.put("/api/v1/default-browser")
def api_set_default_browser(request: Request, payload: dict[str, Any]):
    auth = getattr(getattr(request, "state", None), "auth", None)
    if payload.get("create_default"):
        ok, code, msg = security.check_profile_acl(auth, [default_browser.DEFAULT_BROWSER_ID])
        if not ok:
            raise HTTPException(403, detail={"code": code, "message": msg})
        prof = default_browser.ensure_default_browser(create_if_missing=True)
        return {"data": default_browser.get_default_browser_state(create_if_missing=True) if prof else {}}
    pid = str(payload.get("profile_id") or "").strip()
    if pid:
        ok, code, msg = security.check_profile_acl(auth, [pid])
        if not ok:
            raise HTTPException(403, detail={"code": code, "message": msg})
    try:
        default_browser.set_default_browser(pid)
    except KeyError as exc:
        raise HTTPException(404, detail={"code": "PROFILE_NOT_FOUND", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "INVALID_DEFAULT_BROWSER", "message": str(exc)}) from exc
    return {"data": default_browser.get_default_browser_state(create_if_missing=False)}


@router.post("/api/v1/default-browser/launch")
def api_launch_default_browser(request: Request, payload: dict[str, Any] | None = None):
    target_pid = default_browser.get_default_browser_id() or default_browser.DEFAULT_BROWSER_ID
    auth = getattr(getattr(request, "state", None), "auth", None)
    ok, code, msg = security.check_profile_acl(auth, [target_pid])
    if not ok:
        raise HTTPException(403, detail={"code": code, "message": msg})
    body = payload or {}
    try:
        res = default_browser.launch_default_browser(
            url=str(body.get("url") or ""),
            focus=bool(body.get("focus", True)),
            actor=str(body.get("actor") or "default-browser"),
        )
    except launcher.LaunchError as exc:
        raise_launch_error(exc)
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "INVALID_INPUT", "message": str(exc)}) from exc
    return {"data": res}
