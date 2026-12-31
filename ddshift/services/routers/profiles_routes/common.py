"""Shared constants and validation helpers for the profiles_routes package."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import sqlite3
from typing import Any

from fastapi import HTTPException

from ...core.profile_helpers import _check_engine_options
from ...core.schemas import ChromiumWindowSettings

MAX_PROFILE_PAGE_SIZE = 500
_RUNTIME_FIELDS = (*ChromiumWindowSettings.model_fields, "local_fonts")


def _draft_cutoff() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()


def _clean_external_id(value: str | None) -> str:
    return re.sub(r"[\r\n\t\x00]+", " ", str(value or "")).strip()[:128]


def _profile_integrity_error(exc: sqlite3.IntegrityError) -> HTTPException:
    if "external_id" in str(exc).lower():
        return HTTPException(
            409,
            detail={"code": "EXTERNAL_ID_CONFLICT", "message": "外部编号已被其他窗口占用，请换一个或先清空原窗口"},
        )
    return HTTPException(409, detail={"code": "PROFILE_NAME_EXISTS", "message": "环境名称已存在"})


def _check_merged_window(row: sqlite3.Row, changes: dict[str, Any], fingerprint: Any = None) -> None:
    # PATCH inputs have already passed Pydantic validation. SQLite stores
    # boolean fields as integers, so keep the existing values as read.
    window = ChromiumWindowSettings.model_construct(**{
        key: changes.get(key, row[key]) for key in ChromiumWindowSettings.model_fields
    })
    _check_engine_options(
        row["engine"], changes.get("local_fonts", row["local_fonts"]), fingerprint, window, previous=row,
    )
