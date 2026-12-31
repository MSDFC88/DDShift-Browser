"""DD Shift offline license (Ed25519 signed activation codes, separate from DD Studio)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from . import config

PUBLIC_KEY_PEM = """-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAq3DP0rLyzOwQwk7ggiVo9JIMdxRw13kY8XNyeULG2j0=
-----END PUBLIC KEY-----
"""

PLAN_LABELS = {"month": "月付", "year": "年付", "forever": "永久"}

_PUBLIC_KEY = load_pem_public_key(PUBLIC_KEY_PEM.encode("ascii"))
_MAX_ROLLBACK_MS = 36 * 3600 * 1000


def _b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _machine_guid() -> str:
    if sys.platform == "win32":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                value, _ = winreg.QueryValueEx(key, "MachineGuid")
                if value:
                    return str(value)
        except Exception:  # noqa: BLE001
            pass
    return os.environ.get("COMPUTERNAME", "") or os.environ.get("HOSTNAME", "") or "host"


def machine_id() -> str:
    guid = _machine_guid()
    digest = hashlib.sha256(("ddshift|" + guid).encode("utf-8")).hexdigest()[:16].upper()
    return "-".join(digest[i : i + 4] for i in range(0, 16, 4))


def verify_code(code: str) -> dict[str, Any]:
    """Return {valid, plan, plan_label, expires_at, days_left, reason}."""
    try:
        compact = "".join(str(code or "").split())
        payload_b64, sig_b64 = compact.split(".")
        payload = _b64u_decode(payload_b64)
        sig = _b64u_decode(sig_b64)
    except Exception:  # noqa: BLE001
        return {"valid": False, "reason": "激活码格式不对"}
    try:
        # 发码工具对 base64url 文本本身签名（与 DD Studio 一致），不是对解码后的 JSON 签名。
        _PUBLIC_KEY.verify(sig, payload_b64.encode("ascii"))
    except InvalidSignature:
        return {"valid": False, "reason": "激活码无效"}
    except Exception:  # noqa: BLE001
        return {"valid": False, "reason": "激活码无效"}
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {"valid": False, "reason": "激活码无效"}
    if str(data.get("m", "")).upper() != machine_id():
        return {"valid": False, "reason": "这个激活码不是给这台电脑的"}
    plan = str(data.get("p", ""))
    expires_at = str(data.get("e", ""))
    try:
        exp_ms = time.mktime(time.strptime(expires_at + " 23:59:59", "%Y-%m-%d %H:%M:%S")) * 1000
    except Exception:  # noqa: BLE001
        return {"valid": False, "reason": "激活码无效"}
    now_ms = time.time() * 1000
    if not exp_ms > now_ms:
        return {
            "valid": False,
            "reason": "激活码已过期，请续费",
            "plan": plan,
            "plan_label": PLAN_LABELS.get(plan, plan),
            "expires_at": expires_at,
        }
    return {
        "valid": True,
        "plan": plan,
        "plan_label": PLAN_LABELS.get(plan, plan),
        "expires_at": expires_at,
        "days_left": int((exp_ms - now_ms + 86_399_999) // 86_400_000),
    }


def license_file() -> Path:
    return config.DATA_DIR / "license.json"


def _read_store() -> dict[str, Any]:
    try:
        return json.loads(license_file().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _write_store(data: dict[str, Any]) -> None:
    path = license_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def current() -> dict[str, Any]:
    store = _read_store()
    code = store.get("code")
    mid = machine_id()
    if not code:
        return {"valid": False, "reason": "未授权", "machine_id": mid}
    now_ms = int(time.time() * 1000)
    seen = store.get("seen") or 0
    if seen and now_ms < seen - _MAX_ROLLBACK_MS:
        return {"valid": False, "reason": "检测到系统时间被调早，请把时间改回正确的再打开", "machine_id": mid}
    result = verify_code(code)
    if result.get("valid") and now_ms - seen > 3_600_000:
        store["seen"] = now_ms
        try:
            _write_store(store)
        except Exception:  # noqa: BLE001
            pass
    out = dict(result)
    out["machine_id"] = mid
    return out


def activate(code: str) -> dict[str, Any]:
    result = verify_code(code)
    if result.get("valid"):
        _write_store({"code": "".join(str(code).split()), "seen": int(time.time() * 1000)})
    out = dict(result)
    out["machine_id"] = machine_id()
    return out
