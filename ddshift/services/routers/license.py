"""DD Shift 软件授权路由（独立于 DD Studio 的另一套激活码）。"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..core import licensing

router = APIRouter(tags=["license"])


class LicenseActivateRequest(BaseModel):
    code: str = Field(default="", max_length=4096)


@router.get("/api/v1/license")
def get_license():
    return {"data": licensing.current()}


@router.post("/api/v1/license/activate")
def activate_license(payload: LicenseActivateRequest):
    return {"data": licensing.activate(payload.code)}
