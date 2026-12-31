"""Internal modular implementation of ``ddshift.browser_cli``."""

from __future__ import annotations

import sys
from typing import Any


def _facade_attr(name: str, fallback: Any) -> Any:
    """Resolve an attribute via ``ddshift.browser_cli`` when loaded so test monkeypatches work seamlessly."""
    mod = sys.modules.get("ddshift.browser_cli")
    return getattr(mod, name, fallback) if mod is not None else fallback
