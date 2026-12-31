"""SQLite schema, settings, shared warm-pool locks, row queries, and cookie parsing for ai_accounts."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
import sqlite3
import sys
import threading
from typing import Any
from urllib.parse import urlparse

from ddshift.services.core import ai_web_ops, config, cookies as cookie_store, db

from .. import providers as provider_catalog

PLUGIN_SETTINGS_KEY = "ext_ai_accounts_settings"
DEFAULT_PLUGIN_SETTINGS: dict[str, Any] = {
    "sync_interval_mins": 0,
    "default_run_mode": "web",
    "auto_launch_on_smart_switch": False,
    "warm_pool_limit": 3,
}

# Track only accounts launched via the AI Accounts hub so LRU eviction NEVER
# touches browser profiles opened by other DDShift modules.
_WARM_POOL_LOCK = threading.Lock()
_WARM_POOL_LRU: OrderedDict[str, float] = OrderedDict()
# Cache last applied docked bounds per profile_id so warm switches skip CDP completely (~5ms).
_DOCKED_BOUNDS_CACHE: dict[str, tuple[int, int, int, int]] = {}


def _facade(name: str, default: Any) -> Any:
    pkg = sys.modules.get("ddshift.plugins.ai_accounts.store")
    return getattr(pkg, name, default) if pkg is not None else default


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ext_ai_custom_providers (
          id                 TEXT PRIMARY KEY,
          name               TEXT NOT NULL,
          short_name         TEXT NOT NULL,
          entry_url          TEXT NOT NULL,
          allowed_hosts_json TEXT NOT NULL DEFAULT '[]',
          color              TEXT NOT NULL DEFAULT '#6366f1',
          created_at         TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ext_ai_accounts (
          id                      TEXT PRIMARY KEY,
          profile_id              TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
          provider_id             TEXT NOT NULL,
          alias                   TEXT NOT NULL DEFAULT '',
          email                   TEXT NOT NULL DEFAULT '',
          avatar_url              TEXT NOT NULL DEFAULT '',
          run_mode                TEXT NOT NULL DEFAULT 'web' CHECK (run_mode IN ('web','protocol')),
          pinned                  INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0,1)),
          sort_order              INTEGER NOT NULL DEFAULT 0,
          auth_state              TEXT NOT NULL DEFAULT 'unknown' CHECK (auth_state IN ('unknown','authenticated','logged_out','error')),
          quota_text              TEXT NOT NULL DEFAULT '',
          quota_used_percent      INTEGER,
          quota_remaining_percent INTEGER,
          quota_detail_json       TEXT NOT NULL DEFAULT '{}',
          reset_text              TEXT NOT NULL DEFAULT '',
          cookie_expires_at       REAL,
          cookie_session_only     INTEGER NOT NULL DEFAULT 0 CHECK (cookie_session_only IN (0,1)),
          cookie_count            INTEGER NOT NULL DEFAULT 0,
          cooldown_until          REAL,
          last_sync_at            TEXT NOT NULL DEFAULT '',
          last_error              TEXT NOT NULL DEFAULT '',
          created_at              TEXT NOT NULL,
          updated_at              TEXT NOT NULL,
          UNIQUE(profile_id, provider_id)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ext_ai_accounts_provider ON ext_ai_accounts(provider_id, pinned DESC, sort_order ASC)"
    )


def get_plugin_settings() -> dict[str, Any]:
    raw = db.get_setting(PLUGIN_SETTINGS_KEY, {})
    merged = dict(DEFAULT_PLUGIN_SETTINGS)
    if isinstance(raw, dict):
        merged.update(raw)
    merged["sync_interval_mins"] = max(0, min(120, int(merged.get("sync_interval_mins") or 0)))
    merged["default_run_mode"] = "protocol" if merged.get("default_run_mode") == "protocol" else "web"
    merged["auto_launch_on_smart_switch"] = bool(merged.get("auto_launch_on_smart_switch", False))
    merged["warm_pool_limit"] = max(1, min(8, int(merged.get("warm_pool_limit") or 3)))
    return merged


def update_plugin_settings(payload: dict[str, Any]) -> dict[str, Any]:
    cur = get_plugin_settings()
    if "sync_interval_mins" in payload:
        cur["sync_interval_mins"] = max(0, min(120, int(payload["sync_interval_mins"] or 0)))
    if "default_run_mode" in payload and payload["default_run_mode"] in ("web", "protocol"):
        cur["default_run_mode"] = payload["default_run_mode"]
    if "auto_launch_on_smart_switch" in payload:
        cur["auto_launch_on_smart_switch"] = bool(payload["auto_launch_on_smart_switch"])
    if "warm_pool_limit" in payload:
        cur["warm_pool_limit"] = max(1, min(8, int(payload["warm_pool_limit"] or 3)))
    db.set_setting(PLUGIN_SETTINGS_KEY, cur)
    return cur


def _profile_permitted(
    profile_id: str,
    allowed_profile_ids: frozenset[str] | None = None,
    excluded_profile_ids: frozenset[str] | None = None,
) -> bool:
    if allowed_profile_ids is not None and profile_id not in allowed_profile_ids:
        return False
    if excluded_profile_ids and profile_id in excluded_profile_ids:
        return False
    return True


def _fetch_account_rows(
    conn: sqlite3.Connection,
    *,
    provider_id: str = "all",
    account_id: str = "",
) -> list[sqlite3.Row]:
    ensure_tables(conn)
    ai_web_ops._ensure_ai_table(conn)
    clauses: list[str] = []
    params: list[Any] = []
    if account_id:
        clauses.append("a.id = ?")
        params.append(account_id)
    elif provider_id and provider_id != "all":
        clauses.append("a.provider_id = ?")
        params.append(provider_id)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return conn.execute(
        f"""
        SELECT a.*,
               p.name AS profile_name,
               p.status AS profile_status,
               p.hibernated_at,
               p.proxy_id,
               p.browser_timezone,
               p.browser_language,
               p.webrtc_policy,
               p.chromium_canvas_noise,
               p.user_data_dir,
               p.chromium_user_agent,
               px.name AS proxy_name,
               px.country AS proxy_country,
               px.exit_ip AS proxy_exit_ip,
               px.latency_ms AS proxy_latency,
               px.status AS proxy_status,
               aw.fp_mode AS ai_fp_mode
          FROM ext_ai_accounts a
          JOIN profiles p ON p.id = a.profile_id
          LEFT JOIN proxies px ON px.id = p.proxy_id
          LEFT JOIN ai_web_guards aw ON aw.profile_id = p.id
          {where}
         ORDER BY a.pinned DESC, a.sort_order ASC, a.created_at ASC, a.id ASC
        """,
        tuple(params),
    ).fetchall()


def get_account_profile_id(account_id: str) -> str | None:
    """Return the bound DDShift ``profile_id`` for an AI account, or ``None`` if absent."""
    with db.session() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT profile_id FROM ext_ai_accounts WHERE id = ?", (account_id,)).fetchone()
    return str(row["profile_id"]) if row is not None else None


def get_account_profile_dir(account_id: str) -> Path | None:
    """Resolve the stored profile directory path for ``account_id``."""
    with db.session() as conn:
        ensure_tables(conn)
        row = conn.execute(
            "SELECT a.profile_id, p.user_data_dir FROM ext_ai_accounts a "
            "JOIN profiles p ON p.id = a.profile_id WHERE a.id = ?",
            (account_id,),
        ).fetchone()
    if row is None:
        return None
    return config.stored_profile_directory(str(row["profile_id"]), str(row["user_data_dir"]))


def _parse_cookie_input(raw: Any, provider: provider_catalog.ProviderSpec) -> tuple[list[dict[str, Any]], str]:
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return [], "empty"
        # First try DDShift's standard parser (JSON / storage_state / Netscape / base64)
        try:
            return cookie_store.parse_payload(stripped)
        except cookie_store.CookieImportError:
            pass
        # Fallback: raw HTTP `Cookie: a=1; b=2` header format pasted from DevTools / MAAM
        if "=" in stripped and "\n" not in stripped:
            header_body = stripped[7:].strip() if stripped.lower().startswith("cookie:") else stripped
            host = (urlparse(provider.entry_url).hostname or "").lower()
            if not host:
                raise cookie_store.CookieImportError("无法解析该平台默认 Cookie 域名")
            domain = "." + host.removeprefix("www.")
            items: list[dict[str, Any]] = []
            for part in header_body.split(";"):
                seg = part.strip()
                if not seg or "=" not in seg:
                    continue
                k, v = seg.split("=", 1)
                k = k.strip()
                if not k:
                    continue
                items.append(
                    {
                        "name": k,
                        "value": v.strip(),
                        "domain": domain,
                        "path": "/",
                        "secure": provider.entry_url.startswith("https://"),
                        "httpOnly": False,
                        "sameSite": "lax",
                        "expires": -1,
                    }
                )
            if items:
                return cookie_store.parse_payload(items)
        raise cookie_store.CookieImportError("无法识别此 Cookie 内容（支持 JSON、Netscape 或 Cookie 请求头格式）")
    return cookie_store.parse_payload(raw)
