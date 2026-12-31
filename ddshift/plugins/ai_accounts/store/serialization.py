"""Account serialization, availability ranking, alerts, workspace state, and overview."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from ddshift.services.core import db

from .. import providers as provider_catalog
from .. import quota_probes
from .schema import (
    _fetch_account_rows,
    _profile_permitted,
    ensure_tables,
    get_plugin_settings,
)


def _effective_probe_auth_state(probe: quota_probes.ProbeResult, previous_auth_state: str | None = None) -> str:
    """Resolve persisted auth_state without falsely marking never-logged-in accounts as logged_out.

    - Brand-new / never-logged-in 0-Cookie accounts stay in ``unknown`` ("待登录").
    - Previously ``authenticated`` or already ``logged_out`` accounts that now have 0 cookies
      transition to (or remain in) ``logged_out`` ("登录已失效").
    """
    if probe.cookie_count == 0 and probe.auth_state in ("unknown", "logged_out"):
        if previous_auth_state in ("authenticated", "logged_out"):
            return "logged_out"
        return "unknown"
    return probe.auth_state


def _format_cookie_expiry_meta(expires_at: float | None, session_only: bool, cookie_count: int, now_ts: float) -> dict[str, Any]:
    if cookie_count <= 0:
        return {"tone": "none", "short": "未检测到 Cookie", "expired": False, "expiring_soon": False}
    if expires_at is not None and expires_at > 0:
        diff = expires_at - now_ts
        if diff <= 0:
            return {"tone": "expired", "short": "Cookie 已过期", "expired": True, "expiring_soon": True}
        days = int(diff // 86400)
        hours = int((diff % 86400) // 3600)
        mins = max(1, int((diff % 3600) // 60))
        if days >= 365:
            short = f"Cookie 约 {days / 365:.1f}".rstrip("0").rstrip(".") + " 年"
        elif days >= 1:
            short = f"Cookie 剩 {days} 天"
        elif hours >= 1:
            short = f"Cookie 剩 {hours} 小时"
        else:
            short = f"Cookie 剩 {mins} 分钟"
        tone = "critical" if diff <= 86400 else ("warn" if diff <= 7 * 86400 else "normal")
        return {
            "tone": tone,
            "short": short,
            "expired": False,
            "expiring_soon": diff <= 7 * 86400,
        }
    if session_only:
        return {"tone": "session", "short": "仅本次会话有效", "expired": False, "expiring_soon": False}
    return {"tone": "normal", "short": f"{cookie_count} 条 Cookie", "expired": False, "expiring_soon": False}


def _has_extra_quota(provider_id: str, detail: dict[str, Any] | None) -> bool:
    if not isinstance(detail, dict):
        return False
    # Secondary usage windows are concurrent limits, not spendable top-ups.
    # The ChatGPT parser attaches credits to the window note when both exist.
    if provider_id in {"claude", "hark"}:
        return False
    if provider_id == "chatgpt" and detail.get("extra_label") != "Credits":
        return "Credits" in (detail.get("extra_subtext") or "")
    if not detail.get("extra_label") and not detail.get("extra_value"):
        return False
    ep = detail.get("extra_used_percent")
    if isinstance(ep, (int, float)) and ep >= 100:
        return False
    ev = str(detail.get("extra_value") or "")
    if "已用尽" in ev or "已限额" in ev:
        return False
    return True


def _serialize_account_row(
    row: sqlite3.Row,
    provider_map: dict[str, provider_catalog.ProviderSpec],
    *,
    now_ts: float | None = None,
) -> dict[str, Any]:
    now = now_ts if now_ts is not None else time.time()
    pid_key = str(row["provider_id"])
    prov = provider_map.get(pid_key)
    try:
        detail = json.loads(row["quota_detail_json"] or "{}")
        if not isinstance(detail, dict):
            detail = {}
    except ValueError:
        detail = {}

    cookie_exp = float(row["cookie_expires_at"]) if row["cookie_expires_at"] is not None else None
    cookie_sess = bool(row["cookie_session_only"])
    cookie_cnt = int(row["cookie_count"] or 0)
    cookie_meta = _format_cookie_expiry_meta(cookie_exp, cookie_sess, cookie_cnt, now)

    cd_until = float(row["cooldown_until"]) if row["cooldown_until"] is not None else None
    cd_rem = max(0, int(round(cd_until - now))) if cd_until and cd_until > now else 0

    rem_pct = row["quota_remaining_percent"]
    used_pct = row["quota_used_percent"]
    if used_pct is None and isinstance(detail.get("plan_used_percent"), (int, float)):
        used_pct = int(detail["plan_used_percent"])
    if rem_pct is None and used_pct is not None:
        rem_pct = max(0, min(100, 100 - int(used_pct)))

    # Keep the gauge, reset time, overview alerts and smart-switch ranking on
    # the same usage window. The drawer still shows both original meters.
    window_label = str(detail.get("plan_label") or "")
    reset = str(row["reset_text"] or detail.get("plan_subtext") or "")
    primary = detail.get("plan_used_percent")
    secondary = detail.get("extra_used_percent")
    if (
        pid_key in {"chatgpt", "claude", "hark"}
        and isinstance(primary, (int, float))
        and isinstance(secondary, (int, float))
        and secondary > primary
    ):
        window_label = str(detail.get("extra_label") or "")
        reset = str(detail.get("extra_subtext") or "").split(" · ", 1)[0]
        if "Credits" in reset:
            reset = ""
        used_pct = min(100, int(secondary))
        rem_pct = 100 - used_pct
    if pid_key == "cue" and reset.startswith(("余", "剩余", "总可用")):
        reset = ""

    extra_avail = _has_extra_quota(pid_key, detail)
    exhausted = (rem_pct is not None and int(rem_pct) <= 0 and not extra_avail)

    fp_mode = str(row["ai_fp_mode"] or ("isolated_persona" if int(row["chromium_canvas_noise"] or 0) else "pure_native"))
    display_label = str(row["alias"] or row["email"] or row["profile_name"] or row["id"]).strip()

    return {
        "id": str(row["id"]),
        "profile_id": str(row["profile_id"]),
        "profile_name": str(row["profile_name"] or ""),
        "profile_status": str(row["profile_status"] or "ready"),
        "hibernated": bool(row["hibernated_at"]),
        "provider_id": pid_key,
        "provider_name": prov.name if prov else pid_key,
        "provider_short": prov.short_name if prov else pid_key,
        "provider_color": prov.color if prov else "#6366f1",
        "provider_icon": prov.icon if prov else "ai-generic",
        "entry_url": prov.entry_url if prov else "",
        "supports_protocol_quota": bool(prov.supports_protocol_quota) if prov else False,
        "alias": str(row["alias"] or ""),
        "display_name": display_label,
        "email": str(row["email"] or ""),
        "avatar_url": str(row["avatar_url"] or ""),
        "run_mode": str(row["run_mode"] or "web"),
        "pinned": bool(row["pinned"]),
        "sort_order": int(row["sort_order"] or 0),
        "auth_state": str(row["auth_state"] or "unknown"),
        "quota_text": str(row["quota_text"] or ""),
        "quota_used_percent": int(used_pct) if used_pct is not None else None,
        "quota_remaining_percent": int(rem_pct) if rem_pct is not None else None,
        "quota_detail": detail if detail else None,
        "quota_window_label": window_label,
        "reset_text": reset,
        "exhausted": exhausted,
        "has_extra_quota": extra_avail,
        "cookie_expires_at": cookie_exp,
        "cookie_session_only": cookie_sess,
        "cookie_count": cookie_cnt,
        "cookie_expiry": cookie_meta,
        "cooldown_until": cd_until if cd_rem > 0 else None,
        "cooldown_remaining_secs": cd_rem,
        "proxy_id": str(row["proxy_id"] or ""),
        "proxy_name": str(row["proxy_name"] or ""),
        "proxy_country": str(row["proxy_country"] or ""),
        "proxy_exit_ip": str(row["proxy_exit_ip"] or ""),
        "proxy_latency": row["proxy_latency"],
        "proxy_status": str(row["proxy_status"] or ""),
        "browser_timezone": str(row["browser_timezone"] or ""),
        "browser_language": str(row["browser_language"] or ""),
        "webrtc_policy": str(row["webrtc_policy"] or "standard"),
        "fp_mode": fp_mode,
        "last_sync_at": str(row["last_sync_at"] or ""),
        "last_error": str(row["last_error"] or ""),
        "created_at": str(row["created_at"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }


def _can_switch_to(acc: dict[str, Any]) -> bool:
    return (
        acc["auth_state"] == "authenticated"
        and not acc["last_error"]
        and not acc["cookie_expiry"]["expired"]
        and not acc["exhausted"]
        and acc["cooldown_remaining_secs"] == 0
    )


def availability_sort_key(acc: dict[str, Any]) -> tuple[Any, ...]:
    """Deterministic sort key: lower tuple sorts FIRST (higher availability)."""
    auth = str(acc.get("auth_state") or "unknown")
    auth_rank = {"authenticated": 0, "unknown": 1, "error": 2, "logged_out": 3}.get(auth, 2)
    exhausted_rank = 1 if acc.get("exhausted") else 0
    cooldown_rank = 1 if int(acc.get("cooldown_remaining_secs") or 0) > 0 else 0
    cookie_expired_rank = 1 if (acc.get("cookie_expiry") or {}).get("expired") else 0

    rem = acc.get("quota_remaining_percent")
    extra_bonus = 0 if acc.get("has_extra_quota") else 1
    running_bonus = 0 if acc.get("profile_status") == "running" else 1
    pinned_bonus = 0 if acc.get("pinned") else 1
    return (
        exhausted_rank,
        cooldown_rank,
        auth_rank,
        cookie_expired_rank,
        rem is None,
        -(rem or 0),
        extra_bonus,
        running_bonus,
        pinned_bonus,
        int(acc.get("sort_order") or 0),
        str(acc.get("id") or ""),
    )


def _collect_alerts(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    for acc in accounts:
        if acc["auth_state"] == "logged_out":
            alerts.append(
                {
                    "account_id": acc["id"],
                    "provider_id": acc["provider_id"],
                    "provider_short": acc["provider_short"],
                    "display_name": acc["display_name"],
                    "severity": "danger",
                    "kind": "logged_out",
                    "message": "登录态已失效，请重新登录或更新 Cookie",
                }
            )
        elif acc["exhausted"]:
            alerts.append(
                {
                    "account_id": acc["id"],
                    "provider_id": acc["provider_id"],
                    "provider_short": acc["provider_short"],
                    "display_name": acc["display_name"],
                    "severity": "danger",
                    "kind": "exhausted",
                    "message": f"额度已用尽{(' · ' + acc['reset_text']) if acc['reset_text'] else ''}",
                }
            )
        elif acc["quota_remaining_percent"] is not None and acc["quota_remaining_percent"] < 20:
            alerts.append(
                {
                    "account_id": acc["id"],
                    "provider_id": acc["provider_id"],
                    "provider_short": acc["provider_short"],
                    "display_name": acc["display_name"],
                    "severity": "warn",
                    "kind": "low_quota",
                    "message": f"剩余额度偏低（余 {acc['quota_remaining_percent']}%）",
                }
            )
        ce = acc.get("cookie_expiry") or {}
        if acc["auth_state"] != "unknown":
            if ce.get("expired"):
                alerts.append(
                    {
                        "account_id": acc["id"],
                        "provider_id": acc["provider_id"],
                        "provider_short": acc["provider_short"],
                        "display_name": acc["display_name"],
                        "severity": "danger",
                        "kind": "cookie_expired",
                        "message": "Cookie 已过期",
                    }
                )
            elif ce.get("expiring_soon"):
                alerts.append(
                    {
                        "account_id": acc["id"],
                        "provider_id": acc["provider_id"],
                        "provider_short": acc["provider_short"],
                        "display_name": acc["display_name"],
                        "severity": "warn",
                        "kind": "cookie_expiring",
                        "message": str(ce.get("short") or "Cookie 即将过期"),
                    }
                )
        if acc["cooldown_remaining_secs"] > 0:
            mins = max(1, (acc["cooldown_remaining_secs"] + 59) // 60)
            alerts.append(
                {
                    "account_id": acc["id"],
                    "provider_id": acc["provider_id"],
                    "provider_short": acc["provider_short"],
                    "display_name": acc["display_name"],
                    "severity": "warn",
                    "kind": "cooldown",
                    "message": f"冷却中（约 {mins} 分钟后恢复）",
                }
            )
    return alerts


def list_workspace_state(
    provider_id: str = "all",
    query: str = "",
    *,
    allowed_profile_ids: frozenset[str] | None = None,
    excluded_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    now = time.time()
    with db.session() as conn:
        ensure_tables(conn)
        provs = provider_catalog.list_all_providers(conn)
        prov_map = {p.id: p for p in provs}
        all_rows = _fetch_account_rows(conn, provider_id="all")

    if allowed_profile_ids is not None or excluded_profile_ids:
        all_rows = [
            r
            for r in all_rows
            if _profile_permitted(str(r["profile_id"]), allowed_profile_ids, excluded_profile_ids)
        ]

    all_accounts = [_serialize_account_row(r, prov_map, now_ts=now) for r in all_rows]
    counts: dict[str, int] = {p.id: 0 for p in provs}
    for acc in all_accounts:
        counts[acc["provider_id"]] = counts.get(acc["provider_id"], 0) + 1

    q = (query or "").strip().lower()
    filtered: list[dict[str, Any]] = []
    for acc in all_accounts:
        if provider_id and provider_id != "all" and acc["provider_id"] != provider_id:
            continue
        if q:
            hay = " ".join(
                [
                    acc["display_name"],
                    acc["email"],
                    acc["profile_name"],
                    acc["provider_name"],
                    acc["provider_short"],
                    acc["proxy_name"],
                    acc["proxy_exit_ip"],
                    acc["proxy_country"],
                ]
            ).lower()
            if q not in hay:
                continue
        filtered.append(acc)

    alerts = _collect_alerts(all_accounts)
    healthy_count = sum(_can_switch_to(a) for a in all_accounts)
    running_count = sum(1 for a in all_accounts if a["profile_status"] == "running")

    return {
        "providers": [p.to_dict(count=counts.get(p.id, 0)) for p in provs],
        "accounts": filtered,
        "total_accounts": len(all_accounts),
        "stats": {
            "total": len(all_accounts),
            "running": running_count,
            "authenticated": sum(1 for a in all_accounts if a["auth_state"] == "authenticated"),
            "healthy": healthy_count,
            "exhausted": sum(1 for a in all_accounts if a["exhausted"]),
            "alerts": len(alerts),
        },
        "alerts": alerts,
        "settings": get_plugin_settings(),
    }


def get_overview(
    *,
    allowed_profile_ids: frozenset[str] | None = None,
    excluded_profile_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    state = list_workspace_state(
        provider_id="all",
        query="",
        allowed_profile_ids=allowed_profile_ids,
        excluded_profile_ids=excluded_profile_ids,
    )
    by_provider: list[dict[str, Any]] = []
    for prov in state["providers"]:
        accs = [a for a in state["accounts"] if a["provider_id"] == prov["id"]]
        if not accs:
            continue
        known_rems = [a["quota_remaining_percent"] for a in accs if a["quota_remaining_percent"] is not None]
        avg_rem = round(sum(known_rems) / len(known_rems)) if known_rems else None
        by_provider.append(
            {
                "provider_id": prov["id"],
                "name": prov["name"],
                "short_name": prov["short_name"],
                "color": prov["color"],
                "total": len(accs),
                "running": sum(1 for a in accs if a["profile_status"] == "running"),
                "authenticated": sum(1 for a in accs if a["auth_state"] == "authenticated"),
                "exhausted": sum(1 for a in accs if a["exhausted"]),
                "avg_remaining_percent": avg_rem,
            }
        )
    return {
        "stats": state["stats"],
        "by_provider": by_provider,
        "alerts": state["alerts"],
    }
