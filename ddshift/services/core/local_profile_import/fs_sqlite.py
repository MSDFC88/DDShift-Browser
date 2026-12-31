"""Filesystem safety, lock detection, and WAL-safe SQLite helpers for local profile import."""

from __future__ import annotations

from contextlib import closing
import hashlib
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
from typing import Any

from .. import db, state_sync


class SourceProfileRunningError(ValueError):
    """Raised when the source browser directory holds an active lock and force=False."""


class LocalProfileImportError(OSError):
    """Raised when local profile import fails during staging or commit (with rollback status)."""

    def __init__(
        self,
        step: str,
        message: str,
        *,
        rolled_back: bool = True,
        rollback_path: str | None = None,
    ):
        self.step = step
        self.rolled_back = rolled_back
        self.rollback_path = rollback_path
        super().__init__(message)


VALID_IMPORT_PARTS = frozenset(
    {"storage", "bookmarks", "history", "extensions_data", "login_data", "cookies"}
)
DEFAULT_IMPORT_PARTS = ("storage", "bookmarks", "history")

_PROFILE_MARKERS = (
    "Local Storage",
    "LocalStorage",
    "Session Storage",
    "SessionStorage",
    "IndexedDB",
    "WebStorage",
    "Bookmarks",
    "History",
    "Login Data",
    "Login Data For Account",
    "Cookies",
    "Preferences",
    "Local Extension Settings",
)
_EXTENSION_DATA_DIRS = (
    "Local Extension Settings",
    "Sync Extension Settings",
    "Managed Extension Settings",
    # Intentionally exclude `Extension State` (Chromium's internal ExtensionService
    # StateStore LevelDB): copying it across browser versions/engines (e.g. AdsPower
    # SunBrowser -> DDShift Chromium 159) can leave stale keep-alive/background-page
    # state for extensions that are not installed (Issue #35).
)
_EXCLUDED_INTERNAL_EXTENSION_DIRS = ("Extension State",)
_FIREFOX_MARKERS = ("places.sqlite", "prefs.js", "cookies.sqlite", "key4.db", "logins.json")
_CHROME_EXT_ID_RE = re.compile(r"^[a-p]{32}$")
_INTERNAL_CHROME_COMPONENT_IDS = frozenset({
    "ahfgeienlihckogmohjhadlkjgocpleb",  # Chrome Web Store built-in
    "mhjfbmdgcfjbbpaeojofohoefgiehjai",  # Chrome PDF Viewer
    "pkedcjkdefgpdelpbcmbmeomcjbeemfm",  # Chrome Media Router
    "nmmhkkegccagdldgiimedpiccmgmieda",  # Chrome Web Store Payments
})
_LOCK_MARKER_NAMES = ("SingletonLock", "SingletonSocket", "SingletonCookie", "lockfile", "Lockfile")
_MOCK_KEYCHAIN_KEY_MAC = hashlib.pbkdf2_hmac("sha1", b"peanuts", b"saltysalt", 1003, dklen=16)
_MOCK_KEYCHAIN_KEY_LINUX = hashlib.pbkdf2_hmac("sha1", b"peanuts", b"saltysalt", 1, dklen=16)


def _facade(name: str, default: Any) -> Any:
    """Resolve a symbol through the package facade so monkeypatches on ``local_profile_import`` apply."""
    mod = sys.modules.get("ddshift.services.core.local_profile_import")
    if mod is not None and hasattr(mod, name):
        return getattr(mod, name)
    return default


def _is_safe_child(path: Path, root: Path) -> bool:
    if path.is_symlink():
        return False
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False
    return resolved == root or resolved.is_relative_to(root)


def _has_profile_markers(profile_dir: Path) -> bool:
    for name in _PROFILE_MARKERS:
        if (profile_dir / name).exists():
            return True
    if (profile_dir / "Network" / "Cookies").exists():
        return True
    return False


def resolve_chromium_profile_dir(raw_path: str) -> tuple[Path, Path]:
    """Resolve a user-provided path into ``(user_data_root, profile_subdir)``.

    Accepts either a Chromium/AdsPower User Data Dir containing ``Default/``
    or a direct ``Default/`` / ``Profile N/`` directory. Rejects symlinks and
    arbitrary non-Chromium directories.
    """
    text = (raw_path or "").strip()
    if not text:
        raise ValueError("请输入本地浏览器配置目录路径")
    candidate = Path(text).expanduser()
    if candidate.is_symlink():
        raise ValueError("不支持符号链接目录，请选择真实的本地配置目录")
    if not candidate.exists() or not candidate.is_dir():
        raise ValueError("指定的本地目录不存在或不是文件夹")

    root = candidate.resolve(strict=True)
    default_sub = root / "Default"
    if default_sub.is_dir() and not default_sub.is_symlink() and _has_profile_markers(default_sub):
        return root, default_sub

    if _has_profile_markers(root):
        # User pointed directly at Default/ or Profile 1/
        parent = root.parent if (root.parent / "Local State").is_file() else root
        return parent, root

    # Some browsers (e.g. Dolphin Anty) nest the Chromium user_data_dir under `data_dir/`
    for sub_name in ("Default", "Profile 1"):
        sub = root / sub_name
        if sub.is_dir() and not sub.is_symlink() and _has_profile_markers(sub):
            return root, sub
    data_sub = root / "data_dir"
    if data_sub.is_dir() and not data_sub.is_symlink():
        dd = data_sub / "Default"
        if dd.is_dir() and not dd.is_symlink() and _has_profile_markers(dd):
            return data_sub, dd
        if _has_profile_markers(data_sub):
            return data_sub, data_sub

    raise ValueError(
        "该目录不是有效的 Chromium 浏览器配置目录（未找到 Default/、Local Storage、Bookmarks 或 History）"
    )


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _detect_source_running(user_data_root: Path, profile_dir: Path) -> bool:
    for base in {user_data_root, profile_dir}:
        singleton_lock = base / "SingletonLock"
        stale_singleton = False
        if os.path.lexists(singleton_lock):
            if os.path.islink(singleton_lock):
                try:
                    target = os.readlink(singleton_lock)
                except OSError:
                    return True
                tail = target.rsplit("-", 1)[-1]
                if tail.isdigit():
                    if _pid_is_alive(int(tail)):
                        return True
                    # Symlink points to a dead PID left behind by an abruptly stopped Chromium.
                    stale_singleton = True
                else:
                    return True
            else:
                return True

        for name in _LOCK_MARKER_NAMES:
            if name == "SingletonLock":
                continue
            if stale_singleton and name in ("SingletonSocket", "SingletonCookie"):
                continue
            p = base / name
            # Chromium creates Singleton* as symlinks/sockets on POSIX, so use lexists().
            if os.path.lexists(p):
                return True
    return False


def _dir_size(path: Path, root: Path, *, excluded: frozenset[str] = state_sync.CHROMIUM_EXCLUDED_SUBDIRS) -> int:
    if not path.is_dir() or not _is_safe_child(path, root):
        return 0
    total = 0
    for item in path.rglob("*"):
        if item.is_symlink() or not item.is_file():
            continue
        if not _is_safe_child(item, root):
            continue
        rel = item.relative_to(path)
        if any(part in excluded for part in rel.parts) or rel.name == "LOCK":
            continue
        try:
            total += item.stat().st_size
        except OSError:
            pass
    return total


def _sqlite_bundle_size(db_path: Path, root: Path) -> int:
    if not db_path.is_file() or not _is_safe_child(db_path, root):
        return 0
    total = 0
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = Path(str(db_path) + suffix)
        if p.is_file() and _is_safe_child(p, root):
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def _stage_sqlite_readonly(src: Path, root: Path, tmp_dir: Path) -> Path | None:
    """Copy a SQLite file and its WAL/SHM/journal companions into ``tmp_dir`` read-only."""
    if not src.is_file() or not _is_safe_child(src, root):
        return None
    staged = tmp_dir / src.name
    shutil.copy2(src, staged)
    for suffix in ("-wal", "-shm", "-journal"):
        comp = Path(str(src) + suffix)
        if comp.is_file() and _is_safe_child(comp, root):
            shutil.copy2(comp, Path(str(staged) + suffix))
    return staged


def copy_sqlite_wal_safe(src: Path, dst: Path, *, source_root: Path | None = None) -> int:
    """Copy a SQLite database into ``dst`` via a read-only staged ``sqlite3.backup``.

    Never writes to the source directory (even for WAL ``-shm`` creation) and
    produces a clean, self-contained SQLite file at ``dst`` with no stale WAL files.
    """
    root = source_root.resolve() if source_root is not None else src.parent.resolve()
    if not src.is_file() or not _is_safe_child(src, root):
        return 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("-wal", "-shm", "-journal"):
        Path(str(dst) + suffix).unlink(missing_ok=True)
    tmp_out = dst.parent / f".{dst.name}.tmp-{os.getpid()}"
    try:
        with tempfile.TemporaryDirectory(prefix="ddshift-sqlite-stage-") as td:
            staged = _stage_sqlite_readonly(src, root, Path(td))
            if staged is None:
                return 0
            try:
                with closing(sqlite3.connect(str(staged))) as src_conn:
                    with closing(sqlite3.connect(str(tmp_out))) as dst_conn:
                        src_conn.backup(dst_conn)
            except sqlite3.DatabaseError:
                # Non-SQLite or corrupt file: fall back to byte copy of main file only
                tmp_out.unlink(missing_ok=True)
                shutil.copy2(staged, tmp_out)
        os.replace(tmp_out, dst)
        return dst.stat().st_size
    finally:
        tmp_out.unlink(missing_ok=True)


def _copy_safe_tree(src: Path, dst: Path, root: Path) -> int:
    if not src.is_dir() or not _is_safe_child(src, root):
        return 0
    total = 0
    for item in src.rglob("*"):
        if item.is_symlink() or not item.is_file():
            continue
        if not _is_safe_child(item, root):
            continue
        rel = item.relative_to(src)
        if any(part in state_sync.CHROMIUM_EXCLUDED_SUBDIRS for part in rel.parts) or rel.name == "LOCK":
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, out)
        total += out.stat().st_size
    return total


def _verify_staged_sqlite(path: Path, part_label: str) -> None:
    ok, detail = db.check_db_integrity(path, quick=True)
    if not ok:
        raise LocalProfileImportError(
            part_label,
            f"「{part_label}」暂存数据库完整性校验失败，原环境未被修改：{detail}",
            rolled_back=True,
        )


def _remove_path_any(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def _sqlite_companion_paths(base: Path) -> list[Path]:
    return [Path(str(base) + suffix) for suffix in ("-wal", "-shm", "-journal")]


def _sqlite_bundle_paths(base: Path) -> list[Path]:
    return [Path(str(base) + suffix) for suffix in ("", "-wal", "-shm", "-journal")]


def _swap_entry(src: Path, dst: Path) -> None:
    """Atomically move a file or directory ``src`` onto non-existent ``dst`` on the same filesystem."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)
