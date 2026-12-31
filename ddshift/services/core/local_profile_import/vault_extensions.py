"""Batch Login Data decryption/Vault import and Chrome extension inventory scanning."""

from __future__ import annotations

import base64
from contextlib import closing
import csv
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from typing import Any
from urllib.parse import urlparse

from .fs_sqlite import (
    _CHROME_EXT_ID_RE,
    _INTERNAL_CHROME_COMPONENT_IDS,
    _MOCK_KEYCHAIN_KEY_LINUX,
    _MOCK_KEYCHAIN_KEY_MAC,
    _is_safe_child,
    _sqlite_bundle_size,
    _stage_sqlite_readonly,
    resolve_chromium_profile_dir,
)
from .inspector import _decrypt_v10_with_key


def _inspect_local_state_os_crypt(udd_root: Path) -> dict[str, Any]:
    """Return redacted ``os_crypt`` metadata from ``Local State`` (never raw keys or secrets)."""
    ls_path = udd_root / "Local State"
    if ls_path.is_symlink() or not ls_path.is_file():
        return {"present": False, "os_crypt_keys": [], "has_encrypted_key": False, "encrypted_key_prefix": "", "audit_enabled": None}
    try:
        if ls_path.stat().st_size > 16 * 1024 * 1024:
            return {"present": True, "os_crypt_keys": [], "has_encrypted_key": False, "encrypted_key_prefix": "", "audit_enabled": None}
        raw = json.loads(ls_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {"present": True, "os_crypt_keys": [], "has_encrypted_key": False, "encrypted_key_prefix": "", "audit_enabled": None}
    oc = raw.get("os_crypt") if isinstance(raw, dict) else None
    if not isinstance(oc, dict):
        return {"present": True, "os_crypt_keys": [], "has_encrypted_key": False, "encrypted_key_prefix": "", "audit_enabled": None}
    enc_b64 = oc.get("encrypted_key")
    has_enc = isinstance(enc_b64, str) and bool(enc_b64.strip())
    prefix = ""
    if has_enc:
        try:
            decoded_head = base64.b64decode(enc_b64.strip(), validate=False)[:8]
            for tag in (b"DPAPI", b"APPB"):
                if decoded_head.startswith(tag):
                    prefix = tag.decode("ascii")
                    break
        except Exception:  # noqa: BLE001
            prefix = ""
    audit = oc.get("audit_enabled") if isinstance(oc.get("audit_enabled"), bool) else None
    return {
        "present": True,
        "os_crypt_keys": sorted(str(k) for k in oc.keys())[:20],
        "has_encrypted_key": has_enc,
        "encrypted_key_prefix": prefix,
        "audit_enabled": audit,
    }


def _try_offline_decrypt_password(
    blob: bytes,
    *,
    host_platform: str,
    encrypted_key_prefix: str,
) -> tuple[str | None, str]:
    """Attempt offline decryption using only cryptographically verified Chromium ``peanuts`` mock keychain.

    Unprefixed blobs (neither ``v10``, ``v11``, nor ``v20``) are classified as ``unrecognized_format``
    instead of assumed plaintext so proprietary Base64/hex ciphertexts are never imported into the Vault.
    """
    if not blob:
        return ("", "none")
    if blob.startswith(b"v20"):
        return (None, "app_bound_v20")
    if blob.startswith(b"v11"):
        return (None, "secret_service_v11")
    if blob.startswith(b"v10"):
        if host_platform == "windows" or encrypted_key_prefix in ("DPAPI", "APPB"):
            return (None, "dpapi_v10" if encrypted_key_prefix == "DPAPI" else "v10_encrypted")
        keys = (
            [(_MOCK_KEYCHAIN_KEY_MAC, "mock_keychain_v10"), (_MOCK_KEYCHAIN_KEY_LINUX, "basic_v10")]
            if host_platform == "macos"
            else [(_MOCK_KEYCHAIN_KEY_LINUX, "basic_v10"), (_MOCK_KEYCHAIN_KEY_MAC, "mock_keychain_v10")]
        )
        for key, kind in keys:
            plain = _decrypt_v10_with_key(blob, key)
            if plain is not None:
                return (plain, kind)
        return (None, "keychain_v10" if host_platform == "macos" else "unknown_v10")
    return (None, "unrecognized_format")


def _iter_profile_login_rows(udd_root: Path, prof_sub: Path) -> list[tuple[str, str, bytes]]:
    """Read (site_url, username, raw_password_bytes) from Login Data SQLite via WAL-safe temp copies."""
    candidates = [prof_sub / "Login Data", prof_sub / "Login Data For Account"]
    existing = [p for p in candidates if _sqlite_bundle_size(p, udd_root) > 0]
    if not existing:
        return []
    out: list[tuple[str, str, bytes]] = []
    with tempfile.TemporaryDirectory(prefix="ddshift-login-read-") as td:
        for idx, src in enumerate(existing):
            sub = Path(td) / str(idx)
            sub.mkdir()
            staged = _stage_sqlite_readonly(src, udd_root, sub)
            if staged is None:
                continue
            try:
                with closing(sqlite3.connect(str(staged))) as conn:
                    cols = {r[1].lower() for r in conn.execute("PRAGMA table_info(logins)").fetchall()}
                    if not cols:
                        continue
                    bl_filter = "WHERE COALESCE(blacklisted_by_user, 0) = 0" if "blacklisted_by_user" in cols else ""
                    rows = conn.execute(
                        f"SELECT origin_url, action_url, signon_realm, username_value, password_value FROM logins {bl_filter}"
                    ).fetchall()
                    for origin_url, action_url, realm, uname, pw in rows:
                        site = str(origin_url or action_url or realm or "").strip()
                        user = str(uname or "").strip()
                        if isinstance(pw, memoryview):
                            pw_bytes = pw.tobytes()
                        elif isinstance(pw, (bytes, bytearray)):
                            pw_bytes = bytes(pw)
                        elif isinstance(pw, str):
                            pw_bytes = pw.encode("utf-8")
                        else:
                            pw_bytes = b""
                        if not user and not pw_bytes:
                            continue
                        out.append((site, user, pw_bytes))
            except sqlite3.DatabaseError:
                continue
    return out


def scan_local_login_data_batch(
    items: list[dict[str, Any]],
    *,
    host_platform: str | None = None,
    max_inventory_rows: int = 20000,
) -> dict[str, Any]:
    """Read-only scan of Login Data across matched profiles. Never returns plaintext passwords."""
    plat = host_platform or (
        "macos" if sys.platform == "darwin" else ("windows" if os.name == "nt" else "linux")
    )
    inventory: list[dict[str, Any]] = []
    per_profile: list[dict[str, Any]] = []
    kind_counts: dict[str, int] = {}
    total_entries = 0
    decryptable_entries = 0
    undecryptable_entries = 0
    profiles_with_passwords = 0
    local_state_sample: dict[str, Any] | None = None
    truncated = False

    for entry in items:
        pid = str(entry.get("profile_id") or "").strip()
        pname = str(entry.get("profile_name") or pid).strip()
        src_raw = str(entry.get("source_dir") or "").strip()
        if not src_raw:
            continue
        try:
            udd_root, prof_sub = resolve_chromium_profile_dir(src_raw)
        except ValueError:
            continue
        ls_meta = _inspect_local_state_os_crypt(udd_root)
        if local_state_sample is None and ls_meta["present"]:
            local_state_sample = ls_meta
        rows = _iter_profile_login_rows(udd_root, prof_sub)
        if not rows:
            continue
        profiles_with_passwords += 1
        p_dec = 0
        p_undec = 0
        p_kinds: dict[str, int] = {}
        for site, user, pw_bytes in rows:
            plain, kind = _try_offline_decrypt_password(
                pw_bytes, host_platform=plat, encrypted_key_prefix=ls_meta["encrypted_key_prefix"]
            )
            is_dec = plain is not None and bool(pw_bytes)
            if not pw_bytes:
                kind = "empty_password"
                is_dec = False
            p_kinds[kind] = p_kinds.get(kind, 0) + 1
            kind_counts[kind] = kind_counts.get(kind, 0) + 1
            total_entries += 1
            if is_dec:
                decryptable_entries += 1
                p_dec += 1
            else:
                undecryptable_entries += 1
                p_undec += 1
            if len(inventory) < max_inventory_rows:
                domain = (urlparse(site).netloc or site)[:160]
                inventory.append({
                    "profile_id": pid,
                    "profile_name": pname,
                    "site_url": site[:400],
                    "domain": domain,
                    "username": user[:200],
                    "decryptable": is_dec,
                    "encryption_kind": kind,
                })
            else:
                truncated = True
        per_profile.append({
            "profile_id": pid,
            "profile_name": pname,
            "total": len(rows),
            "decryptable": p_dec,
            "undecryptable": p_undec,
            "encryption_kinds": p_kinds,
        })

    return {
        "summary": {
            "profiles_scanned": len(items),
            "profiles_with_passwords": profiles_with_passwords,
            "total_entries": total_entries,
            "decryptable_entries": decryptable_entries,
            "undecryptable_entries": undecryptable_entries,
            "encryption_kinds": kind_counts,
            "local_state_sample": local_state_sample,
            "inventory_truncated": truncated,
        },
        "profiles": per_profile,
        "inventory": inventory,
    }


def import_local_login_data_batch_to_vault(
    items: list[dict[str, Any]],
    *,
    host_platform: str | None = None,
) -> dict[str, Any]:
    """Import offline-decryptable (verified Chromium ``peanuts`` mock keychain v10) logins into Vault."""
    from .. import vault

    plat = host_platform or (
        "macos" if sys.platform == "darwin" else ("windows" if os.name == "nt" else "linux")
    )
    created = 0
    updated = 0
    skipped = 0
    undecryptable_skipped = 0
    profiles_imported = 0
    failed: list[dict[str, str]] = []

    for entry in items:
        pid = str(entry.get("profile_id") or "").strip()
        pname = str(entry.get("profile_name") or pid).strip()
        src_raw = str(entry.get("source_dir") or "").strip()
        if not pid or not src_raw:
            continue
        try:
            udd_root, prof_sub = resolve_chromium_profile_dir(src_raw)
            ls_meta = _inspect_local_state_os_crypt(udd_root)
            rows = _iter_profile_login_rows(udd_root, prof_sub)
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["name", "url", "username", "password", "note"])
            dec_count = 0
            for site, user, pw_bytes in rows:
                plain, _kind = _try_offline_decrypt_password(
                    pw_bytes, host_platform=plat, encrypted_key_prefix=ls_meta["encrypted_key_prefix"]
                )
                if plain is None or not pw_bytes:
                    undecryptable_skipped += 1
                    continue
                domain = (urlparse(site).netloc or site or user or "导入凭证")[:80]
                writer.writerow([domain, site, user, plain, "从本地浏览器目录离线导入"])
                dec_count += 1
            if dec_count == 0:
                continue
            res = vault.import_password_csv(buf.getvalue(), profile_id=pid)
            created += int(res.get("created", 0))
            updated += int(res.get("updated", 0))
            skipped += int(res.get("skipped", 0))
            profiles_imported += 1
        except Exception as exc:  # noqa: BLE001
            failed.append({"profile_id": pid, "profile_name": pname, "reason": str(exc) or "导入失败"})

    return {
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "undecryptable_skipped": undecryptable_skipped,
        "profiles_imported": profiles_imported,
        "failed": failed,
    }


def _read_extension_manifest_name(ver_dir: Path, fallback_id: str) -> tuple[str, str]:
    mf = ver_dir / "manifest.json"
    if mf.is_symlink() or not mf.is_file():
        return (fallback_id, ver_dir.name)
    try:
        if mf.stat().st_size > 512 * 1024:
            return (fallback_id, ver_dir.name)
        data = json.loads(mf.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return (fallback_id, ver_dir.name)
    if not isinstance(data, dict):
        return (fallback_id, ver_dir.name)
    version = str(data.get("version") or ver_dir.name).strip()
    name = str(data.get("name") or "").strip()
    if name.startswith("__MSG_") and name.endswith("__"):
        msg_key = name[6:-2]
        locales = [str(data.get("default_locale") or "").strip(), "en", "en_US", "zh_CN"]
        for loc in locales:
            if not loc:
                continue
            loc_file = ver_dir / "_locales" / loc / "messages.json"
            if loc_file.is_symlink() or not loc_file.is_file():
                continue
            try:
                if loc_file.stat().st_size > 512 * 1024:
                    continue
                msgs = json.loads(loc_file.read_text(encoding="utf-8", errors="replace"))
                if isinstance(msgs, dict):
                    hit = msgs.get(msg_key) or next((v for k, v in msgs.items() if k.lower() == msg_key.lower()), None)
                    if isinstance(hit, dict) and hit.get("message"):
                        name = str(hit["message"]).strip()
                        break
            except (OSError, ValueError):
                continue
    if not name or name.startswith("__MSG_"):
        name = fallback_id
    return (name[:120], version[:40])


def scan_local_extensions_batch(
    items: list[dict[str, Any]],
    *,
    installed_chrome_ids: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Extract deduplicated 32-char Chrome extension IDs across matched profile folders (read-only)."""
    installed = installed_chrome_ids or {}
    agg: dict[str, dict[str, Any]] = {}

    for entry in items:
        pid = str(entry.get("profile_id") or "").strip()
        pname = str(entry.get("profile_name") or pid).strip()
        src_raw = str(entry.get("source_dir") or "").strip()
        if not pid or not src_raw:
            continue
        try:
            udd_root, prof_sub = resolve_chromium_profile_dir(src_raw)
        except ValueError:
            continue
        skip_ids: set[str] = set(_INTERNAL_CHROME_COMPONENT_IDS)
        found_here: dict[str, tuple[str, str]] = {}

        # 1) Read Preferences & Secure Preferences extensions.settings for component exclusion and store names
        #    (modern Chromium 158+/159 stores extension metadata & location=5 component entries in Secure Preferences)
        for pref_name in ("Preferences", "Secure Preferences"):
            pref_path = prof_sub / pref_name
            if pref_path.is_symlink() or not pref_path.is_file() or not _is_safe_child(pref_path, udd_root):
                continue
            try:
                if pref_path.stat().st_size > 8 * 1024 * 1024:
                    continue
                pref = json.loads(pref_path.read_text(encoding="utf-8", errors="replace"))
                settings = (pref.get("extensions") or {}).get("settings") if isinstance(pref, dict) else None
                if not isinstance(settings, dict):
                    continue
                for eid, meta in settings.items():
                    cid = str(eid or "").strip().lower()
                    if not _CHROME_EXT_ID_RE.match(cid) or not isinstance(meta, dict):
                        continue
                    loc = meta.get("location")
                    if loc in (5, 10) or meta.get("was_installed_by_default") is True:
                        skip_ids.add(cid)
                        found_here.pop(cid, None)
                        continue
                    if cid in skip_ids:
                        continue
                    mf = meta.get("manifest") if isinstance(meta.get("manifest"), dict) else {}
                    nm = str(mf.get("name") or "").strip()
                    if nm.startswith("__MSG_"):
                        nm = ""
                    ver = str(mf.get("version") or "").strip()
                    prev_nm, prev_ver = found_here.get(cid, (cid, ""))
                    found_here[cid] = (nm if nm else prev_nm, ver or prev_ver)
            except (OSError, ValueError):
                continue

        # 2) Read Extensions/<32-char-id>/<version>/manifest.json
        ext_root = prof_sub / "Extensions"
        if not ext_root.is_symlink() and ext_root.is_dir() and _is_safe_child(ext_root, udd_root):
            try:
                for child in ext_root.iterdir():
                    cid = child.name.strip().lower()
                    if child.is_symlink() or not child.is_dir() or not _CHROME_EXT_ID_RE.match(cid) or cid in skip_ids:
                        continue
                    vers = sorted(
                        (v for v in child.iterdir() if not v.is_symlink() and v.is_dir() and not v.name.startswith(".")),
                        key=lambda p: p.name,
                        reverse=True,
                    )
                    if not vers:
                        found_here.setdefault(cid, (cid, ""))
                        continue
                    nm, ver = _read_extension_manifest_name(vers[0], cid)
                    prev_nm, prev_ver = found_here.get(cid, (cid, ""))
                    found_here[cid] = (nm if nm != cid else prev_nm, ver or prev_ver)
            except OSError:
                pass

        for cid, (nm, ver) in found_here.items():
            rec = agg.get(cid)
            if rec is None:
                inst = installed.get(cid)
                rec = {
                    "chrome_id": cid,
                    "name": nm,
                    "version": ver,
                    "profile_ids": [],
                    "profile_names": [],
                    "already_installed": inst is not None,
                    "installed_ext_id": inst["id"] if inst else None,
                    "installed_name": inst["name"] if inst else None,
                }
                agg[cid] = rec
            else:
                if rec["name"] == cid and nm != cid:
                    rec["name"] = nm
                if not rec["version"] and ver:
                    rec["version"] = ver
            if pid not in rec["profile_ids"]:
                rec["profile_ids"].append(pid)
                rec["profile_names"].append(pname)

    ext_list = []
    for rec in agg.values():
        rec["profile_count"] = len(rec["profile_ids"])
        rec["display_name"] = rec["installed_name"] or rec["name"]
        ext_list.append(rec)
    ext_list.sort(key=lambda r: (r["already_installed"], -r["profile_count"], r["display_name"].lower()))
    installed_cnt = sum(1 for r in ext_list if r["already_installed"])
    return {
        "extensions": ext_list,
        "summary": {
            "profiles_scanned": len(items),
            "unique_extensions": len(ext_list),
            "already_installed_count": installed_cnt,
            "to_install_count": len(ext_list) - installed_cnt,
        },
    }
