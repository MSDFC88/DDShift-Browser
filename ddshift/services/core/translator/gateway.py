"""Dedicated ephemeral loopback HTTP gateway isolating Chromium translate requests."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .. import config
from .config_cache import (
    _facade,
    get_translate_config,
    parse_translate_token,
    resolve_profile_proxy_url,
    verify_translate_token,
)
from .element_js import render_chrome_language_list, render_native_element_js
from .engines import translate_batch

_GATEWAY_LOCK = threading.Lock()
_GATEWAY_SERVER: ThreadingHTTPServer | None = None
_GATEWAY_PORT: int | None = None
_MAX_GATEWAY_BODY_BYTES = 256 * 1024


class _DaemonThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


class _TranslateGatewayHandler(BaseHTTPRequestHandler):
    """Minimal token-gated loopback handler exposing ONLY the 3 Native Translate routes."""

    server_version = " HTTP"
    sys_version = ""

    def log_message(self, _format: str, *_args: Any) -> None:
        return

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        *,
        content_type: str = "application/json; charset=utf-8",
        corp: str = "same-origin",
        cors_origin: str = "",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", corp)
        if cors_origin:
            # Never reflect arbitrary Origin headers: emit non-credentialed wildcard CORS only.
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-DDShift-Translate-Key")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        *,
        corp: str = "same-origin",
        cors_origin: str = "",
    ) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, raw, corp=corp, cors_origin=cors_origin)

    def do_OPTIONS(self) -> None:  # noqa: N802
        parts = urlsplit(self.path)
        if parts.path != "/api/v1/native-translate/batch":
            self._send_bytes(404, b"", content_type="text/plain; charset=utf-8")
            return
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-DDShift-Translate-Key")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parts = urlsplit(self.path)
        qs = parse_qs(parts.query, keep_blank_values=False)
        verify_fn = _facade("verify_translate_token", verify_translate_token)
        get_cfg = _facade("get_translate_config", get_translate_config)
        if parts.path == "/translate_a/l":
            key = (qs.get("key") or [""])[0]
            if not verify_fn(key):
                self._send_json(401, {"error": {"code": "UNAUTHORIZED", "message": "无效的翻译访问令牌"}})
                return
            if not get_cfg().get("enabled", True):
                self._send_json(
                    403,
                    {"error": {"code": "TRANSLATE_DISABLED", "message": "原生整页翻译已关闭，拒绝外发翻译请求"}},
                )
                return
            lang_list_fn = _facade("render_chrome_language_list", render_chrome_language_list)
            self._send_json(200, lang_list_fn(), corp="cross-origin")
            return

        if parts.path == "/api/v1/native-translate/element.js":
            tr_key = self.headers.get("x-ddshift-translate-key", "") or (qs.get("tk") or [""])[0]
            if not verify_fn(tr_key):
                self._send_json(401, {"error": {"code": "UNAUTHORIZED", "message": "无效的翻译访问令牌"}})
                return
            if not get_cfg().get("enabled", True):
                self._send_json(
                    403,
                    {"error": {"code": "TRANSLATE_DISABLED", "message": "原生整页翻译已关闭，拒绝外发翻译请求"}},
                )
                return
            srv_port = int(self.server.server_address[1])
            render_js = _facade("render_native_element_js", render_native_element_js)
            js_body = render_js(
                bound_token=tr_key,
                gateway_origin=f"http://127.0.0.1:{srv_port}",
            ).encode("utf-8")
            self._send_bytes(
                200,
                js_body,
                content_type="application/javascript; charset=utf-8",
                corp="cross-origin",
            )
            return

        self._send_bytes(404, b"", content_type="text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        parts = urlsplit(self.path)
        if parts.path != "/api/v1/native-translate/batch":
            self._send_bytes(404, b"", content_type="text/plain; charset=utf-8")
            return

        # Require custom header token on POST /batch (never accept ?tk= in URL query string).
        tr_key = self.headers.get("x-ddshift-translate-key", "").strip()
        ok_tok, token_pid = _facade("parse_translate_token", parse_translate_token)(tr_key)
        if not ok_tok:
            self._send_json(401, {"error": {"code": "UNAUTHORIZED", "message": "无效的翻译访问令牌"}})
            return
        if not _facade("get_translate_config", get_translate_config)().get("enabled", True):
            self._send_json(
                403,
                {"error": {"code": "TRANSLATE_DISABLED", "message": "原生整页翻译已关闭，拒绝外发翻译请求"}},
            )
            return

        try:
            length = int(self.headers.get("content-length") or "0")
        except ValueError:
            length = -1
        max_body = int(_facade("_MAX_GATEWAY_BODY_BYTES", _MAX_GATEWAY_BODY_BYTES))
        if length < 0 or length > max_body:
            self._send_json(413, {"error": {"code": "PAYLOAD_TOO_LARGE", "message": "翻译请求体超出限制"}})
            return
        raw_body = self.rfile.read(length) if length > 0 else b""
        try:
            payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except (UnicodeDecodeError, ValueError):
            self._send_json(422, {"error": {"code": "INVALID_JSON", "message": "请求体必须是合法 JSON"}})
            return
        if not isinstance(payload, dict):
            self._send_json(422, {"error": {"code": "INVALID_JSON", "message": "请求体必须为对象"}})
            return

        raw_texts = payload.get("texts")
        if not isinstance(raw_texts, list):
            self._send_json(422, {"error": {"code": "INVALID_TEXTS", "message": "texts 必须为字符串数组"}})
            return
        texts = [str(item or "") for item in raw_texts[:120]]
        source_lang = str(payload.get("source_lang") or "auto").strip()
        target_lang = str(payload.get("target_lang") or "").strip()
        engine = str(payload.get("engine") or "").strip()
        origin = str(self.headers.get("origin") or "").strip()
        resolve_px = _facade("resolve_profile_proxy_url", resolve_profile_proxy_url)
        batch_fn = _facade("translate_batch", translate_batch)
        try:
            strict_px, px_url = resolve_px(token_pid) if token_pid else (False, None)
            result = batch_fn(
                texts,
                target_lang=target_lang,
                source_lang=source_lang,
                engine=engine,
                proxy_url=px_url,
                strict_proxy=strict_px,
            )
            self._send_json(200, {"data": result}, corp="cross-origin", cors_origin=origin)
        except RuntimeError as exc:
            self._send_json(
                502,
                {"error": {"code": "TRANSLATE_FAILED", "message": str(exc)}},
                corp="cross-origin",
                cors_origin=origin,
            )


def get_translate_gateway_port() -> int | None:
    with _GATEWAY_LOCK:
        return _GATEWAY_PORT


def ensure_translate_gateway() -> int:
    """Start (if not already running) the dedicated ephemeral-port loopback translate gateway."""
    global _GATEWAY_SERVER, _GATEWAY_PORT
    cfg_mod = _facade("config", config)
    with _GATEWAY_LOCK:
        if _GATEWAY_SERVER is not None and _GATEWAY_PORT:
            return _GATEWAY_PORT
        for _ in range(4):
            srv = _DaemonThreadingHTTPServer(("127.0.0.1", 0), _TranslateGatewayHandler)
            assigned_port = int(srv.server_address[1])
            if assigned_port != int(cfg_mod.PORT):
                break
            srv.server_close()
        _GATEWAY_SERVER = srv
        _GATEWAY_PORT = assigned_port
        t = threading.Thread(
            target=srv.serve_forever,
            name="ddshift-translate-gateway",
            daemon=True,
        )
        t.start()
        return assigned_port


def stop_translate_gateway() -> None:
    """Shut down the dedicated loopback translate gateway cleanly."""
    global _GATEWAY_SERVER, _GATEWAY_PORT
    with _GATEWAY_LOCK:
        srv = _GATEWAY_SERVER
        _GATEWAY_SERVER = None
        _GATEWAY_PORT = None
    if srv is not None:
        try:
            srv.shutdown()
        except Exception:  # noqa: BLE001
            pass
        try:
            srv.server_close()
        except Exception:  # noqa: BLE001
            pass
