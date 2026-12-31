"""Backward-compatible re-export; the AI Web router now mounts via ``ddshift.plugins.ai_web``."""

from ddshift.plugins.ai_web.router import router

__all__ = ["router"]
