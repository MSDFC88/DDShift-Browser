"""Compatibility shim forwarding to ``ddshift._platforms.macos``."""

import sys as _sys
from ddshift._platforms import macos as _impl

_sys.modules[__name__] = _impl
