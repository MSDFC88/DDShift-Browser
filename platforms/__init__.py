"""Compatibility shim forwarding to ``ddshift._platforms``."""

import importlib as _importlib
import sys as _sys

import ddshift._platforms as _impl

for _sub in ("base", "linux", "locks", "macos", "windows"):
    _sys.modules[f"{__name__}.{_sub}"] = _importlib.import_module(f"ddshift._platforms.{_sub}")

_sys.modules[__name__] = _impl
