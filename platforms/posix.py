"""Compatibility shim forwarding to ``ddshift._platforms.posix``."""

import sys as _sys
from ddshift._platforms import posix as _impl

_sys.modules[__name__] = _impl
