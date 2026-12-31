"""用户设置：用户名、软件密码（scrypt）与两步验证（TOTP），以及 423 锁定拦截。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ddshift.services.core import app_lock, main
from ddshift.services.core.security import get_token


@pytest.fixture
def lock_env(data_dir, monkeypatch):
    monkeypatch.setattr(app_lock, "LOCK_PATH", data_dir / "lock.json")
    app_lock._state.update({"ok": False, "fail": 0, "wait": 0.0, "tf_pending": None})
    with TestClient(main.app) as api:
        api.headers["Authorization"] = f"Bearer {get_token()}"
        yield api
    app_lock._state.update({"ok": False, "fail": 0, "wait": 0.0, "tf_pending": None})


def test_username_roundtrip(lock_env):
    api = lock_env
    assert api.get("/api/v1/user-account").json()["data"]["username"] == ""
    r = api.post("/api/v1/user-account/username", json={"username": "  小明  "})
    assert r.status_code == 200 and r.json()["data"]["username"] == "小明"
    assert api.get("/api/v1/user-account").json()["data"]["username"] == "小明"
    assert api.post("/api/v1/user-account/username", json={"username": "   "}).status_code == 400


def test_password_lock_and_unlock(lock_env):
    api = lock_env
    r = api.post("/api/v1/user-account/pw/set", json={"pw": "123"})
    assert r.status_code == 400 and "至少 4 位" in r.json()["error"]["message"]

    r = api.post("/api/v1/user-account/pw/set", json={"pw": "abcd"})
    assert r.status_code == 200
    pw = api.get("/api/v1/user-account").json()["data"]["pw"]
    assert pw["enabled"] is True and pw["unlocked"] is True and pw["tf"] is False

    # 锁定后普通接口返回 423，解锁接口放行
    app_lock.relock()
    assert api.get("/api/v1/user-account").status_code == 423
    assert api.get("/api/v1/settings").status_code == 423
    assert api.get("/api/v1/health").status_code != 423

    bad = api.post("/api/v1/user-account/pw/unlock", json={"pw": "wrong"})
    assert bad.status_code == 400 and bad.json()["error"]["message"] == "密码不对"
    assert api.post("/api/v1/user-account/pw/unlock", json={"pw": "abcd"}).status_code == 200
    assert api.get("/api/v1/user-account").status_code == 200


def test_password_change_requires_current_and_options(lock_env):
    api = lock_env
    api.post("/api/v1/user-account/pw/set", json={"pw": "abcd"})
    # 改密码要先输对当前密码
    assert api.post("/api/v1/user-account/pw/set", json={"pw": "efgh", "cur": "nope"}).status_code == 400
    assert api.post("/api/v1/user-account/pw/set", json={"pw": "efgh", "cur": "abcd"}).status_code == 200
    assert api.post("/api/v1/user-account/pw/unlock", json={"pw": "efgh"}).status_code == 200

    # 选项开关
    r = api.post("/api/v1/user-account/pw/opts", json={"cur": "efgh", "onStart": False, "onRelock": False})
    assert r.status_code == 200
    pw = r.json()["data"]
    assert pw["onStart"] is False and pw["onRelock"] is False
    # 关闭 onRelock 后 relock 不再上锁
    assert api.post("/api/v1/user-account/pw/relock").json()["data"]["locked"] is False
    assert api.get("/api/v1/user-account").status_code == 200
    # 关闭 onStart 后重启守护进程直接放行
    app_lock.init_on_start()
    assert api.get("/api/v1/user-account").status_code == 200


def test_on_start_defaults_to_locked(lock_env):
    api = lock_env
    api.post("/api/v1/user-account/pw/set", json={"pw": "abcd"})
    app_lock.init_on_start()
    assert api.get("/api/v1/user-account").status_code == 423
    api.post("/api/v1/user-account/pw/unlock", json={"pw": "abcd"})


def test_two_factor_flow_and_recovery_codes(lock_env, monkeypatch):
    api = lock_env
    # 没设密码不能开两步验证
    assert api.post("/api/v1/user-account/tf/start", json={"cur": "abcd"}).status_code == 400
    api.post("/api/v1/user-account/pw/set", json={"pw": "abcd"})

    assert api.post("/api/v1/user-account/tf/start", json={"cur": "bad"}).status_code == 400
    started = api.post("/api/v1/user-account/tf/start", json={"cur": "abcd", "name": "小明"})
    assert started.status_code == 200
    data = started.json()["data"]
    assert data["secret"] and data["uri"].startswith("otpauth://totp/DD%20Shift:")
    secret = data["secret"]

    code = app_lock.totp_code(secret, int(app_lock.time.time() // 30))
    wrong = api.post("/api/v1/user-account/tf/on", json={"code": "000000"})
    assert wrong.status_code == 400
    on = api.post("/api/v1/user-account/tf/on", json={"code": code})
    assert on.status_code == 200
    codes = on.json()["data"]["codes"]
    assert len(codes) == 8 and all(len(c) == 9 and c[4] == "-" for c in codes)
    assert api.get("/api/v1/user-account").json()["data"]["pw"]["tf"] is True

    # 改密码必须带手机口令
    assert api.post("/api/v1/user-account/pw/set", json={"pw": "newp", "cur": "abcd"}).status_code == 400
    assert api.post("/api/v1/user-account/pw/set", json={"pw": "newp", "cur": "abcd", "tf": "000000"}).status_code == 400
    fresh = app_lock.totp_code(secret, int(app_lock.time.time() // 30))
    assert api.post("/api/v1/user-account/pw/set", json={"pw": "newp", "cur": "abcd", "tf": fresh}).status_code == 200

    # 恢复码可用一次，用过就作废
    rec = codes[0]
    assert app_lock.check_tf(rec)[0] is True
    assert app_lock.check_tf(rec)[0] is False

    # 关闭两步验证要密码 + 口令
    fresh2 = app_lock.totp_code(secret, int(app_lock.time.time() // 30))
    off = api.post("/api/v1/user-account/tf/off", json={"cur": "newp", "tf": fresh2})
    assert off.status_code == 200 and off.json()["data"]["tf"] is False


def test_rate_limit_after_five_failures(lock_env):
    api = lock_env
    api.post("/api/v1/user-account/pw/set", json={"pw": "abcd"})
    for _ in range(5):
        assert api.post("/api/v1/user-account/pw/unlock", json={"pw": "zzzz"}).status_code == 400
    r = api.post("/api/v1/user-account/pw/unlock", json={"pw": "abcd"})
    assert r.status_code == 400 and "秒后再试" in r.json()["error"]["message"]
