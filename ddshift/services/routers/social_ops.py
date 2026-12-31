"""Backward-compatible re-export; the Social Ops router now mounts via ``ddshift.plugins.social``."""

from ddshift.plugins.social.router import router

__all__ = ["router"]
