"""Backward-compatible re-export; the Ecommerce router now mounts via ``ddshift.plugins.ecommerce``."""

from ddshift.plugins.ecommerce.router import router

__all__ = ["router"]
