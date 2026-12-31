"""Read-only inspection and OS-crypt compatibility checks for local Chromium profiles."""

from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from typing import Any

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .fs_sqlite import (
    _EXCLUDED_INTERNAL_EXTENSION_DIRS,
    _EXTENSION_DATA_DIRS,
    _MOCK_KEYCHAIN_KEY_LINUX,
    _MOCK_KEYCHAIN_KEY_MAC,
    _detect_source_running,
    _dir_size,
    _is_safe_child,
    _sqlite_bundle_size,
    _stage_sqlite_readonly,
    resolve_chromium_profile_dir,
)


def _count_bookmarks_nodes(node: Any) -> int:
    if not isinstance(node, dict):
        return 0
    if node.get("type") == "url" and node.get("url"):
        return 1
    children = node.get("children")
    if isinstance(children, list):
        return sum(_count_bookmarks_nodes(child) for child in children)
    return 0


def _inspect_bookmarks(profile_dir: Path, root: Path) -> dict[str, Any]:
    bm = profile_dir / "Bookmarks"
    if not bm.is_file() or not _is_safe_child(bm, root):
        return {"available": False, "count": 0, "bytes": 0}
    try:
        raw = bm.read_text(encoding="utf-8")
        data = json.loads(raw)
        roots = data.get("roots") if isinstance(data, dict) else None
        if not isinstance(roots, dict):
            return {"available": False, "count": 0, "bytes": 0}
        count = sum(_count_bookmarks_nodes(v) for v in roots.values())
        return {"available": True, "count": count, "bytes": bm.stat().st_size}
    except (OSError, ValueError, json.JSONDecodeError):
        return {"available": False, "count": 0, "bytes": 0}


def _inspect_history(profile_dir: Path, root: Path) -> dict[str, Any]:
    hist = profile_dir / "History"
    size = _sqlite_bundle_size(hist, root)
    if size == 0:
        return {"available": False, "count": 0, "bytes": 0}
    count = 0
    try:
        with tempfile.TemporaryDirectory(prefix="ddshift-hist-scan-") as td:
            staged = _stage_sqlite_readonly(hist, root, Path(td))
            if staged is not None:
                with closing(sqlite3.connect(str(staged))) as conn:
                    row = conn.execute("SELECT COUNT(*) FROM urls").fetchone()
                    count = int(row[0]) if row else 0
    except (sqlite3.DatabaseError, OSError):
        count = 0
    return {"available": True, "count": count, "bytes": size}


def _decrypt_v10_with_key(blob: bytes, key: bytes) -> str | None:
    """Decrypt a Chromium v10 AES-128-CBC blob using ``key`` (e.g. peanuts mock keychain)."""
    if not blob.startswith(b"v10") or len(blob) < 19:
        return None
    ct = blob[3:]
    if len(ct) % 16 != 0:
        return None
    try:
        cipher = Cipher(algorithms.AES(key), modes.CBC(b" " * 16))
        dec = cipher.decryptor()
        padded = dec.update(ct) + dec.finalize()
        pad_len = padded[-1]
        if not 1 <= pad_len <= 16 or padded[-pad_len:] != bytes([pad_len]) * pad_len:
            return None
        raw_plain = padded[:-pad_len]
        for candidate in (raw_plain, raw_plain[32:] if len(raw_plain) >= 32 else None):
            if candidate is None:
                continue
            try:
                text = candidate.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if not any(ord(ch) < 32 and ch != "\t" for ch in text):
                return text
        return None
    except Exception:  # noqa: BLE001
        return None


def _try_decrypt_v10_with_key(blob: bytes, key: bytes) -> bool:
    """Test whether a Chromium v10 AES-128-CBC blob decrypts cleanly with ``key`` (e.g. peanuts)."""
    return _decrypt_v10_with_key(blob, key) is not None


def _classify_os_crypt_blobs(blobs: list[bytes], host_platform: str | None = None) -> dict[str, Any]:
    plat = host_platform or (
        "macos" if sys.platform == "darwin" else ("windows" if os.name == "nt" else "linux")
    )
    non_empty = [b for b in blobs if b]
    if not non_empty:
        return {"encryption_kind": "none", "compatibility": "compatible", "warning": ""}

    prefixes = set()
    for b in non_empty[:30]:
        if b.startswith(b"v20"):
            prefixes.add("v20")
        elif b.startswith(b"v11"):
            prefixes.add("v11")
        elif b.startswith(b"v10"):
            prefixes.add("v10")
        else:
            prefixes.add("plaintext")

    if prefixes == {"plaintext"}:
        return {"encryption_kind": "plaintext", "compatibility": "compatible", "warning": ""}

    if "v20" in prefixes:
        return {
            "encryption_kind": "app_bound_v20",
            "compatibility": "incompatible",
            "warning": "检测到 Windows App-Bound (v20) 加密，密钥与原浏览器程序绑定，跨内核无法直接解密；建议在原浏览器导出密码 CSV 导入 DDShift 密码保险箱。",
        }

    if plat == "macos":
        v10_samples = [b for b in non_empty[:20] if b.startswith(b"v10")]
        if v10_samples and all(_try_decrypt_v10_with_key(b, _MOCK_KEYCHAIN_KEY_MAC) for b in v10_samples):
            return {
                "encryption_kind": "mock_keychain_v10",
                "compatibility": "likely_incompatible",
                "warning": "检测到源数据使用 Chromium mock keychain（peanuts）加密，而 DDShift macOS 持久窗口使用系统钥匙串 Chromium Safe Storage，直接拷贝可能无法解密；建议在原浏览器导出密码 CSV 导入密码保险箱。",
            }
        return {
            "encryption_kind": "keychain_v10",
            "compatibility": "same_keychain_only",
            "warning": "检测到 macOS Keychain (v10) 加密：AdsPower / SunBrowser、Chrome、Edge 与 DDShift 各自使用独立钥匙串条目，跨浏览器直接拷贝通常无法解密（仅同机且共用 Chromium Safe Storage 条目时可用）。建议 Cookie 通过表格/TXT 导入，密码导出 CSV 导入密码保险箱。",
        }

    if plat == "windows":
        return {
            "encryption_kind": "dpapi_v10",
            "compatibility": "likely_incompatible",
            "warning": "检测到 Windows DPAPI (v10) 加密，依赖原目录 Local State 密钥，直接拷贝通常无法在目标窗口解密；建议在原浏览器导出密码 CSV 导入密码保险箱。",
        }

    # Linux: DDShift uses --password-store=basic ("peanuts" with 1 PBKDF2 iteration -> v10)
    if "v11" in prefixes:
        return {
            "encryption_kind": "secret_service_v11",
            "compatibility": "likely_incompatible",
            "warning": "检测到 Linux 系统密钥环 (v11) 加密，DDShift Linux 默认使用 --password-store=basic，直接拷贝可能无法解密；建议导出密码 CSV 导入密码保险箱。",
        }
    v10_samples = [b for b in non_empty[:20] if b.startswith(b"v10")]
    if v10_samples and all(_try_decrypt_v10_with_key(b, _MOCK_KEYCHAIN_KEY_LINUX) for b in v10_samples):
        return {"encryption_kind": "basic_v10", "compatibility": "compatible", "warning": ""}
    return {
        "encryption_kind": "unknown_v10",
        "compatibility": "same_keychain_only",
        "warning": "密码采用加密存储，跨浏览器可能无法直接解密；如未生效请导出密码 CSV 导入密码保险箱。",
    }


def _inspect_login_data(profile_dir: Path, root: Path, *, host_platform: str | None = None) -> dict[str, Any]:
    candidates = [profile_dir / "Login Data", profile_dir / "Login Data For Account"]
    existing = [p for p in candidates if _sqlite_bundle_size(p, root) > 0]
    if not existing:
        return {
            "available": False,
            "count": 0,
            "bytes": 0,
            "encryption_kind": "none",
            "compatibility": "compatible",
            "warning": "",
        }
    total_bytes = sum(_sqlite_bundle_size(p, root) for p in existing)
    total_count = 0
    sample_blobs: list[bytes] = []
    with tempfile.TemporaryDirectory(prefix="ddshift-login-scan-") as td:
        for idx, src in enumerate(existing):
            sub = Path(td) / str(idx)
            sub.mkdir()
            staged = _stage_sqlite_readonly(src, root, sub)
            if staged is None:
                continue
            try:
                with closing(sqlite3.connect(str(staged))) as conn:
                    row = conn.execute("SELECT COUNT(*) FROM logins").fetchone()
                    total_count += int(row[0]) if row else 0
                    for (blob,) in conn.execute("SELECT password_value FROM logins LIMIT 20"):
                        if isinstance(blob, (bytes, bytearray)) and blob:
                            sample_blobs.append(bytes(blob))
            except sqlite3.DatabaseError:
                pass
    diag = _classify_os_crypt_blobs(sample_blobs, host_platform=host_platform)
    return {
        "available": True,
        "count": total_count,
        "bytes": total_bytes,
        **diag,
    }


def _inspect_cookies_db(profile_dir: Path, root: Path, *, host_platform: str | None = None) -> dict[str, Any]:
    src = profile_dir / "Network" / "Cookies"
    if _sqlite_bundle_size(src, root) == 0:
        src = profile_dir / "Cookies"
    size = _sqlite_bundle_size(src, root)
    if size == 0:
        return {
            "available": False,
            "count": 0,
            "bytes": 0,
            "encryption_kind": "none",
            "compatibility": "compatible",
            "warning": "",
        }
    count = 0
    sample_blobs: list[bytes] = []
    try:
        with tempfile.TemporaryDirectory(prefix="ddshift-cookie-scan-") as td:
            staged = _stage_sqlite_readonly(src, root, Path(td))
            if staged is not None:
                with closing(sqlite3.connect(str(staged))) as conn:
                    row = conn.execute("SELECT COUNT(*) FROM cookies").fetchone()
                    count = int(row[0]) if row else 0
                    for (val, enc) in conn.execute("SELECT value, encrypted_value FROM cookies LIMIT 20"):
                        if isinstance(enc, (bytes, bytearray)) and enc:
                            sample_blobs.append(bytes(enc))
                        elif isinstance(val, str) and val:
                            sample_blobs.append(val.encode("utf-8"))
    except (sqlite3.DatabaseError, OSError):
        pass
    diag = _classify_os_crypt_blobs(sample_blobs, host_platform=host_platform)
    warn = diag["warning"] or "勾选后会覆盖当前窗口已有的 Cookie；若已通过表格/TXT 导入 Cookie，建议保持不勾选。"
    return {
        "available": True,
        "count": count,
        "bytes": size,
        "encryption_kind": diag["encryption_kind"],
        "compatibility": diag["compatibility"],
        "warning": warn,
    }


def _inspect_storage(profile_dir: Path, root: Path) -> dict[str, Any]:
    ls_ldb_dir = profile_dir / "Local Storage"
    ls_ldb_bytes = _dir_size(ls_ldb_dir, root)
    ls_sqlite_bytes = _sqlite_bundle_size(profile_dir / "LocalStorage", root)

    ss_ldb_bytes = _dir_size(profile_dir / "Session Storage", root)
    ss_sqlite_bytes = _sqlite_bundle_size(profile_dir / "SessionStorage", root)

    idb_bytes = _dir_size(profile_dir / "IndexedDB", root)
    ws_bytes = _dir_size(profile_dir / "WebStorage", root)

    if ls_ldb_bytes > 0 and ls_sqlite_bytes > 0:
        ls_fmt = "both"
    elif ls_ldb_bytes > 0:
        ls_fmt = "leveldb"
    elif ls_sqlite_bytes > 0:
        ls_fmt = "sqlite"
    else:
        ls_fmt = "none"

    total = ls_ldb_bytes + ls_sqlite_bytes + ss_ldb_bytes + ss_sqlite_bytes + idb_bytes + ws_bytes
    return {
        "available": total > 0,
        "bytes": total,
        "local_storage_format": ls_fmt,
        "local_storage_bytes": ls_ldb_bytes + ls_sqlite_bytes,
        "session_storage_bytes": ss_ldb_bytes + ss_sqlite_bytes,
        "indexeddb_bytes": idb_bytes,
        "webstorage_bytes": ws_bytes,
    }


def inspect_local_profile_dir(raw_path: str, *, host_platform: str | None = None) -> dict[str, Any]:
    """Scan a local Chromium / AdsPower profile directory read-only and summarize importable items."""
    user_data_root, profile_dir = resolve_chromium_profile_dir(raw_path)
    root = profile_dir.resolve(strict=True)

    storage = _inspect_storage(profile_dir, root)
    bookmarks = _inspect_bookmarks(profile_dir, root)
    history = _inspect_history(profile_dir, root)
    ext_bytes = sum(_dir_size(profile_dir / d, root) for d in _EXTENSION_DATA_DIRS)
    ext_dirs = [d for d in _EXTENSION_DATA_DIRS if _dir_size(profile_dir / d, root) > 0]
    skipped_ext_dirs = [d for d in _EXCLUDED_INTERNAL_EXTENSION_DIRS if (profile_dir / d).exists()]
    login_data = _inspect_login_data(profile_dir, root, host_platform=host_platform)
    cookies_db = _inspect_cookies_db(profile_dir, root, host_platform=host_platform)
    source_running = _detect_source_running(user_data_root, profile_dir)

    warnings: list[str] = []
    if source_running:
        warnings.append("检测到源浏览器目录存在进程锁（SingletonLock），建议先关闭对应的 AdsPower / Chrome 窗口再导入，避免 LevelDB 或 SQLite 写入未落盘。")
    src_low = str(user_data_root).lower()
    if any(tok in src_low for tok in ("adspower", "sunbrowser")):
        if login_data.get("available"):
            login_data = {**login_data, "warning": "检测到 AdsPower / SunBrowser 源目录：直接拷贝密码库通常无法解密或存在内核 schema 差异，建议导出密码 CSV 导入密码保险箱。"}
        if cookies_db.get("available"):
            cookies_db = {**cookies_db, "warning": "检测到 AdsPower / SunBrowser 源目录：直接拷贝 Cookies 库会覆盖/删除已有 TXT 导入 Cookie，且跨内核通常无法解密；建议保持不勾选，仅通过 TXT/表格导入 Cookie。"}

    return {
        "source_root": str(user_data_root),
        "profile_dir": str(profile_dir),
        "source_running": source_running,
        "warnings": warnings,
        "storage": storage,
        "bookmarks": bookmarks,
        "history": history,
        "extensions_data": {
            "available": ext_bytes > 0,
            "bytes": ext_bytes,
            "dirs": ext_dirs,
            "skipped_internal_dirs": skipped_ext_dirs,
        },
        "login_data": login_data,
        "cookies": cookies_db,
        "recommended_parts": [
            part
            for part, item in (
                ("storage", storage),
                ("bookmarks", bookmarks),
                ("history", history),
            )
            if item["available"]
        ],
    }
