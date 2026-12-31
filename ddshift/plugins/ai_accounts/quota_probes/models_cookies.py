"""Data models, timestamp formatting, cookie filtering, and host-scoped Cookie headers."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import math
import sys
import time
from typing import Any

from ddshift.services.core import cdp, config, cookies as cookie_store

from ..providers import ProviderSpec

_DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
)

_TRACKING_COOKIE_PREFIXES = ("_ga", "_gid", "_fbp", "_fbc", "_gcl", "ajs_", "amp_", "intercom", "__cf_bm")


class ProbeProxyError(RuntimeError):
    """Raised when a profile's bound proxy cannot be resolved (fail-closed)."""


@dataclass
class QuotaDetail:
    plan_label: str = ""
    plan_value: str = ""
    plan_subtext: str | None = None
    plan_used_percent: int | None = None
    extra_label: str | None = None
    extra_value: str | None = None
    extra_subtext: str | None = None
    extra_used_percent: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProbeResult:
    auth_state: str = "unknown"  # authenticated | logged_out | unknown | error
    email: str = ""
    display_name: str = ""
    avatar_url: str = ""
    quota_text: str = ""
    quota_used_percent: int | None = None
    quota_remaining_percent: int | None = None
    quota_detail: QuotaDetail | None = None
    reset_text: str = ""
    cookie_expires_at: float | None = None
    cookie_session_only: bool = False
    cookie_count: int = 0
    probe_source: str = "cookies"  # protocol | cdp | cookies
    error: str = ""


def _facade(name: str, default: Any) -> Any:
    """Resolve a symbol through the ``quota_probes`` package facade for monkeypatch support."""
    mod = sys.modules.get("ddshift.plugins.ai_accounts.quota_probes")
    if mod is not None and hasattr(mod, name):
        return getattr(mod, name)
    return default


def _clamp_pct(val: float) -> int:
    if not math.isfinite(val):
        return 0
    return max(0, min(100, int(round(val))))


def _num(node: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for k in keys:
        v = node.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
            return float(v)
        if isinstance(v, str) and v.strip():
            try:
                parsed = float(v.strip())
                if math.isfinite(parsed):
                    return parsed
            except ValueError:
                continue
    return None


def _str(node: dict[str, Any], keys: tuple[str, ...]) -> str:
    for k in keys:
        v = node.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def format_reset_epoch(raw_ts: float | int | None, *, now_ts: float | None = None) -> str | None:
    if raw_ts is None:
        return None
    ts = float(raw_ts)
    if not math.isfinite(ts) or ts <= 0:
        return None
    if ts > 1e11:  # milliseconds -> seconds
        ts /= 1000.0
    now = now_ts if now_ts is not None else time.time()
    diff = ts - now
    if diff <= 60:
        return "即将重置"
    mins = int(math.ceil(diff / 60.0))
    if mins < 60:
        return f"约 {mins} 分钟后重置"
    hours = mins // 60
    if hours < 24:
        return f"约 {hours} 小时后重置"
    dt = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone()
    return f"{dt.month}月{dt.day}日重置"


def format_reset_iso(raw_iso: str | None, *, now_ts: float | None = None) -> str | None:
    if not raw_iso or not isinstance(raw_iso, str):
        return None
    s = raw_iso.strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return format_reset_epoch(dt.timestamp(), now_ts=now_ts)


def _host_matches(cookie_domain: str, allowed_hosts: tuple[str, ...]) -> bool:
    cd = (cookie_domain or "").strip().lower().lstrip(".")
    if not cd:
        return False
    for raw_host in allowed_hosts:
        h = (raw_host or "").strip().lower().lstrip(".")
        if not h:
            continue
        if h == "*":
            return True
        if cd == h or cd.endswith("." + h) or h.endswith("." + cd):
            return True
    return False


def analyze_provider_cookies(
    all_cookies: list[dict[str, Any]],
    provider: ProviderSpec,
    *,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """Filter cookies for ``provider`` and compute Cookie header + representative expiry."""
    now = now_ts if now_ts is not None else time.time()
    hosts = provider.cookie_hosts or provider.allowed_hosts
    matched = [c for c in all_cookies if _host_matches(str(c.get("domain") or ""), hosts)]
    if not matched:
        return {
            "cookies": [],
            "count": 0,
            "header": "",
            "has_auth_hint": False,
            "cookie_expires_at": None,
            "cookie_session_only": False,
        }

    # Build deduplicated Cookie header (excluding already expired persistent cookies)
    pairs: dict[str, str] = {}
    auth_candidates: list[dict[str, Any]] = []
    non_tracking: list[dict[str, Any]] = []
    hints = tuple(h.lower() for h in provider.auth_cookie_hints)

    for c in matched:
        name = str(c.get("name") or "").strip()
        value = str(c.get("value") or "")
        if not name:
            continue
        exp = float(c.get("expires") or -1)
        is_expired = exp > 0 and exp <= now
        if not is_expired:
            pairs[name] = value

        lname = name.lower()
        if any(h in lname for h in hints):
            auth_candidates.append(c)
        if not any(lname.startswith(pfx) for pfx in _TRACKING_COOKIE_PREFIXES):
            non_tracking.append(c)

    pool = auth_candidates or non_tracking or matched
    persistent_exps = [float(c["expires"]) for c in pool if float(c.get("expires") or -1) > 0]
    future_exps = [e for e in persistent_exps if e > now]

    if future_exps:
        # Prefer earliest expiring auth cookie so expiry warnings are proactive
        cookie_expires_at: float | None = min(future_exps)
        session_only = False
    elif persistent_exps:
        cookie_expires_at = max(persistent_exps)
        session_only = False
    else:
        cookie_expires_at = None
        session_only = True

    header = "; ".join(f"{k}={v}" for k, v in pairs.items())
    return {
        "cookies": matched,
        "count": len(matched),
        "header": header,
        "has_auth_hint": bool(auth_candidates and any(str(c.get("name") or "") in pairs for c in auth_candidates)),
        "cookie_expires_at": cookie_expires_at,
        "cookie_session_only": session_only,
    }


def build_cookie_header_for_host(
    cookies: list[dict[str, Any]],
    target_host: str,
    *,
    now_ts: float | None = None,
) -> str:
    """Build a Cookie header strictly containing live cookies matching ``target_host``."""
    now = now_ts if now_ts is not None else time.time()
    clean_host = (target_host or "").strip().lower().lstrip(".")
    if not clean_host:
        return ""
    pairs: dict[str, str] = {}
    for c in cookies:
        dom = str(c.get("domain") or "").strip().lower().lstrip(".")
        if not dom:
            continue
        if clean_host != dom and not clean_host.endswith("." + dom):
            continue
        name = str(c.get("name") or "").strip()
        value = str(c.get("value") or "")
        if not name:
            continue
        exp = float(c.get("expires") or -1)
        if exp > 0 and exp <= now:
            continue
        pairs[name] = value
    return "; ".join(f"{k}={v}" for k, v in pairs.items())


def read_profile_cookies_for_provider(profile_row: dict[str, Any], provider: ProviderSpec) -> list[dict[str, Any]]:
    """Read profile cookies safely (live CDP when running, encrypted store when stopped)."""
    pid = str(profile_row["id"])
    raw_dir = str(profile_row.get("user_data_dir") or "")
    pdir = config.stored_profile_directory(pid, raw_dir) if raw_dir else (config.PROFILES_DIR / pid)

    if str(profile_row.get("status") or "") == "running":
        try:
            live = cdp.export_live_cookies(pdir)
            if live:
                return live
        except Exception:  # noqa: BLE001
            pass

    try:
        return cookie_store.read_cookies(pdir, engine="chromium")
    except Exception:  # noqa: BLE001
        return []
