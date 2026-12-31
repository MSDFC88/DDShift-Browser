"""Shared exception types for the DDShift Python SDK."""

from __future__ import annotations


class DDShiftError(RuntimeError):
    """An error returned by the DDShift API."""

    def __init__(self, code: str, message: str, status: int = 0):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.status = status
