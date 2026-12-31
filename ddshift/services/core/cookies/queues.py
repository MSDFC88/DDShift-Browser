"""Encrypted portable snapshots, pending CDP injection queues, error logs, and quarantine."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any

from .. import secret_store
from .formats import _normalize_persisted
from .schema import (
    CHROMIUM_PORTABLE_FILENAME,
    PENDING_ERRORS_FILENAME,
    PENDING_SESSION_FILENAME,
    QUARANTINED_COOKIES_FILENAME,
    CookieQueueError,
    CookieSnapshotError,
    pending_lock,
)


def save_portable_chromium_cookies(
    user_data_dir: str | Path,
    cookies: Iterable[dict[str, Any]],
    *,
    key: bytes | None = None,
) -> int:
    base = Path(user_data_dir)
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    normalized = [_normalize_persisted(raw) for raw in cookies]
    target = base / CHROMIUM_PORTABLE_FILENAME
    if not normalized:
        target.unlink(missing_ok=True)
        return 0
    encoded = secret_store.encrypt(json.dumps(normalized, ensure_ascii=False), key=key)
    assert encoded is not None
    secret_store._write_atomic_bytes(target, encoded.encode("utf-8"))
    return len(normalized)


def _read_encrypted_list(
    base: str | Path, filename: str, *, key: bytes | None, strict: bool, label: str,
) -> list[dict[str, Any]]:
    path = Path(base) / filename
    try:
        if path.is_symlink():
            raise ValueError
        try:
            data = path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return []
        if strict and not secret_store.is_encrypted(data):
            raise ValueError
        parsed = json.loads(secret_store.decrypt(data, key=key) or "")
        if not isinstance(parsed, list):
            raise ValueError
        if filename == QUARANTINED_COOKIES_FILENAME:
            for entry in parsed:
                if not isinstance(entry, dict):
                    raise ValueError
                _normalize_persisted(entry.get("cookie"))
            return parsed
        return [_normalize_persisted(item) for item in parsed]
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        if strict:
            error = CookieSnapshotError if filename == CHROMIUM_PORTABLE_FILENAME else CookieQueueError
            raise error(f"{label}不可读或已损坏，请检查本机密钥和数据目录") from exc
        return []


def _read_portable_chromium_cookies(
    user_data_dir: str | Path, *, key: bytes | None = None, strict: bool = False
) -> list[dict[str, Any]]:
    return _read_encrypted_list(
        user_data_dir, CHROMIUM_PORTABLE_FILENAME, key=key, strict=strict, label="便携快照"
    )


def save_pending_session_cookies(
    user_data_dir: str | Path,
    cookies: Iterable[dict[str, Any]],
    *,
    key: bytes | None = None,
) -> int:
    """Encrypt all non-expired deduplicated cookies awaiting CDP injection on launch."""
    base = Path(user_data_dir)
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    now_ts = time.time()
    deduped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for raw in cookies:
        item = _normalize_persisted(raw)
        exp = float(item.get("expires") or -1)
        if 0 < exp <= now_ts:
            continue
        deduped[(str(item["domain"]).lower(), str(item.get("path") or "/"), str(item["name"]))] = item
    pending_items = list(deduped.values())
    target = base / PENDING_SESSION_FILENAME
    if not pending_items:
        target.unlink(missing_ok=True)
        clear_pending_cookie_errors(base)
        return 0
    encoded = secret_store.encrypt(json.dumps(pending_items, ensure_ascii=False), key=key)
    assert encoded is not None
    secret_store._write_atomic_bytes(target, encoded.encode("utf-8"))
    _prune_pending_cookie_errors(base, {(c["domain"], c["path"], c["name"]) for c in pending_items})
    return len(pending_items)


def read_pending_session_cookies(
    user_data_dir: str | Path, *, key: bytes | None = None, strict: bool = False
) -> list[dict[str, Any]]:
    return _read_encrypted_list(
        user_data_dir, PENDING_SESSION_FILENAME, key=key, strict=strict, label="待恢复的会话文件"
    )


def confirm_pending_result(
    base: str | Path, pending: list[dict[str, Any]], result: Any,
) -> tuple[int, list[dict[str, Any]]]:
    """Only remove items confirmed by a complete result for the exact queue we sent."""
    applied = result.get("applied") if isinstance(result, dict) else None
    failed = result.get("failed") if isinstance(result, dict) else None
    if type(applied) is not int or applied < 0 or not isinstance(failed, list):
        raise CookieQueueError("Cookie 注入结果不完整，已保留待恢复文件")
    # Compute the effective deduplicated live count so legacy pending queues containing
    # duplicate (domain, path, name) rows or cookies that expired before/during launch
    # never deadlock forever (Issue #72), while still rejecting incomplete CDP results.
    now_ts = time.time()
    deduped_latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for c in pending:
        deduped_latest[(str(c["domain"]).lower(), c["path"], c["name"])] = c
    live_count = 0
    just_expired_count = 0
    for c in deduped_latest.values():
        exp = float(c.get("expires") or -1)
        if 0 < exp <= now_ts:
            if exp >= now_ts - 60.0:
                just_expired_count += 1
        else:
            live_count += 1
    accounted = applied + len(failed)
    if not (live_count <= accounted <= live_count + just_expired_count):
        raise CookieQueueError("Cookie 注入结果不完整，已保留待恢复文件")
    original_by_key: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for c in pending:
        original_by_key.setdefault((str(c["domain"]).lower(), c["path"], c["name"]), []).append(c)
    for entry in failed:
        try:
            cookie = _normalize_persisted(entry.get("cookie") if isinstance(entry, dict) else None)
        except (ValueError, TypeError, OverflowError) as exc:
            raise CookieQueueError("无法确认失败项，已保留待恢复文件") from exc
        bucket = original_by_key.get((str(cookie["domain"]).lower(), cookie["path"], cookie["name"]))
        if not bucket or cookie not in bucket:
            raise CookieQueueError("注入结果与待恢复项不一致，已保留原文件")
        bucket.remove(cookie)
    with pending_lock(base):
        if read_pending_session_cookies(base, strict=True) != pending:
            raise CookieQueueError("待恢复列表已发生变化，请刷新后重试")
        if failed:
            save_pending_session_cookies(base, [e["cookie"] for e in failed])
            record_pending_cookie_errors(base, failed)
        else:
            clear_pending_session_cookies(base)
    return applied, failed


def clear_pending_session_cookies(user_data_dir: str | Path) -> None:
    base = Path(user_data_dir)
    (base / PENDING_SESSION_FILENAME).unlink(missing_ok=True)
    clear_pending_cookie_errors(base)


def has_pending_session_cookies(user_data_dir: str | Path) -> bool:
    """Return True if an encrypted pending-cookie queue still awaits CDP injection (fail-closed)."""
    path = Path(user_data_dir) / PENDING_SESSION_FILENAME
    return path.exists() or path.is_symlink()


def _cookie_key_str(domain: str, path: str, name: str) -> str:
    return f"{domain}\t{path or '/'}\t{name}"


def read_pending_cookie_errors(user_data_dir: str | Path) -> dict[str, dict[str, Any]]:
    path = Path(user_data_dir) / PENDING_ERRORS_FILENAME
    try:
        if path.is_symlink() or not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_pending_cookie_errors(user_data_dir: str | Path, errors: dict[str, dict[str, Any]]) -> None:
    path = Path(user_data_dir) / PENDING_ERRORS_FILENAME
    if not errors:
        path.unlink(missing_ok=True)
        return
    Path(user_data_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
    secret_store._write_atomic_bytes(path, json.dumps(errors, ensure_ascii=False).encode("utf-8"))


def _prune_pending_cookie_errors(user_data_dir: str | Path, keep_keys: set[tuple[str, str, str]]) -> None:
    existing = read_pending_cookie_errors(user_data_dir)
    if not existing:
        return
    allowed = {_cookie_key_str(d, p, n) for d, p, n in keep_keys}
    pruned = {k: v for k, v in existing.items() if k in allowed}
    if len(pruned) != len(existing):
        _write_pending_cookie_errors(user_data_dir, pruned)


def clear_pending_cookie_errors(user_data_dir: str | Path) -> None:
    (Path(user_data_dir) / PENDING_ERRORS_FILENAME).unlink(missing_ok=True)


def record_pending_cookie_errors(user_data_dir: str | Path, failed_entries: Iterable[dict[str, Any]]) -> None:
    """Persist non-secret failure metadata (domain/path/name/reason/attempts) for rejected pending cookies."""
    existing = read_pending_cookie_errors(user_data_dir)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for entry in failed_entries:
        cookie = entry.get("cookie") if isinstance(entry, dict) else None
        if not isinstance(cookie, dict):
            continue
        domain = str(cookie.get("domain") or "")
        path = str(cookie.get("path") or "/")
        name = str(cookie.get("name") or "")
        if not domain or not name:
            continue
        key = _cookie_key_str(domain, path, name)
        prev = existing.get(key) if isinstance(existing.get(key), dict) else {}
        existing[key] = {
            "domain": domain,
            "path": path,
            "name": name,
            "reason": str(entry.get("reason") or "Chromium rejected cookie")[:240],
            "attempts": int(prev.get("attempts") or 0) + 1,
            "updated_at": now,
        }
    _write_pending_cookie_errors(user_data_dir, existing)


def list_pending_cookie_summaries(user_data_dir: str | Path) -> list[dict[str, Any]]:
    """Return redacted pending-cookie metadata (never exposing cookie values)."""
    items = read_pending_session_cookies(user_data_dir, strict=True)
    errors = read_pending_cookie_errors(user_data_dir)
    out: list[dict[str, Any]] = []
    for c in items:
        key = _cookie_key_str(c["domain"], c.get("path") or "/", c["name"])
        err = errors.get(key) if isinstance(errors.get(key), dict) else {}
        out.append(
            {
                "domain": c["domain"],
                "path": c.get("path") or "/",
                "name": c["name"],
                "secure": bool(c.get("secure")),
                "httpOnly": bool(c.get("httpOnly")),
                "sameSite": str(c.get("sameSite") or "unspecified"),
                "reason": str(err.get("reason") or ""),
                "attempts": int(err.get("attempts") or 0),
                "updated_at": str(err.get("updated_at") or ""),
            }
        )
    return out


def remove_pending_session_cookies(
    user_data_dir: str | Path,
    keys: Iterable[tuple[str, str, str]] | None = None,
) -> dict[str, int]:
    """Delete specified pending cookies (or all when ``keys is None``)."""
    base = Path(user_data_dir)
    if keys is None:
        had_file = has_pending_session_cookies(base)
        count = len(read_pending_session_cookies(base))
        clear_pending_session_cookies(base)
        return {"removed": count if count else (1 if had_file else 0), "remaining": 0}
    target_keys = {(str(d), str(p or "/"), str(n)) for d, p, n in keys}
    items = read_pending_session_cookies(base, strict=True)
    kept = [c for c in items if (c["domain"], c.get("path") or "/", c["name"]) not in target_keys]
    removed = len(items) - len(kept)
    remaining = save_pending_session_cookies(base, kept) if removed else len(kept)
    return {"removed": removed, "remaining": remaining}


def read_quarantined_cookies(
    user_data_dir: str | Path, *, key: bytes | None = None, strict: bool = False
) -> list[dict[str, Any]]:
    return _read_encrypted_list(
        user_data_dir, QUARANTINED_COOKIES_FILENAME, key=key, strict=strict, label="Cookie 隔离文件"
    )


def _save_quarantined_cookies(
    user_data_dir: str | Path, items: list[dict[str, Any]], *, key: bytes | None = None
) -> int:
    base = Path(user_data_dir)
    target = base / QUARANTINED_COOKIES_FILENAME
    if not items:
        target.unlink(missing_ok=True)
        return 0
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    encoded = secret_store.encrypt(json.dumps(items, ensure_ascii=False), key=key)
    assert encoded is not None
    secret_store._write_atomic_bytes(target, encoded.encode("utf-8"))
    return len(items)


def quarantine_pending_cookies(
    user_data_dir: str | Path,
    keys: Iterable[tuple[str, str, str]] | None = None,
) -> dict[str, int]:
    """Move selected (or all) pending cookies into encrypted quarantine to unblock snapshot saving."""
    base = Path(user_data_dir)
    items = read_pending_session_cookies(base, strict=True)
    errors = read_pending_cookie_errors(base)
    target_keys = {(str(d), str(p or "/"), str(n)) for d, p, n in keys} if keys is not None else None
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    moved: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    for c in items:
        triple = (c["domain"], c.get("path") or "/", c["name"])
        if target_keys is None or triple in target_keys:
            err = errors.get(_cookie_key_str(*triple)) or {}
            moved.append(
                {
                    "cookie": c,
                    "reason": str(err.get("reason") or ""),
                    "quarantined_at": now,
                }
            )
        else:
            kept.append(c)

    existing_q = read_quarantined_cookies(base, strict=True)
    if moved:
        merged_q: dict[tuple[str, str, str], dict[str, Any]] = {}
        for entry in existing_q + moved:
            ck = entry.get("cookie") if isinstance(entry, dict) else None
            if isinstance(ck, dict) and ck.get("domain") and ck.get("name"):
                merged_q[(str(ck["domain"]), str(ck.get("path") or "/"), str(ck["name"]))] = entry
        q_total = _save_quarantined_cookies(base, list(merged_q.values()))
    else:
        q_total = len(existing_q)

    remaining = save_pending_session_cookies(base, kept) if moved else len(kept)
    return {"quarantined": len(moved), "remaining": remaining, "quarantined_total": q_total}


def list_quarantined_cookie_summaries(user_data_dir: str | Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in read_quarantined_cookies(user_data_dir, strict=True):
        ck = entry.get("cookie") if isinstance(entry, dict) else None
        if not isinstance(ck, dict):
            continue
        out.append(
            {
                "domain": str(ck.get("domain") or ""),
                "path": str(ck.get("path") or "/"),
                "name": str(ck.get("name") or ""),
                "reason": str(entry.get("reason") or ""),
                "quarantined_at": str(entry.get("quarantined_at") or ""),
            }
        )
    return out


def clear_quarantined_cookies(user_data_dir: str | Path) -> int:
    base = Path(user_data_dir)
    count = len(read_quarantined_cookies(base))
    (base / QUARANTINED_COOKIES_FILENAME).unlink(missing_ok=True)
    return count
