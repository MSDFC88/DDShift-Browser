"""Persistent settings, least-privilege translate tokens, proxy lookup, and SQLite cache."""

from __future__ import annotations

import hashlib
import hmac
import re
import sys
import threading
import time
from typing import Any

from .. import config, db, security

SETTING_ENABLED = "native_translate_enabled"
SETTING_ENGINE = "native_translate_engine"
SETTING_TARGET_LANG = "native_translate_target_lang"
SETTING_DISPLAY_MODE = "native_translate_display_mode"

VALID_ENGINES = frozenset({"auto", "bing", "google", "llm"})
VALID_DISPLAY_MODES = frozenset({"replace", "bilingual"})

SUPPORTED_TARGET_LANGS: tuple[tuple[str, str], ...] = (
    ("zh-CN", "简体中文"),
    ("zh-TW", "繁體中文"),
    ("en", "English"),
    ("ja", "日本語"),
    ("ko", "한국어"),
    ("es", "Español"),
    ("fr", "Français"),
    ("de", "Deutsch"),
    ("ru", "Русский"),
    ("pt", "Português"),
    ("vi", "Tiếng Việt"),
    ("th", "ไทย"),
    ("id", "Bahasa Indonesia"),
    ("ar", "العربية"),
)
_SUPPORTED_LANG_CODES = frozenset(code for code, _ in SUPPORTED_TARGET_LANGS)

_BING_LANG_MAP: dict[str, str] = {
    "auto": "auto-detect",
    "und": "auto-detect",
    "zh": "zh-Hans",
    "zh-cn": "zh-Hans",
    "zh-sg": "zh-Hans",
    "zh-hans": "zh-Hans",
    "zh-tw": "zh-Hant",
    "zh-hk": "zh-Hant",
    "zh-mo": "zh-Hant",
    "zh-hant": "zh-Hant",
    "iw": "he",
    "no": "nb",
    "pt-pt": "pt-pt",
    "pt-br": "pt",
}

_GOOGLE_LANG_MAP: dict[str, str] = {
    "auto": "auto",
    "und": "auto",
    "zh-hans": "zh-CN",
    "zh-hant": "zh-TW",
    "zh-cn": "zh-CN",
    "zh-tw": "zh-TW",
}

_SKIP_TEXT_RE = re.compile(
    r"^\s*(?:[\d\s.,:;!?/%+\-—–•·$€£¥₹@#&*()\[\]{}<>|\\/~^`'\"=]+|https?://\S+|www\.\S+)\s*$"
)

_BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_CACHE_LOCK = threading.Lock()
_CACHE_READY_DB = ""
_CACHE_MAX_ROWS = 45_000
_CACHE_PRUNE_BATCH = 5_000


def _facade(name: str, default: Any) -> Any:
    """Resolve *name* on the ``translator`` package facade so test monkeypatches apply."""
    mod = sys.modules.get("ddshift.services.core.translator")
    return getattr(mod, name, default) if mod is not None else default


# ---------------------------------------------------------------------------
# Least-privilege Translate Token (strictly scoped to /api/v1/native-translate/*)
# ---------------------------------------------------------------------------


def get_translate_token(profile_id: str = "") -> str:
    """Derive a dedicated translate-only token (optionally bound to *profile_id*).

    Never exposes the master API token to Chromium environment variables or
    command-line arguments.
    """
    sec = _facade("security", security)
    master = sec.get_token().encode("utf-8")
    pid = str(profile_id or "").strip()
    if pid:
        sig = hmac.new(master, f"ddshift:native-translate:v1:{pid}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]
        return f"mtr_{pid}.{sig}"
    digest = hmac.new(master, b"ddshift:native-translate:v1", hashlib.sha256).hexdigest()
    return f"mtr_{digest[:36]}"


def parse_translate_token(candidate: str | None) -> tuple[bool, str]:
    """Validate a translate token and return ``(is_valid, bound_profile_id)``."""
    sec = _facade("security", security)
    raw = str(candidate or "").strip()
    if not raw or not raw.startswith("mtr_"):
        return False, ""
    if "." in raw:
        pid, _, sig = raw[4:].partition(".")
        if not pid or not sig or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", pid):
            return False, ""
        if sec.verify_token_constant_time(raw, get_translate_token(pid)):
            return True, pid
        return False, ""
    return sec.verify_token_constant_time(raw, get_translate_token("")), ""


def verify_translate_token(candidate: str | None) -> bool:
    return parse_translate_token(candidate)[0]


def resolve_profile_proxy_url(profile_id: str) -> tuple[bool, str | None]:
    """Return ``(has_bound_proxy, proxy_url)`` for *profile_id* (fail-closed if proxy row missing)."""
    from .. import proxy_checker, secret_store

    db_mod = _facade("db", db)
    pid = str(profile_id or "").strip()
    if not pid:
        return False, None
    with db_mod.session() as conn:
        prof = conn.execute("SELECT proxy_id FROM profiles WHERE id=?", (pid,)).fetchone()
        if prof is None:
            raise RuntimeError("当前窗口记录不存在，已阻止翻译直连外发以防真实 IP 泄露")
        px_id = str(prof["proxy_id"] or "").strip()
        if not px_id:
            return False, None
        px = conn.execute(
            "SELECT protocol, host, port, username, password FROM proxies WHERE id=?",
            (px_id,),
        ).fetchone()
    if px is None:
        raise RuntimeError("当前窗口绑定的代理记录不存在，已阻止翻译直连外发以防真实 IP 泄露")
    pw = secret_store.decrypt(px["password"]) if px["password"] else None
    px_url = proxy_checker._proxy_url(
        str(px["protocol"] or "http"),
        str(px["host"] or ""),
        int(px["port"]),
        px["username"],
        pw,
    )
    return True, px_url


# ---------------------------------------------------------------------------
# Persistent Settings & SQLite Cache
# ---------------------------------------------------------------------------


def normalize_target_lang(raw: str | None) -> str:
    val = str(raw or "").strip()
    if not val:
        return "zh-CN"
    low = val.lower()
    if low in ("zh", "zh-cn", "zh_cn", "zh-hans"):
        return "zh-CN"
    if low in ("zh-tw", "zh_tw", "zh-hk", "zh-hant"):
        return "zh-TW"
    for code in _SUPPORTED_LANG_CODES:
        if code.lower() == low:
            return code
    base = low.split("-", 1)[0]
    for code in _SUPPORTED_LANG_CODES:
        if code.lower() == base:
            return code
    return val[:16]


def get_translate_config() -> dict[str, Any]:
    db_mod = _facade("db", db)
    enabled = bool(db_mod.get_setting(SETTING_ENABLED, True))
    engine = str(db_mod.get_setting(SETTING_ENGINE, "auto") or "auto").strip().lower()
    if engine not in VALID_ENGINES:
        engine = "auto"
    target_lang = normalize_target_lang(str(db_mod.get_setting(SETTING_TARGET_LANG, "zh-CN") or "zh-CN"))
    display_mode = str(db_mod.get_setting(SETTING_DISPLAY_MODE, "replace") or "replace").strip().lower()
    if display_mode not in VALID_DISPLAY_MODES:
        display_mode = "replace"
    return {
        "enabled": enabled,
        "engine": engine,
        "target_lang": target_lang,
        "display_mode": display_mode,
        "cache_entries": get_cache_count(),
        "supported_languages": [{"code": c, "label": lbl} for c, lbl in SUPPORTED_TARGET_LANGS],
    }


def update_translate_config(
    *,
    enabled: bool | None = None,
    engine: str | None = None,
    target_lang: str | None = None,
    display_mode: str | None = None,
) -> dict[str, Any]:
    db_mod = _facade("db", db)
    if enabled is not None:
        db_mod.set_setting(SETTING_ENABLED, bool(enabled))
    if engine is not None:
        eng = str(engine).strip().lower()
        if eng not in VALID_ENGINES:
            raise ValueError(f"不支持的翻译引擎：{engine}")
        db_mod.set_setting(SETTING_ENGINE, eng)
    if target_lang is not None:
        norm = normalize_target_lang(target_lang)
        if not norm:
            raise ValueError("目标语言不能为空")
        db_mod.set_setting(SETTING_TARGET_LANG, norm)
    if display_mode is not None:
        dm = str(display_mode).strip().lower()
        if dm not in VALID_DISPLAY_MODES:
            raise ValueError(f"不支持的显示模式：{display_mode}")
        db_mod.set_setting(SETTING_DISPLAY_MODE, dm)
    return get_translate_config()


def _ensure_cache_table() -> None:
    global _CACHE_READY_DB
    cfg_mod = _facade("config", config)
    db_mod = _facade("db", db)
    cur_db = str(cfg_mod.DB_PATH)
    if _CACHE_READY_DB == cur_db:
        return
    with _CACHE_LOCK:
        if _CACHE_READY_DB == cur_db:
            return
        with db_mod.session() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS translation_cache (
                    cache_key   TEXT PRIMARY KEY,
                    engine      TEXT NOT NULL DEFAULT '',
                    src_lang    TEXT NOT NULL DEFAULT 'auto',
                    dst_lang    TEXT NOT NULL DEFAULT 'zh-CN',
                    translated  TEXT NOT NULL,
                    created_at  INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_translation_cache_ts ON translation_cache(created_at)"
            )
        _CACHE_READY_DB = cur_db


def _cache_key(engine_scope: str, dst_lang: str, text: str) -> str:
    raw = f"{engine_scope}|{dst_lang.lower()}|{text}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def get_cache_count() -> int:
    try:
        _ensure_cache_table()
        db_mod = _facade("db", db)
        with db_mod.session() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM translation_cache").fetchone()
            return int(row["cnt"] if row else 0)
    except Exception:  # noqa: BLE001
        return 0


def clear_cache() -> int:
    _ensure_cache_table()
    db_mod = _facade("db", db)
    with db_mod.session() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM translation_cache").fetchone()
        deleted = int(row["cnt"] if row else 0)
        conn.execute("DELETE FROM translation_cache")
    return deleted


def _cache_get_many(keys: list[str]) -> dict[str, str]:
    if not keys:
        return {}
    _ensure_cache_table()
    db_mod = _facade("db", db)
    out: dict[str, str] = {}
    with db_mod.session() as conn:
        for i in range(0, len(keys), 200):
            batch = keys[i : i + 200]
            placeholders = ",".join("?" for _ in batch)
            rows = conn.execute(
                f"SELECT cache_key, translated FROM translation_cache WHERE cache_key IN ({placeholders})",
                batch,
            ).fetchall()
            for r in rows:
                out[str(r["cache_key"])] = str(r["translated"])
    return out


def _cache_put_many(
    entries: list[tuple[str, str, str, str, str]],
) -> None:
    if not entries:
        return
    _ensure_cache_table()
    db_mod = _facade("db", db)
    now_ts = int(time.time())
    with db_mod.session() as conn:
        conn.executemany(
            """
            INSERT INTO translation_cache(cache_key, engine, src_lang, dst_lang, translated, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                translated=excluded.translated,
                engine=excluded.engine,
                created_at=excluded.created_at
            """,
            [(k, eng, sl, dl, tr, now_ts) for k, eng, sl, dl, tr in entries],
        )
        cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM translation_cache").fetchone()
        if cnt_row and int(cnt_row["cnt"]) > _CACHE_MAX_ROWS:
            conn.execute(
                """
                DELETE FROM translation_cache WHERE cache_key IN (
                    SELECT cache_key FROM translation_cache ORDER BY created_at ASC LIMIT ?
                )
                """,
                (_CACHE_PRUNE_BATCH,),
            )
