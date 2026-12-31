"""Internal mixin subpackage backing :mod:`ddshift.client`."""

from __future__ import annotations

from .automation import _AutomationMixin
from .errors import DDShiftError
from .infra import _InfraMixin
from .pages import _PagesMixin
from .profiles import _ProfilesMixin
from .social_ai import _SocialAIMixin

__all__ = [
    "DDShiftError",
    "_AutomationMixin",
    "_InfraMixin",
    "_PagesMixin",
    "_ProfilesMixin",
    "_SocialAIMixin",
]
