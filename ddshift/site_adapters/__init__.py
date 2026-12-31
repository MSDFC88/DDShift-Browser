"""Pluggable Site Adapter registry, support tiers, and hot-loadable user adapters.

Separates DDShift's Core (patched Chromium kernels + isolated control plane + MCP)
from optional vertical Site CLI adapters, allowing users and community contributors
to hot-patch a broken platform or add new sites in ``~/.ddshift/adapters/*.py``
without waiting for a desktop app release.
"""

from .registry import (
    DEFAULT_ADAPTERS_DIR,
    PLATFORM_SUPPORT_TIERS,
    CustomSiteAdapter,
    clear_custom_adapters,
    get_custom_adapter,
    get_platform_support_meta,
    list_custom_adapters,
    load_custom_adapters,
    register_custom_adapter,
)

__all__ = [
    "DEFAULT_ADAPTERS_DIR",
    "PLATFORM_SUPPORT_TIERS",
    "CustomSiteAdapter",
    "clear_custom_adapters",
    "get_custom_adapter",
    "get_platform_support_meta",
    "list_custom_adapters",
    "load_custom_adapters",
    "register_custom_adapter",
]
