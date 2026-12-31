"""BitBrowser Local API compatibility layer and opt-in loopback bridge (127.0.0.1:54345).

Translates standard BitBrowser local HTTP API calls (``/browser/open``,
``/browser/close``, ``/browser/list``, ``/browser/detail``, ``/browser/update``,
``/browser/update/partial``, ``/browser/delete``, ``/browser/pids``,
``/browser/pids/alive``, ``/windowbounds``, ``/health``) onto DDShift's native
profile database, Chromium launcher, CDP endpoint reader, and window arranger.

Security invariants:
- The authenticated routes under ``/api/v1/compat/bitbrowser/*`` on the main
  daemon port are always available and governed by DDShift Bearer tokens and
  explicit RBAC scopes (``browser-control`` / ``admin``).
- The legacy unauthenticated port bridge (default ``127.0.0.1:54345``) is
  STRICTLY opt-in (default OFF), binds exclusively to ``127.0.0.1``, validates
  loopback ``Host`` headers (anti-DNS-rebinding), and blocks cross-site browser
  requests (``Origin`` / ``Sec-Fetch-Site``) so web pages cannot drive local
  profiles.
"""

from __future__ import annotations

from ddshift._chromium import native as chromium_native

from .. import (
    cdp,
    chromium_presets,
    config,
    cookies as cookie_store,
    db,
    default_browser,
    geoip,
    launcher,
    live_view,
    proxy_settings,
    recycle,
    security,
    window_manager,
)
from ..secret_store import decrypt, encrypt
from .bridge import (
    BitBrowserBridgeManager,
    _make_bridge_handler,
    _ReusableLoopbackHTTPServer,
    bridge,
    dispatch_compat_path,
    load_bridge_config,
    save_bridge_config,
)
from .crud import op_browser_update
from .operations import (
    op_browser_close,
    op_browser_delete,
    op_browser_detail,
    op_browser_list,
    op_browser_open,
    op_browser_pids,
    op_health,
    op_windowbounds,
)
from .schema import (
    BRIDGE_SETTING_KEY,
    DEFAULT_BRIDGE_PORT,
    MAX_BRIDGE_BODY_BYTES,
    ProfileACLDeniedError,
    _BROWSER_LANG_BY_LOWER,
    _DIRECT_PROXY_TYPES,
    _apply_cookies_if_present,
    _assert_profile_allowed,
    _core_major_version,
    _err,
    _extract_startup_urls,
    _ok,
    _ostype_from_platform,
    _parse_bitbrowser_fingerprint_config,
    _profile_base_query,
    _profile_seq_map,
    _resolve_or_create_group,
    _resolve_or_create_proxy,
    _resolve_profile,
    serialize_bitbrowser_profile,
)

__all__ = [
    "BRIDGE_SETTING_KEY",
    "BitBrowserBridgeManager",
    "DEFAULT_BRIDGE_PORT",
    "MAX_BRIDGE_BODY_BYTES",
    "ProfileACLDeniedError",
    "_BROWSER_LANG_BY_LOWER",
    "_DIRECT_PROXY_TYPES",
    "_ReusableLoopbackHTTPServer",
    "_apply_cookies_if_present",
    "_assert_profile_allowed",
    "_core_major_version",
    "_err",
    "_extract_startup_urls",
    "_make_bridge_handler",
    "_ok",
    "_ostype_from_platform",
    "_parse_bitbrowser_fingerprint_config",
    "_profile_base_query",
    "_profile_seq_map",
    "_resolve_or_create_group",
    "_resolve_or_create_proxy",
    "_resolve_profile",
    "bridge",
    "cdp",
    "chromium_native",
    "chromium_presets",
    "config",
    "cookie_store",
    "db",
    "decrypt",
    "default_browser",
    "dispatch_compat_path",
    "encrypt",
    "geoip",
    "launcher",
    "live_view",
    "load_bridge_config",
    "op_browser_close",
    "op_browser_delete",
    "op_browser_detail",
    "op_browser_list",
    "op_browser_open",
    "op_browser_pids",
    "op_browser_update",
    "op_health",
    "op_windowbounds",
    "proxy_settings",
    "recycle",
    "save_bridge_config",
    "security",
    "serialize_bitbrowser_profile",
    "window_manager",
]
