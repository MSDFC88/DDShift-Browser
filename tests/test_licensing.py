"""DD Shift offline license: signature, expiry, machine binding, anti-rollback and API gate."""

from __future__ import annotations

import base64
import json
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from ddshift.services.core import licensing, main
from ddshift.services.core.security import get_token

MACHINE = "1A2B-3C4D-5E6F-7A8B"


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _sign(private: Ed25519PrivateKey, payload: dict) -> str:
    p = _b64u(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    # The issue tool signs the base64url text itself, not the decoded JSON.
    return p + "." + _b64u(private.sign(p.encode("ascii")))


@pytest.fixture
def keypair(monkeypatch):
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    pem = "-----BEGIN PUBLIC KEY-----\n" + base64.b64encode(public).decode("ascii") + "\n-----END PUBLIC KEY-----\n"
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    monkeypatch.setattr(licensing, "_PUBLIC_KEY", load_pem_public_key(pem.encode("ascii")))
    monkeypatch.setattr(licensing, "machine_id", lambda: MACHINE)
    return private


def _date(days: int) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(time.time() + days * 86400))


def test_verify_code_checks_signature_machine_plan_and_expiry(keypair):
    ok = licensing.verify_code(_sign(keypair, {"m": MACHINE, "p": "month", "e": _date(30)}))
    assert ok["valid"] is True and ok["plan"] == "month" and ok["plan_label"] == "月付"
    assert 30 <= ok["days_left"] <= 32

    forever = licensing.verify_code(_sign(keypair, {"m": MACHINE, "p": "forever", "e": "2099-12-31"}))
    assert forever["valid"] is True and forever["plan_label"] == "永久"

    other = licensing.verify_code(_sign(keypair, {"m": "FFFF-FFFF-FFFF-FFFF", "p": "month", "e": _date(30)}))
    assert other["valid"] is False and other["reason"] == "这个激活码不是给这台电脑的"

    expired = licensing.verify_code(_sign(keypair, {"m": MACHINE, "p": "year", "e": _date(-1)}))
    assert expired["valid"] is False and "已过期" in expired["reason"]

    good = _sign(keypair, {"m": MACHINE, "p": "month", "e": _date(30)})
    p, s = good.split(".")
    tampered_p = _b64u(json.dumps({"m": "FFFF-FFFF-FFFF-FFFF", "p": "forever", "e": "2099-12-31"}).encode())
    assert licensing.verify_code(tampered_p + "." + s)["valid"] is False
    assert licensing.verify_code(p + "." + _b64u(b"x" * 64))["valid"] is False
    assert licensing.verify_code("not-a-code")["valid"] is False
    assert licensing.verify_code("")["valid"] is False

    # Whitespace/newlines from chat copy-paste are tolerated.
    wrapped = "  " + good[:20] + "\n" + good[20:] + "  "
    assert licensing.verify_code(wrapped)["valid"] is True


def test_activate_persists_and_detects_clock_rollback(keypair, data_dir):
    assert licensing.current()["valid"] is False
    assert licensing.current()["machine_id"] == MACHINE

    bad = licensing.activate("garbage")
    assert bad["valid"] is False and not (data_dir / "license.json").exists()

    code = _sign(keypair, {"m": MACHINE, "p": "year", "e": _date(365)})
    result = licensing.activate(code)
    assert result["valid"] is True and result["plan_label"] == "年付"
    assert (data_dir / "license.json").is_file()
    assert licensing.current()["valid"] is True

    store = json.loads((data_dir / "license.json").read_text(encoding="utf-8"))
    store["seen"] = int(time.time() * 1000) + 48 * 3600 * 1000
    (data_dir / "license.json").write_text(json.dumps(store), encoding="utf-8")
    rolled = licensing.current()
    assert rolled["valid"] is False and "调早" in rolled["reason"]


@pytest.fixture
def client(data_dir):
    with TestClient(main.app) as api:
        api.headers["Authorization"] = f"Bearer {get_token()}"
        yield api


def test_license_api_and_gate(keypair, client, monkeypatch):
    monkeypatch.setenv("DDSHIFT_ENFORCE_LICENSE", "1")

    state = client.get("/api/v1/license").raise_for_status().json()["data"]
    assert state["valid"] is False and state["machine_id"] == MACHINE

    # 启动器靠 /api/v1/health 判断本地服务是否起来，未激活时也必须能访问
    health = client.get("/api/v1/health")
    assert health.status_code == 200

    blocked = client.get("/api/v1/proxies")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "LICENSE_REQUIRED"

    rejected = client.post("/api/v1/license/activate", json={"code": "bad"}).raise_for_status().json()["data"]
    assert rejected["valid"] is False
    assert client.get("/api/v1/proxies").status_code == 403

    code = _sign(keypair, {"m": MACHINE, "p": "month", "e": _date(31)})
    activated = client.post("/api/v1/license/activate", json={"code": code}).raise_for_status().json()["data"]
    assert activated["valid"] is True
    assert client.get("/api/v1/license").json()["data"]["valid"] is True
    assert client.get("/api/v1/proxies").status_code == 200


def test_gate_is_inactive_under_pytest_by_default(client):
    assert client.get("/api/v1/proxies").status_code == 200
