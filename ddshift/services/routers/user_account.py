"""用户设置：用户名、软件密码、两步验证（与 DD Studio 的 用户设置 页一致）。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..core import app_lock, db

router = APIRouter(tags=["user-account"])

USERNAME_KEY = "user_name"


def _bad(message: str, status: int = 400) -> HTTPException:
    return HTTPException(status, detail={"code": "USER_ACCOUNT_ERROR", "message": message})


class UsernamePayload(BaseModel):
    username: str = Field(default="", max_length=40)


class PwPayload(BaseModel):
    pw: str = Field(default="", max_length=200)
    cur: str = Field(default="", max_length=200)
    tf: str = Field(default="", max_length=40)
    onStart: bool = True
    onRelock: bool = True
    name: str = Field(default="", max_length=40)


class CodePayload(BaseModel):
    code: str = Field(default="", max_length=40)


@router.get("/api/v1/user-account")
def get_user_account():
    name = str(db.get_setting(USERNAME_KEY, "") or "")
    return {"data": {"username": name, "pw": app_lock.status()}}


@router.post("/api/v1/user-account/username")
def set_username(payload: UsernamePayload):
    name = payload.username.strip()[:20]
    if not name:
        raise _bad("名字不能为空")
    db.set_setting(USERNAME_KEY, name)
    return {"data": {"username": name}}


@router.post("/api/v1/user-account/pw/unlock")
def unlock(payload: PwPayload):
    ok, err = app_lock.unlock(payload.pw)
    if not ok:
        raise _bad(err)
    return {"data": {"ok": True}}


@router.post("/api/v1/user-account/pw/relock")
def relock():
    return {"data": {"locked": app_lock.relock()}}


@router.post("/api/v1/user-account/pw/set")
def set_password(payload: PwPayload):
    if app_lock.status()["enabled"]:
        ok, err = app_lock.check_pw(payload.cur)
        if not ok:
            raise _bad(err)
        ok, err = app_lock.check_tf(payload.tf)
        if not ok:
            raise _bad(err)
    ok, err = app_lock.set_pw(payload.pw)
    if not ok:
        raise _bad(err)
    return {"data": app_lock.status()}


@router.post("/api/v1/user-account/pw/opts")
def set_pw_options(payload: PwPayload):
    if not app_lock.status()["enabled"]:
        raise _bad("还没设置软件密码")
    ok, err = app_lock.check_pw(payload.cur)
    if not ok:
        raise _bad(err)
    app_lock.set_opts(payload.onStart, payload.onRelock)
    return {"data": app_lock.status()}


@router.post("/api/v1/user-account/pw/off")
def turn_off_password(payload: PwPayload):
    ok, err = app_lock.check_pw(payload.cur)
    if not ok:
        raise _bad(err)
    ok, err = app_lock.check_tf(payload.tf)
    if not ok:
        raise _bad(err)
    app_lock.turn_off()
    return {"data": app_lock.status()}


@router.post("/api/v1/user-account/tf/start")
def tf_start(payload: PwPayload):
    if not app_lock.status()["enabled"]:
        raise _bad("请先设置软件密码，再开启两步验证")
    ok, err = app_lock.check_pw(payload.cur)
    if not ok:
        raise _bad(err)
    ok, result = app_lock.tf_start(payload.name or str(db.get_setting(USERNAME_KEY, "") or ""))
    if not ok:
        raise _bad(str(result))
    return {"data": result}


@router.post("/api/v1/user-account/tf/on")
def tf_on(payload: CodePayload):
    ok, result = app_lock.tf_on(payload.code)
    if not ok:
        raise _bad(str(result))
    return {"data": result}


@router.post("/api/v1/user-account/tf/off")
def tf_off(payload: PwPayload):
    if not app_lock.status()["tf"]:
        raise _bad("两步验证还没开启")
    ok, err = app_lock.check_pw(payload.cur)
    if not ok:
        raise _bad(err)
    ok, err = app_lock.check_tf(payload.tf)
    if not ok:
        raise _bad(err)
    app_lock.tf_off()
    return {"data": app_lock.status()}
