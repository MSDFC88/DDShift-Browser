"""Read-only Chromium SQLite inspection, strict snapshot checks, and plaintext scrubbing."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
from typing import Any

from .formats import _normalize_persisted, normalize_snapshot
from .queues import (
    _read_portable_chromium_cookies,
    read_pending_session_cookies,
    read_quarantined_cookies,
    save_pending_session_cookies,
    save_portable_chromium_cookies,
)
from .schema import (
    CHROMIUM_COOKIE_DATABASES,
    CHROMIUM_INT_TO_SAME_SITE,
    CHROMIUM_PORTABLE_FILENAME,
    CHROMIUM_SCHEMA,
    PENDING_SESSION_FILENAME,
    CookieImportError,
    CookieSnapshotError,
    _chromium_utc_to_unix,
    _facade,
    _unix_to_chromium_utc,
)


def _native_storage_occupied(base: Path) -> bool:
    """Inspect both Chromium layouts in read-only mode, including opaque rows and WAL."""
    occupied = False
    try:
        for relative in CHROMIUM_COOKIE_DATABASES:
            path = base / relative
            companions = [Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")]
            if any(p.is_symlink() for p in (base, base / "Default", path.parent, path, *companions)):
                raise CookieSnapshotError("Cookie 数据库路径异常，已停止补写")
            try:
                path.stat()
            except FileNotFoundError:
                if any(p.exists() for p in companions):
                    raise CookieSnapshotError("Cookie 数据库缺失但仍有日志，已停止补写")
                continue
            if not path.is_file() or any(p.exists() and not p.is_file() for p in companions):
                raise CookieSnapshotError("Cookie 数据库路径异常，已停止补写")
            uri = path.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=0.3)) as conn:
                if conn.execute("SELECT 1 FROM cookies LIMIT 1").fetchone() is not None:
                    occupied = True
    except (OSError, sqlite3.Error) as exc:
        raise CookieSnapshotError("无法确认 Chromium Cookie 数据库是否为空，未写入任何数据") from exc
    return occupied


def cookie_import_state(
    user_data_dir: str | Path, expected: list[dict[str, Any]] | None = None,
) -> str:
    """Return empty, occupied or a verifiable partial write. Unreadable state always raises."""
    base = Path(user_data_dir)
    native = _native_storage_occupied(base)
    portable = _read_portable_chromium_cookies(base, strict=True)
    pending = read_pending_session_cookies(base, strict=True)
    quarantine = read_quarantined_cookies(base, strict=True)
    if native or quarantine:
        return "occupied"
    if not portable and not pending:
        return "empty"
    if expected:
        wanted = normalize_snapshot(expected)
        if ((not portable or normalize_snapshot(portable) == wanted)
                and (not pending or normalize_snapshot(pending) == wanted)):
            if not pending:
                return "missing_pending"
            if not portable:
                return "missing_portable"
            return "complete"
    return "occupied"


def has_stored_cookies(user_data_dir: str | Path) -> bool:
    return cookie_import_state(user_data_dir) != "empty"


def confirm_empty_after_exit(base: Path, started_at: str) -> None:
    """Only a clean exit and a freshly committed empty store can confirm a clear."""
    snapshot = base / CHROMIUM_PORTABLE_FILENAME
    if not snapshot.is_file() or snapshot.is_symlink() or (base / PENDING_SESSION_FILENAME).exists():
        return
    paths = (base / name for name in CHROMIUM_COOKIE_DATABASES)
    databases = [p for p in paths if p.exists()]
    if len(databases) != 1:
        return
    path = databases[0]
    if not path.is_file() or path.resolve() != path:
        return
    if path.stat().st_mtime <= max(snapshot.stat().st_mtime, datetime.fromisoformat(started_at).timestamp()):
        return
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as conn:
        if conn.execute("SELECT 1 FROM cookies LIMIT 1").fetchone() is not None:
            return
        if conn.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
            return
    if _read_portable_chromium_cookies(base, strict=True):
        snapshot.unlink(missing_ok=True)


def read_chromium_cookies(user_data_dir: str | Path, domain: str = "", *, strict: bool = False) -> list[dict[str, Any]]:
    base = Path(user_data_dir)
    if strict and (not base.is_dir() or base.is_symlink()):
        raise CookieSnapshotError("源窗口目录缺失或异常，未覆盖目标窗口")
    merged: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for item in _read_portable_chromium_cookies(base, strict=strict):
        merged[(item["domain"], item["path"], item["name"], "")] = item
    pending_items = read_pending_session_cookies(base, strict=strict)
    pending_keys: set[tuple[str, str, str, str]] = set()
    for item in pending_items:
        pkey = (item["domain"], item["path"], item["name"], "")
        pending_keys.add(pkey)
        if not strict:
            merged.setdefault(pkey, item)
    portable_time = _unix_to_chromium_utc((base / CHROMIUM_PORTABLE_FILENAME).stat().st_mtime) if strict and merged else 0
    seen = set()
    has_db = False

    for candidate in (base / rel for rel in CHROMIUM_COOKIE_DATABASES):
        if strict:
            if (any(p.is_symlink() for p in (base, base / "Default", candidate.parent, candidate))
                    or (candidate.exists() and not candidate.is_file())):
                raise CookieSnapshotError("Cookie 数据库路径异常")
        if not candidate.is_file() or candidate.is_symlink():
            continue
        has_db = True
        uri = candidate.resolve().as_uri() + "?mode=ro"
        conn = None
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=5)
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT host_key, top_frame_site_key, has_cross_site_ancestor, name, value, "
                "encrypted_value, path, expires_utc, is_secure, is_httponly, has_expires, "
                "is_persistent, samesite, last_update_utc FROM cookies"
            ).fetchall()
            for row in rows:
                val = row["value"] or ""
                enc = row["encrypted_value"] or b""
                is_session = not row["has_expires"] or not row["is_persistent"]
                expires = -1 if is_session else _chromium_utc_to_unix(int(row["expires_utc"] or 0))
                top_site = row["top_frame_site_key"] or ""
                key = (row["host_key"], row["path"] or "/", row["name"], top_site)
                if strict:
                    # Native Chromium sessions routinely store third-party CHIPS
                    # partitioned cookies (Cloudflare/Stripe/YouTube embeds) as
                    # encrypted rows with a non-empty top_frame_site_key. Skip
                    # those native rows instead of blocking sync/backup, while
                    # still rejecting plaintext/imported scoped rows and
                    # duplicate unpartitioned keys.
                    if enc and not val and top_site:
                        continue
                    if top_site or (row["has_cross_site_ancestor"] and not enc) or key in seen:
                        raise CookieSnapshotError("含有当前格式无法完整表示的 Cookie，已暂停同步")
                    seen.add(key)
                if enc and not val:
                    # A name match alone is insufficient: the value may have
                    # changed after the last successful panel close.
                    if strict:
                        if is_session:
                            merged.pop(key, None)
                        elif (key not in merged or merged[key]["expires"] == -1
                              or int(row["last_update_utc"]) > portable_time):
                            raise CookieSnapshotError("浏览器有未确认的持久化更改，请重新打开窗口并从面板关闭后再同步")
                    continue
                item: dict[str, Any] = {
                    "name": row["name"],
                    "value": val,
                    "domain": row["host_key"],
                    "path": row["path"] or "/",
                    "expires": expires,
                    "secure": bool(row["is_secure"]),
                    "httpOnly": bool(row["is_httponly"]),
                    "sameSite": CHROMIUM_INT_TO_SAME_SITE.get(row["samesite"], "unspecified"),
                }
                if top_site:
                    item["partitionKey"] = top_site
                    item["isPartitionedAttributeSet"] = True
                elif row["has_cross_site_ancestor"]:
                    item["isPartitionedAttributeSet"] = True
                merged[key] = item
        except sqlite3.Error as exc:
            if strict:
                raise CookieSnapshotError("Cookie 数据库暂时无法读取，请检查后重试") from exc
            continue
        finally:
            if conn is not None:
                conn.close()

    if strict and has_db and any(
        key not in seen and key not in pending_keys and item["expires"] != -1
        for key, item in merged.items()
    ):
        raise CookieSnapshotError("便携快照与浏览器数据库不一致，请重新打开窗口并从面板关闭")
    if strict:
        for item in pending_items:
            if merged.get((item["domain"], item["path"], item["name"], "")) != item:
                raise CookieSnapshotError("待恢复的会话文件与窗口数据不一致，请检查后重试")
    needle = domain.lower().lstrip(".") if domain else ""
    items = [
        item
        for item in merged.values()
        if not needle or needle in item["domain"].lower()
    ]
    return sorted(items, key=lambda item: (item["domain"], item["name"], item["path"], item.get("partitionKey", "")))


def _row_to_cookie(row: sqlite3.Row) -> dict[str, Any] | None:
    val = row["value"] or ""
    if not val:
        return None
    is_session = not row["has_expires"] or not row["is_persistent"]
    expires = -1 if is_session else _chromium_utc_to_unix(int(row["expires_utc"] or 0))
    raw = {
        "name": row["name"],
        "value": val,
        "domain": row["host_key"],
        "path": row["path"] or "/",
        "expires": expires,
        "secure": bool(row["is_secure"]),
        "httpOnly": bool(row["is_httponly"]),
        "sameSite": CHROMIUM_INT_TO_SAME_SITE.get(row["samesite"], "unspecified"),
    }
    try:
        return _normalize_persisted(raw)
    except CookieImportError:
        return None


def _read_plaintext_rows_from_sqlite(db_path: Path) -> list[dict[str, Any]]:
    """Read unpartitioned legacy plaintext rows (``value != ''``) from a Chromium Cookies SQLite DB."""
    if not db_path.is_file() or db_path.is_symlink():
        return []
    conn = None
    try:
        try:
            conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        except sqlite3.Error:
            conn = sqlite3.connect(db_path, timeout=5)
        conn.row_factory = sqlite3.Row
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cookies'").fetchone() is None:
            return []
        rows = conn.execute(
            "SELECT host_key, name, value, path, expires_utc, is_secure, is_httponly, "
            "has_expires, is_persistent, samesite "
            "FROM cookies WHERE value != '' AND top_frame_site_key = ''"
        ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            parsed = _row_to_cookie(row)
            if parsed is not None:
                items.append(parsed)
        return items
    except sqlite3.Error:
        return []
    finally:
        if conn is not None:
            conn.close()


def _has_plaintext_rows_fast(db_path: Path) -> bool:
    if not db_path.is_file() or db_path.is_symlink():
        return False
    conn = None
    try:
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cookies'").fetchone() is None:
            return False
        return (
            conn.execute(
                "SELECT 1 FROM cookies WHERE value != '' AND top_frame_site_key = '' LIMIT 1"
            ).fetchone()
            is not None
        )
    except sqlite3.Error:
        # e.g. WAL file present without -shm; fall back to full check
        return Path(str(db_path) + "-wal").is_file()
    finally:
        if conn is not None:
            conn.close()


def _scrub_sqlite_file(
    db_path: Path,
    *,
    delete_all: bool = False,
    delete_keys: Iterable[tuple[str, str, str]] = (),
    ensure_schema: bool = False,
    scrub_all_plaintext: bool = True,
    scrub_partitioned_plaintext: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    """Maintain Chromium's v24 cookie SQLite container without ever storing plaintext cookie values.

    When rows are deleted, checkpoints any WAL, switches ``journal_mode=DELETE``, and
    runs ``VACUUM`` so deleted plaintext strings do not linger in SQLite free pages.
    """
    if not db_path.exists() and not ensure_schema:
        return [], 0
    if ensure_schema:
        db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Open normally so SQLite recovers/checkpoints any committed WAL frames first.
    conn = sqlite3.connect(db_path, timeout=10)
    extracted: list[dict[str, Any]] = []
    deleted = 0
    try:
        conn.row_factory = sqlite3.Row
        has_table = (
            conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cookies'").fetchone()
            is not None
        )
        if not has_table:
            if not ensure_schema:
                return [], 0
            conn.execute("PRAGMA journal_mode=DELETE")
            conn.executescript(CHROMIUM_SCHEMA)
        if ensure_schema:
            conn.execute("PRAGMA journal_mode=DELETE")
            conn.executescript(CHROMIUM_SCHEMA)
        rows = conn.execute(
            "SELECT host_key, name, value, path, expires_utc, is_secure, is_httponly, "
            "has_expires, is_persistent, samesite "
            "FROM cookies WHERE value != '' AND top_frame_site_key = ''"
        ).fetchall()
        for row in rows:
            parsed = _row_to_cookie(row)
            if parsed is not None:
                extracted.append(parsed)

        keys = list(delete_keys)
        needs_write = ensure_schema or delete_all or bool(keys) or (scrub_all_plaintext and bool(rows))
        if scrub_partitioned_plaintext and not needs_write:
            needs_write = (
                conn.execute("SELECT 1 FROM cookies WHERE value != '' LIMIT 1").fetchone() is not None
            )
        if not needs_write:
            return extracted, 0

        conn.execute("BEGIN IMMEDIATE")
        if ensure_schema:
            for meta_key, meta_val in (
                ("mmap_status", "-1"),
                ("version", "24"),
                ("last_compatible_version", "24"),
            ):
                conn.execute(
                    "INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)",
                    (meta_key, meta_val),
                )
        if delete_all:
            deleted += conn.execute("DELETE FROM cookies").rowcount or 0
        else:
            for domain, path, name in keys:
                deleted += (
                    conn.execute(
                        "DELETE FROM cookies WHERE host_key=? AND path=? AND name=? AND top_frame_site_key=''",
                        (domain, path, name),
                    ).rowcount
                    or 0
                )
            if scrub_partitioned_plaintext:
                deleted += conn.execute("DELETE FROM cookies WHERE value != ''").rowcount or 0
            elif scrub_all_plaintext:
                deleted += (
                    conn.execute("DELETE FROM cookies WHERE value != '' AND top_frame_site_key = ''").rowcount
                    or 0
                )
        conn.commit()
        if deleted > 0:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("PRAGMA journal_mode=DELETE")
            conn.execute("VACUUM")
        return extracted, deleted
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()


def scrub_cookie_db_copy(db_path: Path) -> tuple[list[dict[str, Any]], int]:
    """Scrub ALL plaintext cookie rows (``value != ''``) from a temporary backup SQLite copy.

    Returns ``(extracted_unpartitioned_cookies, deleted_row_count)`` after ``VACUUM``.
    """
    scrub_fn = _facade("_scrub_sqlite_file", _scrub_sqlite_file)
    return scrub_fn(
        db_path,
        delete_all=False,
        ensure_schema=False,
        scrub_all_plaintext=True,
        scrub_partitioned_plaintext=True,
    )


def scrub_plaintext_cookies(user_data_dir: str | Path) -> int:
    """Migrate any legacy plaintext SQLite cookies into Fernet-encrypted snapshots and wipe them via VACUUM.

    Fast-paths without mutating files or mtimes when no plaintext rows exist.
    Fail-closed: encrypts and persists the snapshots BEFORE deleting SQLite rows.
    """
    base = Path(user_data_dir)
    if not base.is_dir() or base.is_symlink():
        return 0
    candidates = [
        base / rel
        for rel in CHROMIUM_COOKIE_DATABASES
        if (base / rel).is_file() and not (base / rel).is_symlink()
    ]
    if not candidates or not any(_has_plaintext_rows_fast(c) for c in candidates):
        return 0

    extracted: list[dict[str, Any]] = []
    dirty_candidates: list[Path] = []
    for candidate in candidates:
        rows = _read_plaintext_rows_from_sqlite(candidate)
        if rows:
            extracted.extend(rows)
            dirty_candidates.append(candidate)
    if not extracted:
        return 0

    portable_by_key = {
        (c["domain"], c["path"], c["name"]): c for c in _read_portable_chromium_cookies(base, strict=True)
    }
    pending_by_key = {
        (c["domain"], c["path"], c["name"]): c for c in read_pending_session_cookies(base, strict=True)
    }
    for item in extracted:
        key = (item["domain"], item["path"], item["name"])
        portable_by_key[key] = item
        pending_by_key[key] = item

    # Fail-closed: persist encrypted snapshots first so master-key failure never drops cookies.
    _facade("save_portable_chromium_cookies", save_portable_chromium_cookies)(base, list(portable_by_key.values()))
    _facade("save_pending_session_cookies", save_pending_session_cookies)(base, list(pending_by_key.values()))

    scrub_fn = _facade("_scrub_sqlite_file", _scrub_sqlite_file)
    removed = 0
    for candidate in dirty_candidates:
        _, count = scrub_fn(candidate, ensure_schema=False, scrub_all_plaintext=True)
        removed += count
    return removed


def migrate_all_plaintext_cookies(
    profiles_dir: str | Path,
    *,
    is_running: Any | None = None,
) -> dict[str, int]:
    """Startup sweep: migrate and VACUUM-wipe legacy plaintext cookie DBs for all stopped profiles."""
    root = Path(profiles_dir)
    migrated_profiles = 0
    migrated_cookies = 0
    if not root.is_dir() or root.is_symlink():
        return {"profiles_migrated": 0, "cookies_migrated": 0}
    for entry in root.iterdir():
        if not entry.is_dir() or entry.is_symlink():
            continue
        if is_running is not None:
            try:
                if is_running(entry):
                    continue
            except Exception:  # noqa: BLE001
                continue
        try:
            count = scrub_plaintext_cookies(entry)
        except Exception:  # noqa: BLE001 - never let one locked/broken profile block startup
            continue
        if count > 0:
            migrated_profiles += 1
            migrated_cookies += count
    return {"profiles_migrated": migrated_profiles, "cookies_migrated": migrated_cookies}
