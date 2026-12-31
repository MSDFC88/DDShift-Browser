"""Compatibility shim forwarding to ``ddshift._chromium.native``."""

import sys as _sys
from ddshift._chromium import native as _impl

_sys.modules[__name__] = _impl
