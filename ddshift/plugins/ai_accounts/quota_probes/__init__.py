"""Dual-layer AI account quota, identity, and cookie-expiry probe engine.

Layer A — Proxy-routed HTTP protocol probes (``httpx``):
  Reads isolated profile cookies (live via CDP when running, or from DDShift's
  Fernet-encrypted portable cookie store when stopped) and queries official
  provider session/usage endpoints strictly through the profile's bound proxy
  (fail-closed: never silently falls back to the host IP when a proxy is bound).

Layer B — Zero-``Runtime.enable`` CDP isolated-world fallback:
  When a profile is currently running and bare HTTP is blocked by TLS/Cloudflare
  protection, probes same-origin session/quota endpoints from inside the running
  patched Chromium page via ``Page.createIsolatedWorld``.
"""

from __future__ import annotations

import httpx

from ddshift.services.core import cdp, config, cookies as cookie_store, proxy_checker

from ..providers import ProviderSpec
from .cdp_fallback import _probe_via_cdp_live_tab, probe_account
from .http_probes import (
    _MUSE_DEFAULT_SUB_ACTION_ID,
    _MUSE_DISCOVERY_LOCK,
    _MUSE_SUB_ACTION_CACHE,
    _discover_muse_sub_action_id,
    _make_client,
    _muse_base_headers,
    _post_muse_sub_action,
    _probe_chatgpt_http,
    _probe_claude_http,
    _probe_cue_http,
    _probe_hark_http,
    _probe_muse_http,
    _probe_xiaodou_http,
    _resolve_proxy_url,
    _safe_request,
)
from .models_cookies import (
    _DEFAULT_UA,
    _TRACKING_COOKIE_PREFIXES,
    ProbeProxyError,
    ProbeResult,
    QuotaDetail,
    _clamp_pct,
    _facade,
    _host_matches,
    _num,
    _str,
    analyze_provider_cookies,
    build_cookie_header_for_host,
    format_reset_epoch,
    format_reset_iso,
    read_profile_cookies_for_provider,
)
from .parsers import (
    _chatgpt_window_label,
    _find_muse_sub_recursive,
    _pretty_chatgpt_plan,
    extract_muse_sub_action_id,
    map_muse_subscription_value,
    parse_chatgpt_wham_usage,
    parse_claude_usage,
    parse_cue_quota,
    parse_hark_billing_summary,
    parse_muse_subscription_response,
    parse_xiaodou_quota,
)

__all__ = [
    "ProbeProxyError",
    "ProbeResult",
    "ProviderSpec",
    "QuotaDetail",
    "_DEFAULT_UA",
    "_MUSE_DEFAULT_SUB_ACTION_ID",
    "_MUSE_DISCOVERY_LOCK",
    "_MUSE_SUB_ACTION_CACHE",
    "_TRACKING_COOKIE_PREFIXES",
    "_chatgpt_window_label",
    "_clamp_pct",
    "_discover_muse_sub_action_id",
    "_facade",
    "_find_muse_sub_recursive",
    "_host_matches",
    "_make_client",
    "_muse_base_headers",
    "_num",
    "_post_muse_sub_action",
    "_pretty_chatgpt_plan",
    "_probe_chatgpt_http",
    "_probe_claude_http",
    "_probe_cue_http",
    "_probe_hark_http",
    "_probe_muse_http",
    "_probe_via_cdp_live_tab",
    "_probe_xiaodou_http",
    "_resolve_proxy_url",
    "_safe_request",
    "_str",
    "analyze_provider_cookies",
    "build_cookie_header_for_host",
    "cdp",
    "config",
    "cookie_store",
    "extract_muse_sub_action_id",
    "format_reset_epoch",
    "format_reset_iso",
    "httpx",
    "map_muse_subscription_value",
    "parse_chatgpt_wham_usage",
    "parse_claude_usage",
    "parse_cue_quota",
    "parse_hark_billing_summary",
    "parse_muse_subscription_response",
    "parse_xiaodou_quota",
    "probe_account",
    "proxy_checker",
    "read_profile_cookies_for_provider",
]
