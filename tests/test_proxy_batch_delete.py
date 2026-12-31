"""Batch delete of selected proxies skips proxies still bound to a profile or used as a relay."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ddshift.services.core import db, main
from ddshift.services.core.security import get_token


@pytest.fixture
def client(data_dir):
    with TestClient(main.app) as api:
        api.headers["Authorization"] = f"Bearer {get_token()}"
        yield api


def _proxy(client, name: str, host: str, port: int) -> str:
    return client.post("/api/v1/proxies", json={"name": name, "protocol": "http", "host": host, "port": port}).raise_for_status().json()["data"]["id"]


def test_batch_delete_removes_selected_and_skips_bound_or_relay_proxies(client):
    bound = _proxy(client, "bound", "198.51.100.1", 8080)
    relay_node = _proxy(client, "relay-node", "198.51.100.2", 1080)
    uses_relay = _proxy(client, "uses-relay", "198.51.100.3", 8081)
    free = _proxy(client, "free", "198.51.100.4", 8082)
    client.patch(f"/api/v1/proxies/{uses_relay}", json={"relay_mode": "always", "relay_proxy_id": relay_node}).raise_for_status()
    pid = client.post("/api/v1/profiles", json={"name": "Win-01"}).raise_for_status().json()["data"]["id"]
    client.post("/api/v1/profiles/batch-proxy", json={"profile_ids": [pid], "mode": "shared", "proxy_id": bound}).raise_for_status()

    result = client.post(
        "/api/v1/proxies/batch-delete",
        json={"ids": [bound, relay_node, uses_relay, free, "px_missing", free]},
    ).raise_for_status().json()["data"]
    # bound -> in use; relay_node -> used as pre-proxy; uses_relay & free -> deleted; missing/duplicate ignored.
    assert result == {"deleted": 2, "skipped": 2}

    remaining = {p["id"] for p in client.get("/api/v1/proxies").json()["data"]}
    assert remaining == {bound, relay_node}
    assert client.get(f"/api/v1/profiles/{pid}").json()["data"]["proxy"]["id"] == bound


def test_batch_delete_rejects_empty_selection(client):
    response = client.post("/api/v1/proxies/batch-delete", json={"ids": ["", "  "]})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "EMPTY_PROXIES"


def test_batch_delete_requires_explicit_selection_not_whole_vault(client):
    keep = _proxy(client, "keep", "198.51.100.9", 8089)
    response = client.post("/api/v1/proxies/batch-delete", json={"ids": []})
    assert response.status_code == 422
    assert [p["id"] for p in client.get("/api/v1/proxies").json()["data"]] == [keep]
