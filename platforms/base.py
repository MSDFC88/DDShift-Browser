"""Compatibility shim forwarding to ``ddshift._platforms.base``."""

import sys as _sys
from ddshift._platforms import base as _impl

_sys.modules[__name__] = _impl
