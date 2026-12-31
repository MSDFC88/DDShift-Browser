"""Compatibility shim forwarding to ``ddshift._platforms.linux``."""

import sys as _sys
from ddshift._platforms import linux as _impl

_sys.modules[__name__] = _impl
