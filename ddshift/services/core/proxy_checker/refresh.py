"""SSRF-guarded dynamic proxy IP rotation URL validation, encryption, and triggering."""

from __future__ import annotations

from ipaddress import ip_address, ip_network
import re
import socket
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from .routing import _facade

_REFRESH_BLOCKED_HOSTS = frozenset({
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata",
    "instance-data",
})
_REFRESH_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal")
_REFRESH_CGNAT_NET = ip_network("100.64.0.0/10")


def _is_blocked_refresh_ip(raw_addr: str) -> bool:
    try:
        ip = ip_address(raw_addr)
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None) is not None:
        ip = ip.ipv4_mapped  # type: ignore[assignment]
    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or ip.is_reserved
    ):
        return True
    if ip.version == 4 and ip in _REFRESH_CGNAT_NET:
        return True
    return False


def validate_refresh_url(raw_url: str | None) -> str:
    """Validate an optional dynamic-proxy IP rotation URL against SSRF and malformed inputs."""
    sock_mod = _facade("socket", socket)
    clean = str(raw_url or "").strip()
    if not clean:
        return ""
    if len(clean) > 2048 or re.search(r"[\x00-\x1f\x7f-\x9f\s]", clean):
        raise ValueError("刷新 URL 格式无效（不能包含空格或控制字符，长度不超过 2048）")
    parsed = urlsplit(clean)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError("刷新 URL 必须以 http:// 或 https:// 开头")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("刷新 URL 缺少有效的主机名")
    if host in _REFRESH_BLOCKED_HOSTS or any(host.endswith(sfx) for sfx in _REFRESH_BLOCKED_SUFFIXES):
        raise ValueError("刷新 URL 不允许指向本机或内网域名")
    try:
        ip_lit = ip_address(host)
    except ValueError:
        ip_lit = None
        # Reject non-canonical IPv4 literals (e.g. 127.1, 2130706433, 0x7f000001) that
        # ipaddress.ip_address() rejects as hostnames but OS resolvers accept as IPv4.
        try:
            packed = sock_mod.inet_aton(host)
            ip_lit = ip_address(sock_mod.inet_ntoa(packed))
        except OSError:
            ip_lit = None
    if ip_lit is not None and _is_blocked_refresh_ip(str(ip_lit)):
        raise ValueError("刷新 URL 必须指向公网地址（禁止访问本机或内网 IP）")
    return clean


def encrypt_refresh_url(raw_url: str | None) -> str:
    """Validate and encrypt a dynamic-proxy refresh URL before storing in SQLite."""
    from ..secret_store import encrypt

    clean = _facade("validate_refresh_url", validate_refresh_url)(raw_url)
    if not clean:
        return ""
    return encrypt(clean) or ""


def decrypt_refresh_url(stored: str | None) -> str:
    """Decrypt a stored refresh URL (transparently accepting legacy plaintext URLs)."""
    from ..secret_store import decrypt

    raw = str(stored or "").strip()
    if not raw:
        return ""
    if raw.lower().startswith(("http://", "https://")):
        return raw
    try:
        return (decrypt(raw) or "").strip()
    except ValueError:
        return ""


def trigger_proxy_refresh(refresh_url: str, *, timeout: float = 8.0) -> dict[str, Any]:
    """Call a dynamic proxy vendor's rotation URL safely (SSRF-checked, no redirects)."""
    sock_mod = _facade("socket", socket)
    httpx_mod = _facade("httpx", httpx)
    clean_url = _facade("validate_refresh_url", validate_refresh_url)(
        _facade("decrypt_refresh_url", decrypt_refresh_url)(refresh_url)
    )
    if not clean_url:
        raise ValueError("尚未配置代理刷新 URL")
    parsed = urlsplit(clean_url)
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)

    try:
        ip_address(host)
    except ValueError:
        try:
            infos = sock_mod.getaddrinfo(host, port, type=sock_mod.SOCK_STREAM)
        except socket.gaierror as exc:
            raise ValueError(f"刷新 URL 域名解析失败，已安全拦截：{exc}") from exc
        if not infos:
            raise ValueError("刷新 URL 域名未解析到有效公网 IP，已安全拦截")
        for info in infos:
            resolved = info[4][0]
            if _is_blocked_refresh_ip(resolved):
                raise ValueError(f"刷新 URL 域名解析到了非公网地址（{resolved}），已安全拦截")

    t0 = time.monotonic()
    try:
        with httpx_mod.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            resp = client.get(clean_url, headers={"User-Agent": "DDShift-ProxyRefresh/1.0"})
    except httpx.HTTPError as exc:
        raise ValueError(f"请求刷新 URL 失败：{exc}") from exc

    elapsed_ms = int(round((time.monotonic() - t0) * 1000))
    preview = re.sub(r"\s+", " ", (resp.text or "").strip())[:160]
    ok = 200 <= resp.status_code < 300
    if 300 <= resp.status_code < 400:
        raise ValueError(f"刷新 URL 返回重定向（HTTP {resp.status_code}），请填写最终直达接口地址")
    if not ok:
        raise ValueError(f"刷新 URL 返回 HTTP {resp.status_code}{f'：{preview}' if preview else ''}")
    return {
        "ok": True,
        "status_code": resp.status_code,
        "latency_ms": elapsed_ms,
        "response_preview": preview,
    }
