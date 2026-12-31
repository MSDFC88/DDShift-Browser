"""Compatibility shim forwarding to ``ddshift._platforms.windows``."""

import sys as _sys
from ddshift._platforms import windows as _impl

_sys.modules[__name__] = _impl
