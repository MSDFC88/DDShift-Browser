"""BitBrowser Local API profile lifecycle, listing, PIDs, and windowbounds operations."""

from __future__ import annotations

from typing import Any

from .. import (
    cdp,
    config,
    db,
    default_browser,
    launcher,
    live_view,
    recycle,
    window_manager,
)
from .schema import (
    _assert_profile_allowed,
    _core_major_version,
    _err,
    _facade,
    _ok,
    _profile_base_query,
    _profile_seq_map,
    _resolve_profile,
    serialize_bitbrowser_profile,
)


def op_health(_payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return _ok({"status": "ok", "engine": "ddshift", "compat": "bitbrowser"})


def op_browser_list(
    payload: dict[str, Any] | None = None,
    *,
    allowed_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    try:
        page = max(0, int(body.get("page", 0) or 0))
    except (TypeError, ValueError):
        page = 0
    try:
        page_size = max(1, min(200, int(body.get("pageSize", 20) or 20)))
    except (TypeError, ValueError):
        page_size = 20

    name_q = str(body.get("name") or "").strip().lower()
    group_id = str(body.get("groupId") or "").strip()
    seq_filter = body.get("seq")

    with db.session() as conn:
        seq_map = _profile_seq_map(conn)
        rows = conn.execute(
            _profile_base_query() + " WHERE p.id != ? ORDER BY p.created_at DESC, p.id DESC",
            (default_browser.DEFAULT_BROWSER_ID,),
        ).fetchall()

    filtered = []
    for r in rows:
        if allowed_profile_ids is not None and str(r["id"]) not in allowed_profile_ids:
            continue
        seq = seq_map.get(str(r["id"]), 0)
        if name_q and name_q not in str(r["name"] or "").lower():
            continue
        if group_id and str(r["group_id"] or "") != group_id:
            continue
        if seq_filter not in (None, ""):
            try:
                if seq != int(seq_filter):
                    continue
            except (TypeError, ValueError):
                continue
        filtered.append((r, seq))

    total = len(filtered)
    start = page * page_size
    chunk = filtered[start : start + page_size]
    items = [serialize_bitbrowser_profile(r, seq=seq) for r, seq in chunk]
    return _ok({"page": page, "pageSize": page_size, "totalNum": total, "list": items})


def op_browser_detail(
    payload: dict[str, Any] | None = None,
    *,
    allowed_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    ref = body.get("id") or body.get("name") or body.get("seq")
    with db.session() as conn:
        row = _resolve_profile(conn, ref)
        if row is None:
            return _err("窗口不存在")
        _assert_profile_allowed(str(row["id"]), allowed_profile_ids)
        seq = _profile_seq_map(conn).get(str(row["id"]), 1)
    return _ok(serialize_bitbrowser_profile(row, seq=seq))


def op_browser_open(
    payload: dict[str, Any] | None = None,
    *,
    allowed_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    launcher_mod = _facade("launcher", launcher)
    cdp_mod = _facade("cdp", cdp)
    body = payload if isinstance(payload, dict) else {}
    ref = body.get("id") or body.get("name") or body.get("seq")
    if ref in (None, ""):
        return _err("缺少窗口 id")

    with db.session() as conn:
        row = _resolve_profile(conn, ref)
        if row is None:
            return _err(f"窗口不存在：{ref}")
        profile_id = str(row["id"])
        _assert_profile_allowed(profile_id, allowed_profile_ids)
        seq = _profile_seq_map(conn).get(profile_id, 1)
        active = launcher_mod._active_session(conn, profile_id)

    if active is not None and not launcher_mod._session_alive(active):
        launcher_mod._recover_exit(active, "PROCESS_GONE", "进程已退出")
        active = None

    if active is None:
        try:
            launcher_mod.launch(profile_id, actor="bitbrowser-compat")
        except launcher_mod.LaunchError as exc:
            return _err(exc.message)

    with db.session() as conn:
        row = conn.execute(_profile_base_query() + " WHERE p.id=?", (profile_id,)).fetchone()
        active = launcher_mod._active_session(conn, profile_id)

    if row is None:
        return _err("窗口不存在")

    pid = int(active["pid"]) if (active is not None and active["pid"]) else 0
    ws_url = ""
    http_addr = ""
    try:
        profile_dir = config.stored_profile_directory(profile_id, row["user_data_dir"])
        port, ws_path = cdp_mod.read_devtools_endpoint(profile_dir, timeout=8.0)
        ws_url = f"ws://127.0.0.1:{port}{ws_path}"
        http_addr = f"127.0.0.1:{port}"
    except Exception:  # noqa: BLE001 - still return pid/meta if test stub has no DevToolsActivePort
        pass

    return _ok(
        {
            "id": profile_id,
            "ws": ws_url,
            "http": http_addr,
            "coreVersion": _core_major_version(row["chromium_version"] or ""),
            "driver": "",
            "seq": seq,
            "name": row["name"] or "",
            "remark": row["remark"] or "",
            "groupId": row["group_id"] or "",
            "pid": pid,
        }
    )


def op_browser_close(
    payload: dict[str, Any] | None = None,
    *,
    allowed_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    launcher_mod = _facade("launcher", launcher)
    live_mod = _facade("live_view", live_view)
    body = payload if isinstance(payload, dict) else {}
    refs: list[Any] = []
    if isinstance(body.get("ids"), list) and body["ids"]:
        refs.extend(body["ids"])
    elif body.get("id") not in (None, ""):
        refs.append(body["id"])
    elif body.get("name") not in (None, ""):
        refs.append(body["name"])
    elif body.get("seq") not in (None, ""):
        refs.append(body["seq"])
    if not refs:
        return _err("缺少窗口 id")

    resolved_targets: list[tuple[str, Any]] = []
    with db.session() as conn:
        for ref in refs:
            row = _resolve_profile(conn, ref)
            if row is None:
                continue
            profile_id = str(row["id"])
            _assert_profile_allowed(profile_id, allowed_profile_ids)
            resolved_targets.append((profile_id, launcher_mod._active_session(conn, profile_id)))

    closed: list[str] = []
    for profile_id, active in resolved_targets:
        if active is not None:
            live_mod.live_manager.stop(profile_id)
            try:
                launcher_mod.stop(active["id"], actor="bitbrowser-compat")
            except launcher_mod.LaunchError:
                pass
        closed.append(profile_id)

    if not closed:
        return _err("未找到指定窗口")
    return _ok({"id": closed[0], "ids": closed, "closed": True})


def op_browser_delete(
    payload: dict[str, Any] | None = None,
    *,
    allowed_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    recycle_mod = _facade("recycle", recycle)
    body = payload if isinstance(payload, dict) else {}
    refs: list[Any] = []
    if isinstance(body.get("ids"), list) and body["ids"]:
        refs.extend(body["ids"])
    elif body.get("id") not in (None, ""):
        refs.append(body["id"])
    elif body.get("name") not in (None, ""):
        refs.append(body["name"])
    elif body.get("seq") not in (None, ""):
        refs.append(body["seq"])
    if not refs:
        return _err("缺少窗口 id")

    resolved_pids: list[str] = []
    with db.session() as conn:
        for ref in refs:
            row = _resolve_profile(conn, ref)
            if row is None:
                continue
            pid = str(row["id"])
            _assert_profile_allowed(pid, allowed_profile_ids)
            resolved_pids.append(pid)

    deleted: list[str] = []
    for pid in resolved_pids:
        try:
            recycle_mod.archive(pid)
            deleted.append(pid)
        except Exception as exc:  # noqa: BLE001
            detail = getattr(exc, "detail", None)
            msg = detail.get("message") if isinstance(detail, dict) else str(exc)
            return _err(msg or "删除失败")

    if not deleted:
        return _err("未找到指定窗口")
    return _ok({"deleted": True, "ids": deleted})


def op_browser_pids(
    payload: dict[str, Any] | None = None,
    *,
    alive_only: bool = False,
    allowed_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    launcher_mod = _facade("launcher", launcher)
    body = payload if isinstance(payload, dict) else {}
    req_ids = [str(x).strip() for x in (body.get("ids") or []) if str(x).strip()] if isinstance(body.get("ids"), list) else []

    with db.session() as conn:
        if req_ids:
            resolved_ids = []
            for ref in req_ids:
                r = _resolve_profile(conn, ref)
                if r is not None:
                    pid_s = str(r["id"])
                    _assert_profile_allowed(pid_s, allowed_profile_ids)
                    resolved_ids.append(pid_s)
            if not resolved_ids:
                return _ok({})
            rows = conn.execute(
                launcher_mod.SESSION_QUERY
                + f"WHERE s.profile_id IN ({','.join('?' for _ in resolved_ids)}) "
                + "AND s.state IN ('starting','running') ORDER BY s.started_at DESC",
                resolved_ids,
            ).fetchall()
        else:
            rows = conn.execute(
                launcher_mod.SESSION_QUERY
                + "WHERE s.state IN ('starting','running') ORDER BY s.started_at DESC"
            ).fetchall()

    result: dict[str, int] = {}
    for sess in rows:
        pid_key = str(sess["profile_id"])
        if allowed_profile_ids is not None and pid_key not in allowed_profile_ids:
            continue
        if pid_key in result:
            continue
        if alive_only and not launcher_mod._session_alive(sess):
            continue
        os_pid = int(sess["pid"] or 0)
        if os_pid > 0:
            result[pid_key] = os_pid
    return _ok(result)


def op_windowbounds(
    payload: dict[str, Any] | None = None,
    *,
    allowed_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    wm_mod = _facade("window_manager", window_manager)
    body = payload if isinstance(payload, dict) else {}
    layout_type = str(body.get("type") or "box").strip().lower()
    layout = "cascade" if layout_type == "diagonal" else "grid"

    target_ids: list[str] | None = None
    refs: list[Any] = []
    if isinstance(body.get("ids"), list) and body["ids"]:
        refs.extend(body["ids"])
    elif isinstance(body.get("seqlist"), list) and body["seqlist"]:
        refs.extend(body["seqlist"])
    if refs:
        with db.session() as conn:
            target_ids = []
            for ref in refs:
                r = _resolve_profile(conn, ref)
                if r is not None:
                    pid_s = str(r["id"])
                    _assert_profile_allowed(pid_s, allowed_profile_ids)
                    target_ids.append(pid_s)
    elif allowed_profile_ids is not None:
        target_ids = sorted(allowed_profile_ids)

    try:
        cols = int(body["col"]) if body.get("col") not in (None, "", 0) else None
    except (TypeError, ValueError):
        cols = None

    with db.session() as conn:
        if target_ids is not None:
            if not target_ids:
                rows = []
            else:
                placeholders = ",".join("?" for _ in target_ids)
                rows = conn.execute(
                    f"SELECT id, user_data_dir FROM profiles WHERE status='running' AND headless=0 AND id IN ({placeholders})",
                    target_ids,
                ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, user_data_dir FROM profiles WHERE status='running' AND headless=0"
            ).fetchall()
    targets = [
        (str(r["id"]), config.stored_profile_directory(str(r["id"]), r["user_data_dir"]))
        for r in rows
    ]
    if not targets:
        return _ok({"count": 0, "items": []})

    arranged = wm_mod.arrange_browser_windows(
        targets,
        layout=layout,
        columns=cols or 0,
    )
    ok_count = sum(1 for item in arranged if item.get("ok"))
    return _ok({"count": ok_count, "items": arranged})
