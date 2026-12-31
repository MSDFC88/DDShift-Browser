"""Browser profile CRUD, fingerprint presets, trash/recycle, reorder & batch action routes."""

from __future__ import annotations

from fastapi import APIRouter

from ...core.schemas import (
    BatchRequest,
    ChromiumPresetRequest,
    ChromiumWindowSettings,
    DuplicateProfileRequest,
    NewProfile,
    PresetPreviewRequest,
    ProfileMoveRequest,
    ProfileReorderRequest,
    ProfileUpdate,
    TrashBatchRequest,
)
from . import batch_default, crud, duplicate_order, presets, trash
from .batch_default import (
    api_get_default_browser,
    api_launch_default_browser,
    api_set_default_browser,
    batch_profiles,
)
from .common import (
    MAX_PROFILE_PAGE_SIZE,
    _RUNTIME_FIELDS,
    _check_merged_window,
    _clean_external_id,
    _draft_cutoff,
    _profile_integrity_error,
)
from .crud import (
    create_profile,
    delete_profile,
    get_profile,
    list_profiles,
    update_profile,
)
from .duplicate_order import (
    _local_day_utc_bounds,
    _parse_utc_timestamp,
    batch_profile_daily_check,
    clear_today_profile_daily_checks,
    duplicate_profile,
    move_profile_position,
    reorder_profiles,
    set_profile_daily_check,
)
from .presets import (
    create_chromium_fingerprint_preset,
    preview_profile_preset,
    randomize_chromium_profile,
    reset_fingerprint,
)
from .trash import (
    empty_trashed_profiles,
    list_profile_cleanups,
    list_trashed_profiles,
    purge_trashed_profile,
    purge_trashed_profiles_batch,
    restore_trashed_profile,
    restore_trashed_profiles_batch,
    retry_profile_cleanup,
    trash_profile,
)

router = APIRouter(tags=["profiles"])
for _sub_router in (
    crud.router,
    presets.router,
    trash.router,
    duplicate_order.router,
    batch_default.router,
):
    router.include_router(_sub_router)

__all__ = [
    "BatchRequest",
    "ChromiumPresetRequest",
    "ChromiumWindowSettings",
    "DuplicateProfileRequest",
    "MAX_PROFILE_PAGE_SIZE",
    "NewProfile",
    "PresetPreviewRequest",
    "ProfileMoveRequest",
    "ProfileReorderRequest",
    "ProfileUpdate",
    "TrashBatchRequest",
    "_RUNTIME_FIELDS",
    "_check_merged_window",
    "_clean_external_id",
    "_draft_cutoff",
    "_local_day_utc_bounds",
    "_parse_utc_timestamp",
    "_profile_integrity_error",
    "api_get_default_browser",
    "api_launch_default_browser",
    "api_set_default_browser",
    "batch_profile_daily_check",
    "batch_profiles",
    "clear_today_profile_daily_checks",
    "create_chromium_fingerprint_preset",
    "create_profile",
    "delete_profile",
    "duplicate_profile",
    "empty_trashed_profiles",
    "get_profile",
    "list_profile_cleanups",
    "list_profiles",
    "list_trashed_profiles",
    "move_profile_position",
    "preview_profile_preset",
    "purge_trashed_profile",
    "purge_trashed_profiles_batch",
    "randomize_chromium_profile",
    "reorder_profiles",
    "reset_fingerprint",
    "restore_trashed_profile",
    "restore_trashed_profiles_batch",
    "retry_profile_cleanup",
    "router",
    "set_profile_daily_check",
    "trash_profile",
    "update_profile",
]
