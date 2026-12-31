"""Table import: host:port proxy cells without a scheme use the selected default protocol."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ddshift.services.core import main, security

MAPPING = {"name": 0, "account_username": 1, "account_password": 2, "proxy": 3}


@pytest.fixture
def api(data_dir):
    with TestClient(main.app, headers={"Authorization": f"Bearer {security.get_token()}"}) as client:
        yield client


def _preview(api, text: str, **extra):
    payload = {"pasted_text": text, "mapping": MAPPING, **extra}
    return api.post("/api/v1/import/table/preview", json=payload).raise_for_status().json()["data"]


def test_default_proxy_protocol_defaults_to_http_and_honors_socks5(api):
    text = "alpha\ta@test.com\tpw\t198.51.100.21:8080\n"
    assert _preview(api, text)["rows"][0]["proxy_summary"] == "http://198.51.100.21:8080"
    assert _preview(api, text, default_proxy_protocol="http")["rows"][0]["proxy_summary"] == "http://198.51.100.21:8080"
    assert _preview(api, text, default_proxy_protocol="socks5")["rows"][0]["proxy_summary"] == "socks5://198.51.100.21:8080"


def test_explicit_scheme_and_invalid_default_value(api):
    # socks5:// in the cell still wins over the HTTP default; an explicit http:// wins over the SOCKS5 default.
    text = "alpha\ta@test.com\tpw\tsocks5://198.51.100.21:1080\nbeta\tb@test.com\tpw\thttp://198.51.100.22:8080\n"
    rows = _preview(api, text, default_proxy_protocol="http")["rows"]
    assert [r["proxy_summary"] for r in rows] == ["socks5://198.51.100.21:1080", "http://198.51.100.22:8080"]
    rows = _preview(api, text, default_proxy_protocol="socks5")["rows"]
    assert [r["proxy_summary"] for r in rows] == ["socks5://198.51.100.21:1080", "http://198.51.100.22:8080"]
    # Unknown values fall back to HTTP.
    assert _preview(api, "alpha\ta@test.com\tpw\t198.51.100.23:9090\n", default_proxy_protocol="ftp")["rows"][0]["proxy_summary"] == "http://198.51.100.23:9090"


def test_commit_creates_proxy_with_selected_default_protocol(api):
    text = "alpha\ta@test.com\tpw\t198.51.100.31:1080\n"
    api.post("/api/v1/import/table/commit", json={"pasted_text": text, "mapping": MAPPING, "default_proxy_protocol": "socks5"}).raise_for_status()
    proxies = api.get("/api/v1/proxies").raise_for_status().json()["data"]
    assert len(proxies) == 1
    assert proxies[0]["protocol"] == "socks5" and proxies[0]["host"] == "198.51.100.31" and proxies[0]["port"] == 1080


def test_multipart_form_accepts_default_proxy_protocol(api):
    csv_bytes = "窗口名称,账号,密码,代理\nform-row,form@test.com,pw,198.51.100.41:1080\n".encode("utf-8")
    prev = api.post(
        "/api/v1/import/table/preview",
        files={"file": ("rows.csv", csv_bytes, "text/csv")},
        data={"default_proxy_protocol": "socks5"},
    ).raise_for_status().json()["data"]
    assert prev["rows"][0]["proxy_summary"] == "socks5://198.51.100.41:1080"
    prev_http = api.post(
        "/api/v1/import/table/preview",
        files={"file": ("rows.csv", csv_bytes, "text/csv")},
    ).raise_for_status().json()["data"]
    assert prev_http["rows"][0]["proxy_summary"] == "http://198.51.100.41:1080"
