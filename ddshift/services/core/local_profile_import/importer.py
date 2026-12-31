"""Transactional single-profile importer with staging, verification, and atomic rollback."""

from __future__ import annotations

from collections.abc import Iterable
import json
from pathlib import Path
import shutil
from typing import Any
import uuid

from .. import cookies as cookie_store
from .fs_sqlite import (
    DEFAULT_IMPORT_PARTS,
    VALID_IMPORT_PARTS,
    LocalProfileImportError,
    SourceProfileRunningError,
    _EXTENSION_DATA_DIRS,
    _copy_safe_tree,
    _detect_source_running,
    _dir_size,
    _facade,
    _remove_path_any,
    _sqlite_bundle_paths,
    _sqlite_bundle_size,
    _sqlite_companion_paths,
    _swap_entry,
    _verify_staged_sqlite,
    copy_sqlite_wal_safe,
    resolve_chromium_profile_dir,
)
from .inspector import (
    _inspect_bookmarks,
    _inspect_cookies_db,
    _inspect_history,
    _inspect_login_data,
)


def import_local_profile_dir(
    target_user_data_dir: str | Path,
    raw_path: str,
    parts: Iterable[str] = DEFAULT_IMPORT_PARTS,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Copy whitelisted browser state from a local Chromium/AdsPower profile into ``target_user_data_dir``.

    Uses same-filesystem staging + integrity verification + transactional swap with automatic rollback,
    so failures never destroy the target profile's existing login state.
    """
    user_data_root, src_profile = resolve_chromium_profile_dir(raw_path)
    src_root = src_profile.resolve(strict=True)
    target_path = Path(target_user_data_dir)
    target_path.mkdir(mode=0o700, parents=True, exist_ok=True)
    target_root = target_path.resolve()
    if src_root == target_root or src_root == (target_root / "Default"):
        raise ValueError("源目录不能与目标环境目录相同")

    wanted = [p.strip() for p in parts if isinstance(p, str) and p.strip()]
    invalid = [p for p in wanted if p not in VALID_IMPORT_PARTS]
    if invalid:
        raise ValueError(f"不支持的导入项：{', '.join(invalid)}")
    if not wanted:
        raise ValueError("请至少勾选一项要导入的数据")
    wanted_set = set(wanted)

    warnings: list[str] = []
    if _detect_source_running(user_data_root, src_profile):
        if not force:
            raise SourceProfileRunningError(
                "检测到源浏览器目录存在进程运行锁（原浏览器可能仍在运行），直接拷贝可能导致数据残缺。"
                "请先关闭原 AdsPower / Chrome 窗口，或勾选「忽略运行锁强制导入」后重试。"
            )
        warnings.append("已按强制导入模式跳过源目录运行锁检查；如登录后状态异常，请关闭原浏览器窗口再重新导入一次。")

    dst_default = target_path / "Default"
    token = uuid.uuid4().hex[:10]
    stage_root = target_path / f".import-stage-{token}"
    rollback_root = target_path / f".import-rollback-{token}"
    stage_default = stage_root / "Default"
    stage_default.mkdir(mode=0o700, parents=True, exist_ok=True)
    rollback_root.mkdir(mode=0o700, parents=False, exist_ok=False)

    imported_parts: list[str] = []
    bytes_by_part: dict[str, int] = {}
    counts: dict[str, int] = {}
    swaps: list[tuple[str, Path, Path]] = []
    removals: list[tuple[str, Path]] = []
    step = "stage_init"
    keep_rollback = False

    def _copy_sqlite(src: Path, dst: Path, *, source_root: Path | None = None) -> int:
        fn = _facade("copy_sqlite_wal_safe", copy_sqlite_wal_safe)
        return fn(src, dst, source_root=source_root)

    def _do_swap(src: Path, dst: Path) -> None:
        fn = _facade("_swap_entry", _swap_entry)
        fn(src, dst)

    try:
        # Phase 1: Stage & verify all selected items without modifying live dst_default.
        if "storage" in wanted_set:
            step = "storage"
            total = 0
            # 1) Local Storage: prefer newer SQLite (Chromium 159+) when both formats coexist
            src_ls_ldb = src_profile / "Local Storage"
            src_ls_sql = src_profile / "LocalStorage"
            has_ls_ldb = _dir_size(src_ls_ldb, src_root) > 0
            has_ls_sql = _sqlite_bundle_size(src_ls_sql, src_root) > 0
            if has_ls_sql:
                staged_sql = stage_default / "LocalStorage"
                total += _copy_sqlite(src_ls_sql, staged_sql, source_root=src_root)
                _verify_staged_sqlite(staged_sql, "storage/LocalStorage")
                swaps.append(("storage", staged_sql, dst_default / "LocalStorage"))
                removals.append(("storage", dst_default / "Local Storage"))
                for p in _sqlite_companion_paths(dst_default / "LocalStorage"):
                    removals.append(("storage", p))
            elif has_ls_ldb:
                staged_ls = stage_default / "Local Storage"
                total += _copy_safe_tree(src_ls_ldb, staged_ls, src_root)
                if staged_ls.is_dir():
                    swaps.append(("storage", staged_ls, dst_default / "Local Storage"))
                    for p in _sqlite_bundle_paths(dst_default / "LocalStorage"):
                        removals.append(("storage", p))

            # 2) Session Storage: same dual SQLite / LevelDB precedence
            src_ss_ldb = src_profile / "Session Storage"
            src_ss_sql = src_profile / "SessionStorage"
            has_ss_ldb = _dir_size(src_ss_ldb, src_root) > 0
            has_ss_sql = _sqlite_bundle_size(src_ss_sql, src_root) > 0
            if has_ss_sql:
                staged_sql = stage_default / "SessionStorage"
                total += _copy_sqlite(src_ss_sql, staged_sql, source_root=src_root)
                _verify_staged_sqlite(staged_sql, "storage/SessionStorage")
                swaps.append(("storage", staged_sql, dst_default / "SessionStorage"))
                removals.append(("storage", dst_default / "Session Storage"))
                for p in _sqlite_companion_paths(dst_default / "SessionStorage"):
                    removals.append(("storage", p))
            elif has_ss_ldb:
                staged_ss = stage_default / "Session Storage"
                total += _copy_safe_tree(src_ss_ldb, staged_ss, src_root)
                if staged_ss.is_dir():
                    swaps.append(("storage", staged_ss, dst_default / "Session Storage"))
                    for p in _sqlite_bundle_paths(dst_default / "SessionStorage"):
                        removals.append(("storage", p))

            # 3) IndexedDB (supports both *.indexeddb.leveldb and Chromium 159 SQLite bucket files)
            src_idb = src_profile / "IndexedDB"
            if _dir_size(src_idb, src_root) > 0:
                staged_idb = stage_default / "IndexedDB"
                total += _copy_safe_tree(src_idb, staged_idb, src_root)
                if staged_idb.is_dir():
                    swaps.append(("storage", staged_idb, dst_default / "IndexedDB"))

            # 4) WebStorage (QuotaManager + storage buckets)
            src_ws = src_profile / "WebStorage"
            if _dir_size(src_ws, src_root) > 0:
                staged_ws = stage_default / "WebStorage"
                total += _copy_safe_tree(src_ws, staged_ws, src_root)
                if staged_ws.is_dir():
                    swaps.append(("storage", staged_ws, dst_default / "WebStorage"))

            bytes_by_part["storage"] = total
            if total > 0:
                imported_parts.append("storage")

        if "bookmarks" in wanted_set:
            step = "bookmarks"
            bm_info = _inspect_bookmarks(src_profile, src_root)
            if bm_info["available"]:
                src_bm = src_profile / "Bookmarks"
                staged_bm = stage_default / "Bookmarks"
                shutil.copy2(src_bm, staged_bm)
                try:
                    json.loads(staged_bm.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, ValueError) as exc:
                    raise LocalProfileImportError(
                        "bookmarks",
                        f"「bookmarks」书签 JSON 校验失败，原环境未被修改：{exc}",
                        rolled_back=True,
                    ) from exc
                swaps.append(("bookmarks", staged_bm, dst_default / "Bookmarks"))
                removals.append(("bookmarks", dst_default / "Bookmarks.bak"))
                removals.append(("bookmarks", dst_default / "BookmarkMergedSurfaceOrdering"))
                bytes_by_part["bookmarks"] = staged_bm.stat().st_size
                counts["bookmarks"] = bm_info["count"]
                imported_parts.append("bookmarks")
            else:
                bytes_by_part["bookmarks"] = 0
                counts["bookmarks"] = 0

        if "history" in wanted_set:
            step = "history"
            hist_info = _inspect_history(src_profile, src_root)
            total = 0
            if hist_info["available"]:
                staged_hist = stage_default / "History"
                total += _copy_sqlite(src_profile / "History", staged_hist, source_root=src_root)
                _verify_staged_sqlite(staged_hist, "history/History")
                swaps.append(("history", staged_hist, dst_default / "History"))
                for p in _sqlite_companion_paths(dst_default / "History"):
                    removals.append(("history", p))
                fav = src_profile / "Favicons"
                if _sqlite_bundle_size(fav, src_root) > 0:
                    staged_fav = stage_default / "Favicons"
                    total += _copy_sqlite(fav, staged_fav, source_root=src_root)
                    _verify_staged_sqlite(staged_fav, "history/Favicons")
                    swaps.append(("history", staged_fav, dst_default / "Favicons"))
                    for p in _sqlite_companion_paths(dst_default / "Favicons"):
                        removals.append(("history", p))
                imported_parts.append("history")
            bytes_by_part["history"] = total
            counts["history"] = hist_info["count"]

        if "extensions_data" in wanted_set:
            step = "extensions_data"
            total = 0
            for d in _EXTENSION_DATA_DIRS:
                src_sub = src_profile / d
                if _dir_size(src_sub, src_root) > 0:
                    staged_sub = stage_default / d
                    total += _copy_safe_tree(src_sub, staged_sub, src_root)
                    if staged_sub.is_dir():
                        swaps.append(("extensions_data", staged_sub, dst_default / d))
            bytes_by_part["extensions_data"] = total
            if total > 0:
                imported_parts.append("extensions_data")

        if "login_data" in wanted_set:
            step = "login_data"
            ld_info = _inspect_login_data(src_profile, src_root)
            total = 0
            for fname in ("Login Data", "Login Data For Account"):
                src_ld = src_profile / fname
                if _sqlite_bundle_size(src_ld, src_root) > 0:
                    staged_ld = stage_default / fname
                    total += _copy_sqlite(src_ld, staged_ld, source_root=src_root)
                    _verify_staged_sqlite(staged_ld, f"login_data/{fname}")
                    swaps.append(("login_data", staged_ld, dst_default / fname))
                    for p in _sqlite_companion_paths(dst_default / fname):
                        removals.append(("login_data", p))
            bytes_by_part["login_data"] = total
            counts["login_data"] = ld_info["count"]
            if total > 0:
                imported_parts.append("login_data")
                if ld_info.get("warning"):
                    warnings.append(ld_info["warning"])

        if "cookies" in wanted_set:
            step = "cookies"
            ck_info = _inspect_cookies_db(src_profile, src_root)
            src_ck = src_profile / "Network" / "Cookies"
            if _sqlite_bundle_size(src_ck, src_root) == 0:
                src_ck = src_profile / "Cookies"
            total = 0
            if _sqlite_bundle_size(src_ck, src_root) > 0:
                had_existing_encrypted_cookies = (
                    cookie_store.has_pending_session_cookies(target_path)
                    or (target_path / cookie_store.CHROMIUM_PORTABLE_FILENAME).exists()
                )
                staged_ck = stage_default / "Network" / "Cookies"
                total += _copy_sqlite(src_ck, staged_ck, source_root=src_root)
                _verify_staged_sqlite(staged_ck, "cookies/Cookies")
                swaps.append(("cookies", staged_ck, dst_default / "Network" / "Cookies"))
                for p in _sqlite_companion_paths(dst_default / "Network" / "Cookies"):
                    removals.append(("cookies", p))
                for p in _sqlite_bundle_paths(dst_default / "Cookies"):
                    removals.append(("cookies", p))
                # Clear portable/pending cookie caches so Chromium uses the newly imported DB
                removals.append(("cookies", target_path / cookie_store.CHROMIUM_PORTABLE_FILENAME))
                removals.append(("cookies", target_path / cookie_store.PENDING_SESSION_FILENAME))
                imported_parts.append("cookies")
                if had_existing_encrypted_cookies:
                    warnings.append("已覆盖并清除了该环境原有的 Cookie 快照/待注入队列（含之前通过 TXT/表格导入的 Cookie）。")
                if ck_info.get("compatibility") in ("incompatible", "likely_incompatible", "same_keychain_only"):
                    if ck_info.get("warning"):
                        warnings.append(ck_info["warning"])
            bytes_by_part["cookies"] = total
            counts["cookies"] = ck_info["count"]

        # Phase 2: Atomic swap into dst_default with automatic rollback on any error.
        dst_default.mkdir(mode=0o700, parents=True, exist_ok=True)
        undo: list[tuple[Path, Path | None]] = []
        rb_seq = 0
        try:
            for op_step, staged_src, live_dst in swaps:
                step = f"commit:{op_step}"
                if live_dst.exists() or live_dst.is_symlink():
                    rb_seq += 1
                    rb_slot = rollback_root / f"rb-{rb_seq:06d}"
                    _do_swap(live_dst, rb_slot)
                    undo.append((live_dst, rb_slot))
                else:
                    undo.append((live_dst, None))
                _do_swap(staged_src, live_dst)

            for rem_step, rem_path in removals:
                step = f"commit:{rem_step}"
                if rem_path.exists() or rem_path.is_symlink():
                    rb_seq += 1
                    rb_slot = rollback_root / f"rem-{rb_seq:06d}"
                    _do_swap(rem_path, rb_slot)
                    undo.append((rem_path, rb_slot))
        except Exception as exc:
            rollback_ok = True
            for live_dst, rb_slot in reversed(undo):
                try:
                    _remove_path_any(live_dst)
                    if rb_slot is not None and (rb_slot.exists() or rb_slot.is_symlink()):
                        _do_swap(rb_slot, live_dst)
                except OSError:
                    rollback_ok = False
            preserved_rb: str | None = None
            if rollback_ok:
                suffix_msg = "已自动回滚保留原环境数据"
            else:
                # Preserve rollback_root when rollback itself failed so the last original copy
                # is never deleted by `finally` (Issue #33).
                keep_rollback = True
                preserved_rb = str(rollback_root)
                suffix_msg = f"回滚过程中出现部分异常，已保留原副本目录 {rollback_root}"
            raise LocalProfileImportError(
                step,
                f"本地目录导入在「{step}」阶段失败（{suffix_msg}）：{exc}",
                rolled_back=rollback_ok,
                rollback_path=preserved_rb,
            ) from exc

        if "bookmarks" in imported_parts and (target_path / "Default" / "Preferences").is_file():
            try:
                from .. import chromium, profile_defaults

                if profile_defaults.get_profile_defaults().get("show_bookmark_bar", True):
                    chromium.ensure_bookmark_bar_preference(target_path, enabled=True, overwrite_existing=False)
            except Exception:  # noqa: BLE001
                pass

        return {
            "source_dir": str(src_profile),
            "requested_parts": sorted(wanted_set),
            "imported_parts": imported_parts,
            "bytes": sum(bytes_by_part.values()),
            "bytes_by_part": bytes_by_part,
            "counts": counts,
            "warnings": warnings,
        }
    except (ValueError, LocalProfileImportError):
        raise
    except Exception as exc:
        raise LocalProfileImportError(
            step,
            f"本地目录导入在「{step}」准备阶段失败，原环境数据未被修改：{exc}",
            rolled_back=True,
        ) from exc
    finally:
        shutil.rmtree(stage_root, ignore_errors=True)
        if not keep_rollback:
            shutil.rmtree(rollback_root, ignore_errors=True)
