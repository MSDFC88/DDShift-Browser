"""AI Anti-Ban Stable Window Generator & Pre-Launch Guard — modular package facade.

Re-exports all public and internal symbols previously defined in the monolithic
``ai_web_ops.py`` so callers and test monkeypatches remain 100% compatible.
"""

from __future__ import annotations

from .. import chromium_presets, config, db, proxy_checker, secret_store, social_accounts, vault as secret_vault
from .catalog import (
    AI_WEB_CATALOG,
    AI_WEB_GROUP_ID,
    AI_WEB_GROUP_NAME,
    AI_WEB_KEYS,
    _OVERSEAS_AI_BLOCKED_REGIONS,
    _build_hardened_bundle,
    _ensure_ai_table,
    _primary_ai_platform,
    _short_hw_label,
)
from .guards import (
    check_ai_window,
    check_all_ai_windows,
    check_pre_launch_ai_guard,
    create_stable_window,
    harden_window,
    remove_from_ai_guard,
    update_guard_settings,
)
from .portability import (
    _exportable_profile_cookies,
    _infer_ai_platform_from_any,
    export_ai_environments,
    import_ai_environments,
)
from .scoring import (
    _audit_row,
    _compute_fp_score,
    _compute_ip_score,
    _score_tier_meta,
    list_dashboard,
)

__all__ = [
    "AI_WEB_CATALOG",
    "AI_WEB_GROUP_ID",
    "AI_WEB_GROUP_NAME",
    "AI_WEB_KEYS",
    "_OVERSEAS_AI_BLOCKED_REGIONS",
    "_audit_row",
    "_build_hardened_bundle",
    "_compute_fp_score",
    "_compute_ip_score",
    "_ensure_ai_table",
    "_exportable_profile_cookies",
    "_infer_ai_platform_from_any",
    "_primary_ai_platform",
    "_score_tier_meta",
    "_short_hw_label",
    "check_ai_window",
    "check_all_ai_windows",
    "check_pre_launch_ai_guard",
    "chromium_presets",
    "config",
    "create_stable_window",
    "db",
    "export_ai_environments",
    "harden_window",
    "import_ai_environments",
    "list_dashboard",
    "proxy_checker",
    "remove_from_ai_guard",
    "secret_store",
    "secret_vault",
    "social_accounts",
    "update_guard_settings",
]
