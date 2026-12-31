"""Multi-browser parent-directory scanning and unambiguous profile batch matching."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .. import cookies as cookie_store
from .fs_sqlite import (
    _EXTENSION_DATA_DIRS,
    _FIREFOX_MARKERS,
    _detect_source_running,
    _has_profile_markers,
)


def _is_firefox_profile_dir(path: Path) -> bool:
    """Detect a Firefox / AdsPower FlowerBrowser (Gecko) profile folder."""
    if any((path / m).exists() for m in _FIREFOX_MARKERS):
        return True
    try:
        for sub in path.iterdir():
            if sub.is_symlink() or not sub.is_dir() or sub.name.startswith("."):
                continue
            if "default" in sub.name.lower() and any((sub / m).exists() for m in _FIREFOX_MARKERS):
                return True
    except OSError:
        pass
    return False


# Declarative multi-browser source profile table (core scan/import stays 100% generic Chromium).
# Each entry only specifies candidate cache subpaths, optional inner wrapper dir (e.g. Dolphin `data_dir`),
# and whether underscore-prefix matching (e.g. AdsPower `k100c34j_h14usit`) defaults to enabled.
BATCH_SOURCE_PROFILES: tuple[dict[str, Any], ...] = (
    {
        "id": "adspower",
        "label": "AdsPower",
        "path_tokens": ("adspower", "cwd_global"),
        "candidate_rels": (("cwd_global", "source", "cache"), ("source", "cache"), ("cwd_global", "cache"), ("cache",)),
        "inner_dirs": (),
        "default_prefix_match": True,
    },
    {
        "id": "dolphin_anty",
        "label": "Dolphin Anty",
        "path_tokens": ("dolphin_anty", "dolphin-anty"),
        "candidate_rels": (("browser_profiles",),),
        "inner_dirs": ("data_dir",),
        "default_prefix_match": False,
    },
    {
        "id": "bitbrowser",
        "label": "BitBrowser",
        "path_tokens": ("bitbrowser",),
        "candidate_rels": (("cache",), ("browser_profiles",)),
        "inner_dirs": (),
        "default_prefix_match": False,
    },
    {
        "id": "chromium",
        "label": "Chromium / Chrome / Edge",
        "path_tokens": (),
        "candidate_rels": (("cache",),),
        "inner_dirs": (),
        "default_prefix_match": False,
    },
)

_BATCH_INNER_WRAPPERS: tuple[str, ...] = tuple(
    dict.fromkeys(w for prof in BATCH_SOURCE_PROFILES for w in prof["inner_dirs"])
)
_BATCH_ROOT_CANDIDATE_RELS: tuple[tuple[str, ...], ...] = (
    (),
    ("cache",),
    ("source", "cache"),
    ("cwd_global", "cache"),
    ("cwd_global", "source", "cache"),
    ("browser_profiles",),
)
_IGNORED_PREFIX_SUFFIXES = frozenset({"backup", "bak", "old", "copy", "tmp", "temp", "trash", "orig"})


def _detect_source_hint(path: Path) -> str:
    low = str(path).lower()
    for prof in BATCH_SOURCE_PROFILES:
        if any(tok in low for tok in prof["path_tokens"]):
            return str(prof["id"])
    return "generic"


def _resolve_child_chromium_pair(child: Path) -> tuple[Path, Path] | None:
    default_sub = child / "Default"
    if default_sub.is_dir() and not default_sub.is_symlink() and _has_profile_markers(default_sub):
        return (child, default_sub)
    if _has_profile_markers(child):
        return (child, child)
    for wrapper in _BATCH_INNER_WRAPPERS:
        inner = child / wrapper
        if inner.is_symlink() or not inner.is_dir():
            continue
        inner_def = inner / "Default"
        if inner_def.is_dir() and not inner_def.is_symlink() and _has_profile_markers(inner_def):
            return (inner, inner_def)
        if _has_profile_markers(inner):
            return (inner, inner)
    return None


def _list_direct_profile_subdirs(root: Path) -> list[tuple[str, Path, Path]]:
    found: list[tuple[str, Path, Path]] = []
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return found
    for child in children:
        if child.name.startswith(".") or child.is_symlink() or not child.is_dir():
            continue
        pair = _resolve_child_chromium_pair(child)
        if pair is not None:
            found.append((child.name, pair[0], pair[1]))
    return found


def _list_unsupported_firefox_subdirs(root: Path) -> list[dict[str, Any]]:
    """Return Firefox / Gecko child directories (e.g. AdsPower FlowerBrowser) that lack Chromium markers."""
    found: list[dict[str, Any]] = []
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return found
    for child in children:
        if child.name.startswith(".") or child.is_symlink() or not child.is_dir():
            continue
        if _resolve_child_chromium_pair(child) is not None:
            continue
        if _is_firefox_profile_dir(child):
            prefix = child.name.split("_", 1)[0].strip() if "_" in child.name else child.name.strip()
            found.append({
                "folder_name": child.name,
                "source_dir": str(child),
                "prefix": prefix,
                "is_flower": child.name.lower().endswith("_flower"),
                "engine": "gecko",
                "reason": "检测到 Firefox / Gecko 内核目录（如 AdsPower FlowerBrowser），DDShift 当前仅支持 Chromium 159，无法直接拷贝 Gecko 存储；请通过 TXT/CSV 导出迁移 Cookie 与书签。",
            })
    return found


def resolve_local_profile_batch_root(raw_path: str) -> tuple[Path, list[tuple[str, Path, Path]]]:
    """Resolve a Chromium / anti-detect browser parent directory into ``(root, [(folder_name, udd, profile_sub), ...])``.

    Always checks direct child folders first; only if none are Chromium profiles does it
    probe candidate cache subpaths declared in ``_BATCH_ROOT_CANDIDATE_RELS``.
    """
    text = (raw_path or "").strip()
    if not text:
        raise ValueError("请输入本地浏览器缓存总目录路径")
    candidate = Path(text).expanduser()
    if candidate.is_symlink():
        raise ValueError("不支持符号链接目录，请选择真实的本地缓存总目录")
    if not candidate.exists() or not candidate.is_dir():
        raise ValueError("指定的总目录不存在或不是文件夹")

    base = candidate.resolve(strict=True)
    firefox_only_root: Path | None = None
    for rel in _BATCH_ROOT_CANDIDATE_RELS:
        probe = base.joinpath(*rel) if rel else base
        if probe.is_symlink() or not probe.is_dir():
            continue
        items = _list_direct_profile_subdirs(probe)
        if items:
            return probe, items
        if firefox_only_root is None and _list_unsupported_firefox_subdirs(probe):
            firefox_only_root = probe

    if firefox_only_root is not None:
        return firefox_only_root, []

    raise ValueError(
        "未在该目录下找到包含浏览器配置的子文件夹（请指向包含各环境子目录的缓存文件夹，如 cache、browser_profiles 或 cwd_global/source/cache）。"
    )


def _fast_detect_available_parts(profile_dir: Path) -> list[str]:
    """O(1) marker check for batch scanning hundreds of profile folders without opening SQLite or walking trees."""
    avail: list[str] = []
    if any((profile_dir / name).exists() for name in ("Local Storage", "LocalStorage", "Session Storage", "SessionStorage", "IndexedDB", "WebStorage")):
        avail.append("storage")
    if (profile_dir / "Bookmarks").is_file():
        avail.append("bookmarks")
    if (profile_dir / "History").is_file():
        avail.append("history")
    if any((profile_dir / d).is_dir() for d in _EXTENSION_DATA_DIRS):
        avail.append("extensions_data")
    if any((profile_dir / f).is_file() for f in ("Login Data", "Login Data For Account")):
        avail.append("login_data")
    if (profile_dir / "Network" / "Cookies").is_file() or (profile_dir / "Cookies").is_file():
        avail.append("cookies")
    return avail


def scan_local_profile_batch(
    raw_root: str,
    profiles: Iterable[dict[str, Any]],
    *,
    profile_ids: set[str] | None = None,
    imported_map: dict[str, dict[str, Any]] | None = None,
    allow_prefix_match: bool | None = None,
) -> dict[str, Any]:
    """Match child profile folders under ``raw_root`` strictly & unambiguously to existing DDShift profiles.

    Priority tiers (lower wins):
      0. exact ``external_id``
      1. exact ``name``
      2. exact ``id``
      3. first-underscore prefix (e.g. ``k100c34j_h14usit`` -> ``k100c34j``) against ``external_id``
         (enabled when ``allow_prefix_match=True``, or automatically when ``allow_prefix_match=None``
         and the resolved root matches a source profile with ``default_prefix_match=True``, e.g. AdsPower)

    If multiple Chromium folders tie at the best tier for the same profile, all of them
    are marked ambiguous and skipped to prevent cross-account mix-ups.
    """
    resolved_root, entries = resolve_local_profile_batch_root(raw_root)
    source_hint = _detect_source_hint(resolved_root)
    if allow_prefix_match is None:
        prof_meta = next((p for p in BATCH_SOURCE_PROFILES if p["id"] == source_hint), None)
        prefix_enabled = bool(prof_meta["default_prefix_match"]) if prof_meta else False
    else:
        prefix_enabled = bool(allow_prefix_match)
    unsupported_dirs = _list_unsupported_firefox_subdirs(resolved_root)
    history = imported_map or {}
    by_ext: dict[str, list[dict[str, Any]]] = {}
    by_name: dict[str, list[dict[str, Any]]] = {}
    by_id: dict[str, list[dict[str, Any]]] = {}
    for prof in profiles:
        pid = str(prof.get("id") or "").strip()
        if not pid:
            continue
        if profile_ids is not None and pid not in profile_ids:
            continue
        ext = str(prof.get("external_id") or "").strip().lower()
        name = str(prof.get("name") or "").strip().lower()
        if ext:
            by_ext.setdefault(ext, []).append(prof)
        if name:
            by_name.setdefault(name, []).append(prof)
        by_id.setdefault(pid.lower(), []).append(prof)

    matched: list[dict[str, Any]] = []
    unmatched_dirs: list[dict[str, str]] = []
    ambiguous: list[dict[str, Any]] = []
    # pid -> list[(tier, match_by, folder_name, udd_root, prof_sub, chosen)]
    candidates_by_pid: dict[str, list[tuple[int, str, str, Path, Path, dict[str, Any]]]] = {}

    for folder_name, udd_root, prof_sub in entries:
        key = folder_name.strip().lower()
        prefix = ""
        suffix = ""
        if "_" in key:
            prefix, suffix = key.split("_", 1)
            prefix = prefix.strip()
            suffix = suffix.strip()
        chosen: dict[str, Any] | None = None
        match_by = ""
        tier = 99
        is_ambig = False
        ambig_reason = ""
        tiers: list[tuple[int, str, str, dict[str, list[dict[str, Any]]]]] = [
            (0, "external_id", key, by_ext),
            (1, "name", key, by_name),
            (2, "id", key, by_id),
        ]
        if prefix_enabled and prefix and prefix != key and suffix not in _IGNORED_PREFIX_SUFFIXES:
            tiers.append((3, "external_id_prefix", prefix, by_ext))
        for t_rank, label, lookup, index in tiers:
            hits = index.get(lookup)
            if not hits:
                continue
            if len(hits) > 1:
                is_ambig = True
                ambig_reason = f"同时匹配到 {len(hits)} 个环境（按 {label}），已跳过防止串号"
                break
            chosen = hits[0]
            match_by = label
            tier = t_rank
            break

        if is_ambig:
            ambiguous.append({"folder_name": folder_name, "source_dir": str(udd_root), "reason": ambig_reason})
            continue
        if chosen is None:
            unmatched_dirs.append({"folder_name": folder_name, "source_dir": str(udd_root)})
            continue

        pid = str(chosen["id"])
        candidates_by_pid.setdefault(pid, []).append((tier, match_by, folder_name, udd_root, prof_sub, chosen))

    for pid, cands in candidates_by_pid.items():
        cands.sort(key=lambda c: (c[0], c[2].lower()))
        best_tier = cands[0][0]
        winners = [c for c in cands if c[0] == best_tier]
        losers = [c for c in cands if c[0] > best_tier]
        if len(winners) > 1:
            names_joined = ", ".join(c[2] for c in winners)
            pname = str(winners[0][5].get("name") or pid)
            for _, _, fname, udd_root, _, _ in cands:
                ambiguous.append({
                    "folder_name": fname,
                    "source_dir": str(udd_root),
                    "reason": f"目标环境「{pname}」同时匹配到多个同优先级目录（{names_joined}），已全部跳过防止串号",
                })
            continue

        _, match_by, folder_name, udd_root, prof_sub, chosen = winners[0]
        for _, _, fname, l_udd, _, _ in losers:
            ambiguous.append({
                "folder_name": fname,
                "source_dir": str(l_udd),
                "reason": f"目标环境「{chosen.get('name', pid)}」已被更高优先级目录 {folder_name} 匹配，已跳过防止覆盖",
            })

        avail = _fast_detect_available_parts(prof_sub)
        source_running = _detect_source_running(udd_root, prof_sub)
        target_running = str(chosen.get("status") or "") == "running"
        udd_target_raw = str(chosen.get("user_data_dir") or "").strip()
        target_has_cookies = False
        if udd_target_raw:
            tpath = Path(udd_target_raw)
            target_has_cookies = (
                cookie_store.has_pending_session_cookies(tpath)
                or (tpath / cookie_store.CHROMIUM_PORTABLE_FILENAME).exists()
            )
        prev_imp = history.get(pid) or {}
        prev_parts = sorted(str(x) for x in (prev_imp.get("parts") or []) if x)
        matched.append({
            "profile_id": pid,
            "profile_name": str(chosen.get("name") or pid),
            "external_id": str(chosen.get("external_id") or ""),
            "folder_name": folder_name,
            "source_dir": str(udd_root),
            "match_by": match_by,
            "is_flower": source_hint == "adspower" and folder_name.lower().endswith("_flower"),
            "available_parts": avail,
            "source_running": source_running,
            "target_running": target_running,
            "target_has_cookies": target_has_cookies,
            "already_imported": bool(prev_parts),
            "last_imported_at": prev_imp.get("at") if prev_parts else None,
            "last_imported_parts": prev_parts,
        })

    matched.sort(key=lambda m: (str(m["folder_name"]).lower(), str(m["profile_name"]).lower()))
    ambiguous.sort(key=lambda a: str(a["folder_name"]).lower())

    return {
        "root_dir": str(resolved_root),
        "source_hint": source_hint,
        "prefix_match_enabled": prefix_enabled,
        "matched": matched,
        "unmatched_dirs": unmatched_dirs,
        "ambiguous": ambiguous,
        "unsupported_dirs": unsupported_dirs,
        "summary": {
            "total_dirs": len(entries),
            "matched_count": len(matched),
            "unmatched_count": len(unmatched_dirs),
            "ambiguous_count": len(ambiguous),
            "unsupported_count": len(unsupported_dirs),
            "already_imported_count": sum(1 for m in matched if m["already_imported"]),
            "running_source_count": sum(1 for m in matched if m["source_running"]),
            "running_target_count": sum(1 for m in matched if m["target_running"]),
        },
    }
