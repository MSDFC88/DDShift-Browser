"""软件密码与两步验证（TOTP），规则与 DD Studio 一致：盐+scrypt 哈希存 lock.json，不存明文。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
from typing import Any

from . import config

LOCK_PATH = config.DATA_DIR / "lock.json"

_state: dict[str, Any] = {"ok": False, "fail": 0, "wait": 0.0, "tf_pending": None}


def _read() -> dict[str, Any] | None:
    try:
        data = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("hash") else None
    except Exception:  # noqa: BLE001
        return None


def _write(cfg: dict[str, Any]) -> None:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCK_PATH.write_text(json.dumps(cfg), encoding="utf-8")


def _wait_error() -> str | None:
    left = _state["wait"] - time.time()
    if left > 0:
        return f"输错次数太多，请 {int(left + 0.999)} 秒后再试"
    return None


def _fail_once() -> None:
    _state["fail"] += 1
    if _state["fail"] >= 5:
        _state["fail"] = 0
        _state["wait"] = time.time() + 60


def check_pw(pw: str) -> tuple[bool, str]:
    cfg = _read()
    if not cfg:
        return True, ""
    err = _wait_error()
    if err:
        return False, err
    try:
        salt = base64.b64decode(cfg["salt"])
        expect = base64.b64decode(cfg["hash"])
    except Exception:  # noqa: BLE001
        return False, "密码配置损坏"
    got = hashlib.scrypt(str(pw or "").encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    if hmac.compare_digest(got, expect):
        _state["fail"] = 0
        return True, ""
    _fail_once()
    return False, "密码不对"


def _b32_secret(secret: str) -> bytes:
    text = "".join(ch for ch in str(secret).upper() if ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567")
    return base64.b32decode(text + "=" * (-len(text) % 8))


def totp_code(secret: str, counter: int) -> str:
    key = _b32_secret(secret)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = digest[-1] & 15
    value = (struct.unpack(">I", digest[off : off + 4])[0] & 0x7FFFFFFF) % 1000000
    return f"{value:06d}"


def tf_ok(secret: str, code: str) -> bool:
    code = "".join(str(code or "").split())
    if len(code) != 6 or not code.isdigit():
        return False
    ctr = int(time.time() // 30)
    return any(totp_code(secret, ctr + d) == code for d in (-1, 0, 1))


def _rec_hash(r: str) -> str:
    norm = "".join(ch for ch in str(r).upper() if ch.isalnum())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def check_tf(code: str) -> tuple[bool, str]:
    cfg = _read()
    if not cfg or not cfg.get("tf"):
        return True, ""
    err = _wait_error()
    if err:
        return False, err
    secret = ""
    try:
        enc = str(cfg["tf"])
        secret = base64.b64decode(enc[4:] if enc.startswith("b64:") else enc).decode("utf-8")
    except Exception:  # noqa: BLE001
        secret = ""
    if secret and tf_ok(secret, code):
        _state["fail"] = 0
        return True, ""
    rh = _rec_hash(code)
    rec = cfg.get("rec") if isinstance(cfg.get("rec"), list) else []
    if rh in rec:
        rec.remove(rh)
        cfg["rec"] = rec
        _write(cfg)
        _state["fail"] = 0
        return True, ""
    _fail_once()
    return False, "手机口令不对（也可以输恢复码）"


def init_on_start() -> None:
    """守护进程启动时：若关闭了「启动软件时要输密码」则直接放行。"""
    _state["ok"] = False
    _state["fail"] = 0
    _state["wait"] = 0.0
    cfg = _read()
    if cfg and cfg.get("onStart") is False:
        _state["ok"] = True


def is_locked() -> bool:
    return _read() is not None and not _state["ok"]


def relock() -> bool:
    cfg = _read()
    if not cfg:
        return False
    if cfg.get("onRelock") is False:
        return False
    _state["ok"] = False
    return True


def unlock(pw: str) -> tuple[bool, str]:
    ok, err = check_pw(pw)
    if ok:
        _state["ok"] = True
    return ok, err


def status() -> dict[str, Any]:
    cfg = _read()
    return {
        "enabled": cfg is not None,
        "tf": bool(cfg and cfg.get("tf")),
        "unlocked": cfg is None or bool(_state["ok"]),
        "onStart": cfg is None or cfg.get("onStart") is not False,
        "onRelock": cfg is None or cfg.get("onRelock") is not False,
    }


def set_pw(pw: str) -> tuple[bool, str]:
    if len(str(pw or "")) < 4:
        return False, "密码至少 4 位"
    cfg = _read() or {}
    salt = os.urandom(16)
    cfg.update(
        {
            "salt": base64.b64encode(salt).decode("ascii"),
            "hash": base64.b64encode(hashlib.scrypt(str(pw).encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)).decode("ascii"),
            "onStart": cfg.get("onStart") is not False,
            "onRelock": cfg.get("onRelock") is not False,
        }
    )
    _write(cfg)
    _state["ok"] = True
    return True, ""


def set_opts(on_start: bool, on_relock: bool) -> None:
    cfg = _read()
    if not cfg:
        return
    cfg["onStart"] = bool(on_start)
    cfg["onRelock"] = bool(on_relock)
    _write(cfg)


def turn_off() -> None:
    try:
        LOCK_PATH.unlink()
    except FileNotFoundError:
        pass
    _state["ok"] = False


def tf_start(name: str) -> tuple[bool, dict[str, Any] | str]:
    cfg = _read()
    if not cfg:
        return False, "请先设置软件密码，再开启两步验证"
    if cfg.get("tf"):
        return False, "两步验证已经开启了"
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    sec = "".join(alphabet[b % 32] for b in os.urandom(32))
    _state["tf_pending"] = {"sec": sec, "ts": time.time()}
    label = "".join(str(name or "用户")[:20].split()) or "用户"
    uri = (
        "otpauth://totp/DD%20Shift:" + _quote(label)
        + "?secret=" + sec + "&issuer=DD%20Shift&algorithm=SHA1&digits=6&period=30"
    )
    return True, {"secret": sec, "uri": uri}


def _quote(text: str) -> str:
    from urllib.parse import quote

    return quote(text, safe="")


def tf_on(code: str) -> tuple[bool, Any]:
    cfg = _read()
    pd = _state.get("tf_pending")
    if not cfg or not pd or time.time() - pd["ts"] > 15 * 60:
        return False, "请先点「开启两步验证」生成二维码"
    if not tf_ok(pd["sec"], code):
        return False, "口令不对，请看手机验证器里现在显示的 6 位数字"
    codes = [f"{secrets.token_hex(4).upper()[:4]}-{secrets.token_hex(4).upper()[:4]}" for _ in range(8)]
    cfg["tf"] = "b64:" + base64.b64encode(pd["sec"].encode("utf-8")).decode("ascii")
    cfg["rec"] = [_rec_hash(c) for c in codes]
    _write(cfg)
    _state["tf_pending"] = None
    return True, {"codes": codes}


def tf_off() -> None:
    cfg = _read()
    if not cfg:
        return
    cfg.pop("tf", None)
    cfg.pop("rec", None)
    _write(cfg)
