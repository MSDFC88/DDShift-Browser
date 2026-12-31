"""Compatibility shim forwarding to ``ddshift._chromium.macos_bundle``."""

import sys as _sys
from ddshift._chromium import macos_bundle as _impl

_sys.modules[__name__] = _impl
