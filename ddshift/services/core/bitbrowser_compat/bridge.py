"""Opt-in loopback-only BitBrowser HTTP bridge server (default OFF, 127.0.0.1:54345)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Lock, Thread
from typing import Any
from urllib.parse import urlparse

from .. import db, security
from .crud import op_browser_update
from .operations import (
    op_browser_close,
    op_browser_delete,
    op_browser_detail,
    op_browser_list,
    op_browser_open,
    op_browser_pids,
    op_health,
    op_windowbounds,
)
from .schema import (
    BRIDGE_SETTING_KEY,
    DEFAULT_BRIDGE_PORT,
    MAX_BRIDGE_BODY_BYTES,
    _err,
    _facade,
)


def dispatch_compat_path(path: str, payload: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    """Route a normalized BitBrowser compat path (e.g. ``/browser/open``) to its handler."""
    clean = "/" + (path or "").strip().strip("/")
    handlers = {
        "/health": _facade("op_health", op_health),
        "/browser/list": _facade("op_browser_list", op_browser_list),
        "/browser/detail": _facade("op_browser_detail", op_browser_detail),
        "/browser/open": _facade("op_browser_open", op_browser_open),
        "/browser/close": _facade("op_browser_close", op_browser_close),
        "/browser/update": lambda p: _facade("op_browser_update", op_browser_update)(p, partial=False),
        "/browser/update/partial": lambda p: _facade("op_browser_update", op_browser_update)(p, partial=True),
        "/browser/delete": _facade("op_browser_delete", op_browser_delete),
        "/browser/pids": lambda p: _facade("op_browser_pids", op_browser_pids)(p, alive_only=False),
        "/browser/pids/alive": lambda p: _facade("op_browser_pids", op_browser_pids)(p, alive_only=True),
        "/windowbounds": _facade("op_windowbounds", op_windowbounds),
    }
    fn = handlers.get(clean)
    if fn is None:
        return 404, _err(f"不支持的 BitBrowser 兼容接口：{clean}")
    return 200, fn(payload or {})


def load_bridge_config() -> dict[str, Any]:
    raw = db.get_setting(BRIDGE_SETTING_KEY, None)
    enabled = False
    port = DEFAULT_BRIDGE_PORT
    if isinstance(raw, dict):
        enabled = bool(raw.get("enabled", False))
        try:
            p = int(raw.get("port", DEFAULT_BRIDGE_PORT))
            if 1024 <= p <= 65535:
                port = p
        except (TypeError, ValueError):
            port = DEFAULT_BRIDGE_PORT
    return {"enabled": enabled, "port": port}


def save_bridge_config(enabled: bool, port: int) -> dict[str, Any]:
    if not isinstance(port, int) or not (1024 <= port <= 65535):
        raise ValueError("兼容端口必须是 1024-65535 之间的整数")
    cfg = {"enabled": bool(enabled), "port": int(port)}
    db.set_setting(BRIDGE_SETTING_KEY, cfg)
    return cfg


class _ReusableLoopbackHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _make_bridge_handler(bound_port: int):
    allowed_hosts = {
        f"127.0.0.1:{bound_port}",
        f"localhost:{bound_port}",
        f"[::1]:{bound_port}",
        "127.0.0.1",
        "localhost",
    }

    class _BitBrowserBridgeHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.close_connection = True
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(raw)

        def _check_local_guards(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            if host and host not in allowed_hosts:
                self._send_json(403, _err("非法的 Host 请求头"))
                return False
            origin = (self.headers.get("Origin") or "").strip()
            if origin and not security.is_allowed_origin(origin):
                self._send_json(403, _err("禁止跨站 Origin 访问本地 BitBrowser 兼容端口"))
                return False
            fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if fetch_site == "cross-site":
                self._send_json(403, _err("禁止跨站浏览器页面调用本地兼容端口"))
                return False
            return True

        def do_GET(self) -> None:  # noqa: N802
            if not self._check_local_guards():
                return
            path = urlparse(self.path).path
            if path in ("/", "/health"):
                self._send_json(200, op_health())
                return
            self._send_json(404, _err(f"不支持的 GET 接口：{path}"))

        def do_POST(self) -> None:  # noqa: N802
            if not self._check_local_guards():
                return
            try:
                content_len = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                self._send_json(400, _err("无效的 Content-Length"))
                return
            max_bytes = int(_facade("MAX_BRIDGE_BODY_BYTES", MAX_BRIDGE_BODY_BYTES))
            if content_len < 0 or content_len > max_bytes:
                self._send_json(413, _err("请求体超过 2 MB 限制"))
                return
            raw_body = self.rfile.read(content_len) if content_len > 0 else b""
            payload: dict[str, Any] = {}
            if raw_body.strip():
                try:
                    parsed = json.loads(raw_body.decode("utf-8"))
                    if not isinstance(parsed, dict):
                        self._send_json(400, _err("请求体必须是 JSON 对象"))
                        return
                    payload = parsed
                except (UnicodeDecodeError, ValueError):
                    self._send_json(400, _err("请求体不是有效的 JSON"))
                    return
            path = urlparse(self.path).path
            status, body = _facade("dispatch_compat_path", dispatch_compat_path)(path, payload)
            self._send_json(status, body)

    return _BitBrowserBridgeHandler


class BitBrowserBridgeManager:
    """Manages the optional 127.0.0.1:<port> BitBrowser compatibility listener."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._server: _ReusableLoopbackHTTPServer | None = None
        self._thread: Thread | None = None
        self._port: int | None = None
        self._last_error: str = ""

    def start(self, port: int = DEFAULT_BRIDGE_PORT) -> dict[str, Any]:
        with self._lock:
            if self._server is not None and self._port == port:
                return self._status_locked()
            self._stop_locked()
            try:
                srv = _ReusableLoopbackHTTPServer(("127.0.0.1", int(port)), _make_bridge_handler(int(port)))
                actual_port = int(srv.server_address[1])
                srv.RequestHandlerClass = _make_bridge_handler(actual_port)
            except OSError as exc:
                self._last_error = f"无法监听 127.0.0.1:{port}：{exc}"
                raise ValueError(self._last_error) from exc
            t = Thread(target=srv.serve_forever, name=f"ddshift-bitbrowser-bridge-{actual_port}", daemon=True)
            t.start()
            self._server = srv
            self._thread = t
            self._port = actual_port
            self._last_error = ""
            return self._status_locked()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_locked()
            return self._status_locked()

    def _stop_locked(self) -> None:
        srv = self._server
        thr = self._thread
        self._server = None
        self._thread = None
        self._port = None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:  # noqa: BLE001
                pass
            try:
                srv.server_close()
            except Exception:  # noqa: BLE001
                pass
        if thr is not None and thr.is_alive():
            thr.join(timeout=2.0)

    def sync_from_db(self) -> dict[str, Any]:
        cfg = load_bridge_config()
        if cfg["enabled"]:
            try:
                return self.start(cfg["port"])
            except ValueError:
                return self.status()
        return self.stop()

    def _status_locked(self) -> dict[str, Any]:
        cfg = load_bridge_config()
        running = self._server is not None and self._thread is not None and self._thread.is_alive()
        port = self._port if running else cfg["port"]
        return {
            "enabled": bool(cfg["enabled"]),
            "running": running,
            "host": "127.0.0.1",
            "port": port,
            "bridge_url": f"http://127.0.0.1:{port}",
            "auth_compat_base": "/api/v1/compat/bitbrowser",
            "last_error": self._last_error,
            "endpoints": [
                "/health",
                "/browser/list",
                "/browser/detail",
                "/browser/open",
                "/browser/close",
                "/browser/update",
                "/browser/update/partial",
                "/browser/delete",
                "/browser/pids",
                "/browser/pids/alive",
                "/windowbounds",
            ],
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._status_locked()


bridge = BitBrowserBridgeManager()
