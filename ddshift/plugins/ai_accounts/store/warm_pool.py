"""Warm-pool LRU management, docked true-window orchestration, smart switch, and quota sort."""

from __future__ import annotations

import sqlite3
import time
from typing import Any

from ddshift.services.core import config, db, launcher, live_view, window_manager

from .. import providers as provider_catalog
from .schema import (
    _DOCKED_BOUNDS_CACHE,
    _WARM_POOL_LOCK,
    _WARM_POOL_LRU,
    _facade,
    _fetch_account_rows,
    _profile_permitted,
    ensure_tables,
    get_plugin_settings,
)
from .serialization import (
    _can_switch_to,
    _serialize_account_row,
    availability_sort_key,
)


def _stop_profile_sessions(profile_id: str) -> bool:
    """Gracefully stop live viewport + active Chromium session(s) for ``profile_id``."""
    with _WARM_POOL_LOCK:
        _DOCKED_BOUNDS_CACHE.pop(profile_id, None)
    with db.session() as conn:
        sess_rows = conn.execute(
            "SELECT id FROM sessions WHERE profile_id=? AND state IN ('starting','running','stopping') "
            "ORDER BY started_at DESC",
            (profile_id,),
        ).fetchall()
    live_view.live_manager.stop(profile_id)
    stopped = False
    for row in sess_rows:
        try:
            launcher.stop(str(row["id"]))
            stopped = True
        except Exception:  # noqa: BLE001
            pass
    return stopped


def _prepare_warm_pool_slot(
    account_id: str,
    *,
    allowed_profile_ids: frozenset[str] | None = None,
    excluded_profile_ids: frozenset[str] | None = None,
) -> tuple[sqlite3.Row, bool, list[dict[str, str]], int]:
    """Validate account ACL, update AI Hub LRU, and evict oldest AI-Hub session if at cap."""
    settings = get_plugin_settings()
    pool_limit = int(settings["warm_pool_limit"])
    stop_sessions = _facade("_stop_profile_sessions", _stop_profile_sessions)

    with db.session() as conn:
        ensure_tables(conn)
        rows = _fetch_account_rows(conn, account_id=account_id)
        if not rows:
            raise KeyError("AI 账号不存在")
        target_row = rows[0]
        target_profile_id = str(target_row["profile_id"])
        if allowed_profile_ids is not None and target_profile_id not in allowed_profile_ids:
            raise PermissionError("无权操作该账号对应的浏览器窗口")
        all_rows = _fetch_account_rows(conn, provider_id="all")

    by_id = {str(r["id"]): r for r in all_rows}
    already_running = str(target_row["profile_status"] or "") == "running"
    evicted: list[dict[str, str]] = []

    with _WARM_POOL_LOCK:
        for aid in list(_WARM_POOL_LRU.keys()):
            r = by_id.get(aid)
            if r is None or (aid != account_id and str(r["profile_status"] or "") != "running"):
                _WARM_POOL_LRU.pop(aid, None)
                if r is not None:
                    _DOCKED_BOUNDS_CACHE.pop(str(r["profile_id"]), None)
        _WARM_POOL_LRU[account_id] = time.monotonic()
        _WARM_POOL_LRU.move_to_end(account_id)

        to_evict_ids: list[str] = []
        if not already_running:
            active_others = [
                aid
                for aid in _WARM_POOL_LRU.keys()
                if aid != account_id
                and aid in by_id
                and str(by_id[aid]["profile_status"] or "") == "running"
                and (allowed_profile_ids is None or str(by_id[aid]["profile_id"]) in allowed_profile_ids)
                and (not excluded_profile_ids or str(by_id[aid]["profile_id"]) not in excluded_profile_ids)
            ]
            while len(active_others) >= pool_limit and active_others:
                victim = active_others.pop(0)
                _WARM_POOL_LRU.pop(victim, None)
                to_evict_ids.append(victim)

    for victim_id in to_evict_ids:
        vrow = by_id.get(victim_id)
        if vrow is None:
            continue
        vpid = str(vrow["profile_id"])
        if stop_sessions(vpid):
            evicted.append(
                {
                    "account_id": victim_id,
                    "profile_id": vpid,
                    "display_name": str(vrow["alias"] or vrow["email"] or vrow["profile_name"] or victim_id),
                }
            )

    return target_row, already_running, evicted, pool_limit


def _normalize_dock_bounds(raw: dict[str, Any] | None) -> dict[str, int] | None:
    if not isinstance(raw, dict):
        return None
    try:
        return {
            "left": max(-7680, min(7680, int(round(float(raw["left"]))))),
            "top": max(-4320, min(4320, int(round(float(raw["top"]))))),
            "width": max(480, min(7680, int(round(float(raw["width"]))))),
            "height": max(360, min(4320, int(round(float(raw["height"]))))),
        }
    except (KeyError, TypeError, ValueError):
        return None


def activate_embed_session(
    account_id: str,
    *,
    allowed_profile_ids: frozenset[str] | None = None,
    excluded_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Ensure ``account_id`` is running in background while enforcing AI Hub's warm-pool cap.

    Only evicts least-recently-used sessions previously launched through AI Hub so
    other DDShift modules' browser windows and memory quota are never disrupted.
    """
    target_row, already_running, evicted, pool_limit = _prepare_warm_pool_slot(
        account_id,
        allowed_profile_ids=allowed_profile_ids,
        excluded_profile_ids=excluded_profile_ids,
    )
    target_profile_id = str(target_row["profile_id"])

    launched_now = False
    if not already_running:
        try:
            launcher.launch(target_profile_id, background=True)
            launched_now = True
        except launcher.LaunchError as exc:
            if exc.code != "PROFILE_LOCKED":
                raise

    with db.session() as conn:
        prov_map = {p.id: p for p in provider_catalog.list_all_providers(conn)}
        refreshed = _fetch_account_rows(conn, account_id=account_id)[0]
        acc_data = _serialize_account_row(refreshed, prov_map)

    return {
        "account": acc_data,
        "already_running": already_running,
        "launched": launched_now,
        "evicted": evicted,
        "warm_pool_limit": pool_limit,
    }


def try_fast_dock_focus(
    account_id: str,
    bounds: dict[str, Any] | None = None,
    *,
    force_bounds: bool = False,
    allowed_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any] | None:
    """Ultra-fast (<5ms) main-thread path when switching to an already-docked warm profile.

    Calling macOS AppKit ``NSRunningApplication.activateWithOptions:`` on a worker thread
    incurs a 1000ms RunLoop stall, whereas on the main asyncio thread it completes in <1ms.
    Returns ``None`` if cold launch or CDP bounds alignment is needed.
    """
    if force_bounds:
        return None
    t0 = time.monotonic()
    norm_bounds = _normalize_dock_bounds(bounds)
    bounds_key = (
        (norm_bounds["left"], norm_bounds["top"], norm_bounds["width"], norm_bounds["height"])
        if norm_bounds
        else None
    )

    with db.session() as conn:
        ensure_tables(conn)
        rows = _fetch_account_rows(conn, account_id=account_id)
        if not rows:
            raise KeyError("AI 账号不存在")
        target_row = rows[0]
        target_profile_id = str(target_row["profile_id"])
        if allowed_profile_ids is not None and target_profile_id not in allowed_profile_ids:
            raise PermissionError("无权操作该账号对应的浏览器窗口")
        if str(target_row["profile_status"] or "") != "running":
            return None
        with _WARM_POOL_LOCK:
            cached_key = _DOCKED_BOUNDS_CACHE.get(target_profile_id)
            if norm_bounds and cached_key != bounds_key:
                return None
            _WARM_POOL_LRU[account_id] = time.monotonic()
            _WARM_POOL_LRU.move_to_end(account_id)
        prov_map = {p.id: p for p in provider_catalog.list_all_providers(conn)}
        acc_data = _serialize_account_row(target_row, prov_map)

    profile_dir = config.stored_profile_directory(target_profile_id, str(target_row["user_data_dir"]))
    pos_res = window_manager.position_and_focus_profile_window(
        profile_dir,
        norm_bounds,
        apply_bounds=False,
    )
    settings = get_plugin_settings()
    return {
        "account": acc_data,
        "already_running": True,
        "launched": False,
        "evicted": [],
        "warm_pool_limit": int(settings["warm_pool_limit"]),
        "bounds_applied": False,
        "focused": bool(pos_res.get("focused")),
        "bounds": norm_bounds,
        "elapsed_ms": round((time.monotonic() - t0) * 1000, 1),
    }


def dock_account_window(
    account_id: str,
    bounds: dict[str, Any] | None = None,
    *,
    force_bounds: bool = False,
    defer_focus: bool = False,
    allowed_profile_ids: frozenset[str] | None = None,
    excluded_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Launch (if needed), snap to the docked right-pane rectangle, and raise a true Chromium window.

    Warm switches to an already-docked profile skip CDP entirely and invoke fast in-process
    OS activation (<5ms on the main thread), giving zero-latency native rendering and input.
    """
    t0 = time.monotonic()
    norm_bounds = _normalize_dock_bounds(bounds)
    bounds_key = (
        (norm_bounds["left"], norm_bounds["top"], norm_bounds["width"], norm_bounds["height"])
        if norm_bounds
        else None
    )

    target_row, already_running, evicted, pool_limit = _prepare_warm_pool_slot(
        account_id,
        allowed_profile_ids=allowed_profile_ids,
        excluded_profile_ids=excluded_profile_ids,
    )
    target_profile_id = str(target_row["profile_id"])
    profile_dir = config.stored_profile_directory(target_profile_id, str(target_row["user_data_dir"]))

    # Stop any live screencast relay on this profile so docked true-window mode uses zero projection CPU.
    live_view.live_manager.stop(target_profile_id)

    launched_now = False
    if not already_running:
        with _WARM_POOL_LOCK:
            _DOCKED_BOUNDS_CACHE.pop(target_profile_id, None)
        try:
            launcher.launch(target_profile_id, background=False)
            launched_now = True
        except launcher.LaunchError as exc:
            if exc.code != "PROFILE_LOCKED":
                raise
        if norm_bounds:
            # Wait briefly for Chromium's DevToolsActivePort so first-launch bounds snap cleanly.
            deadline = time.monotonic() + 6.0
            port_file = profile_dir / "DevToolsActivePort"
            while time.monotonic() < deadline and not port_file.is_file():
                time.sleep(0.1)

    with _WARM_POOL_LOCK:
        cached_key = _DOCKED_BOUNDS_CACHE.get(target_profile_id)
    need_bounds = bool(norm_bounds) and (launched_now or force_bounds or cached_key != bounds_key)

    pos_kwargs: dict[str, Any] = {"apply_bounds": need_bounds, "timeout": 4.0}
    if defer_focus:
        pos_kwargs["focus"] = False
    pos_res = window_manager.position_and_focus_profile_window(
        profile_dir,
        norm_bounds,
        **pos_kwargs,
    )
    # On a fresh launch, the first page target can appear a few hundred ms after DevToolsActivePort.
    if need_bounds and launched_now and not pos_res.get("bounds_applied"):
        for _ in range(3):
            time.sleep(0.25)
            retry_kwargs: dict[str, Any] = {"apply_bounds": True, "timeout": 3.0}
            if defer_focus:
                retry_kwargs["focus"] = False
            pos_res = window_manager.position_and_focus_profile_window(
                profile_dir,
                norm_bounds,
                **retry_kwargs,
            )
            if pos_res.get("bounds_applied"):
                break

    if pos_res.get("bounds_applied") and bounds_key is not None:
        with _WARM_POOL_LOCK:
            _DOCKED_BOUNDS_CACHE[target_profile_id] = bounds_key

    with db.session() as conn:
        prov_map = {p.id: p for p in provider_catalog.list_all_providers(conn)}
        refreshed = _fetch_account_rows(conn, account_id=account_id)[0]
        acc_data = _serialize_account_row(refreshed, prov_map)

    return {
        "account": acc_data,
        "already_running": already_running,
        "launched": launched_now,
        "evicted": evicted,
        "warm_pool_limit": pool_limit,
        "bounds_applied": bool(pos_res.get("bounds_applied")),
        "focused": bool(pos_res.get("focused")),
        "bounds": pos_res.get("bounds") or norm_bounds,
        "elapsed_ms": round((time.monotonic() - t0) * 1000, 1),
    }


def release_warm_pool(
    *,
    keep_account_id: str = "",
    allowed_profile_ids: frozenset[str] | None = None,
    excluded_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Gracefully stop running background sessions belonging to AI Hub accounts."""
    stop_sessions = _facade("_stop_profile_sessions", _stop_profile_sessions)
    with db.session() as conn:
        ensure_tables(conn)
        rows = _fetch_account_rows(conn, provider_id="all")

    stopped_items: list[dict[str, str]] = []
    for r in rows:
        aid = str(r["id"])
        pid = str(r["profile_id"])
        if keep_account_id and aid == keep_account_id:
            continue
        if not _profile_permitted(pid, allowed_profile_ids, excluded_profile_ids):
            continue
        if str(r["profile_status"] or "") != "running":
            continue
        if stop_sessions(pid):
            stopped_items.append(
                {
                    "account_id": aid,
                    "profile_id": pid,
                    "display_name": str(r["alias"] or r["email"] or r["profile_name"] or aid),
                }
            )
        with _WARM_POOL_LOCK:
            _WARM_POOL_LRU.pop(aid, None)

    return {"released": len(stopped_items), "items": stopped_items}


def smart_switch(
    provider_id: str,
    *,
    exclude_account_id: str = "",
    open_browser: bool = False,
    allowed_profile_ids: frozenset[str] | None = None,
    excluded_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Select the highest-remaining-quota healthy account for ``provider_id``."""
    if not provider_id or provider_id == "all":
        raise ValueError("请选择一个 AI 平台再切号")
    now = time.time()
    with db.session() as conn:
        ensure_tables(conn)
        provs = provider_catalog.list_all_providers(conn)
        prov_map = {p.id: p for p in provs}
        rows = _fetch_account_rows(conn, provider_id=provider_id)

    if allowed_profile_ids is not None or excluded_profile_ids:
        rows = [
            r
            for r in rows
            if _profile_permitted(str(r["profile_id"]), allowed_profile_ids, excluded_profile_ids)
        ]

    accounts = [_serialize_account_row(r, prov_map, now_ts=now) for r in rows]
    if not accounts:
        raise ValueError("当前平台暂无可切换的账号")

    eligible = [a for a in accounts if _can_switch_to(a)]
    if not eligible:
        raise ValueError("当前平台暂无可用账号，请检查登录状态、额度或冷却时间")
    # An explicit exclusion requests another account when possible. If the only
    # healthy option is the current account, keep it instead of selecting a broken one.
    alternatives = [a for a in eligible if a["id"] != exclude_account_id]
    chosen = min(alternatives or eligible, key=availability_sort_key)
    switched = chosen["id"] != exclude_account_id

    rem = chosen.get("quota_remaining_percent")
    if not switched:
        reason = "当前账号是该平台唯一可用的账号"
    elif rem == 0 and chosen["has_extra_quota"]:
        reason = "已切换至有额外额度的账号"
    elif rem is not None:
        reason = f"已智能切换至剩余额度最高账号（余 {rem}%）"
    else:
        reason = "已切换至可用账号，暂未获取额度百分比"

    launched = False
    if open_browser and switched:
        try:
            _prepare_warm_pool_slot(
                chosen["id"],
                allowed_profile_ids=allowed_profile_ids,
                excluded_profile_ids=excluded_profile_ids,
            )
            launcher.launch(chosen["profile_id"], background=False)
            launched = True
        except launcher.LaunchError as exc:
            if exc.code == "PROFILE_LOCKED":
                launched = True

    return {
        "account": chosen,
        "switched": switched,
        "reason": reason,
        "candidates_checked": len(accounts),
        "launched": launched,
    }


def sort_by_quota(
    provider_id: str = "all",
    *,
    allowed_profile_ids: frozenset[str] | None = None,
    excluded_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Sort accounts by remaining quota & availability descending and persist ``sort_order``."""
    now = time.time()
    ts = db.now()
    with db.session() as conn:
        ensure_tables(conn)
        provs = provider_catalog.list_all_providers(conn)
        prov_map = {p.id: p for p in provs}
        rows = _fetch_account_rows(conn, provider_id=provider_id)
        if allowed_profile_ids is not None or excluded_profile_ids:
            rows = [
                r
                for r in rows
                if _profile_permitted(str(r["profile_id"]), allowed_profile_ids, excluded_profile_ids)
            ]
        accounts = [_serialize_account_row(r, prov_map, now_ts=now) for r in rows]

        by_prov: dict[str, list[dict[str, Any]]] = {}
        for acc in accounts:
            by_prov.setdefault(acc["provider_id"], []).append(acc)

        reordered = 0
        for pid_key, group in by_prov.items():
            # Keep pinned accounts above non-pinned, sorting each tier by availability_sort_key
            ordered = sorted(group, key=lambda a: (0 if a["pinned"] else 1, availability_sort_key(a)))
            for idx, item in enumerate(ordered, start=1):
                conn.execute(
                    "UPDATE ext_ai_accounts SET sort_order = ?, updated_at = ? WHERE id = ?",
                    (idx, ts, item["id"]),
                )
                reordered += 1

    return {"reordered": reordered, "provider_id": provider_id}
