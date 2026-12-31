"""High-framerate, low-latency interactive CDP viewport bridge for DDShift.

Architecture:
- Connects to the profile's local Chromium DevToolsActivePort (strictly 127.0.0.1).
- Never enables Runtime.enable, Debugger.enable, or Console.enable (stealth-safe).
- Serves a dedicated loopback RFC 6455 WebSocket bridge (127.0.0.1:<ephemeral>) with
  per-session 256-bit token auth:
  * Server -> Client: binary frames ([4B header len][JSON header][raw JPEG bytes])
    for zero-base64 GPU-decoded ImageBitmap rendering, plus JSON meta frames.
  * Client -> Server: strict FIFO mouse, wheel, keyboard, IME text, and tab/nav
    commands over the same TCP_NODELAY socket (<0.2ms local latency, zero HTTP/1.1
    connection pool contention, zero out-of-order mousePressed/mouseReleased races).
- Automatically tracks target="_blank" / window.open popups via Target.setDiscoverTargets
  and switches tabs in-place without dropping the client stream.
"""

from __future__ import annotations

import time

from .. import cdp, launcher
from .manager import LiveViewportManager
from .relay import (
    _ALLOWED_KEY_TYPES,
    _ALLOWED_MOUSE_BUTTONS,
    _ALLOWED_MOUSE_TYPES,
    LiveViewportRelay,
)
from .ws_server import (
    _WS_GUID,
    _LoopbackWsServer,
    _ServerWebSocketConn,
    _normalize_url,
)

live_manager = LiveViewportManager()
cdp.register_cursor_listener(live_manager.on_cdp_cursor)
cdp.register_activity_listener(live_manager.on_cdp_activity)

__all__ = [
    "LiveViewportManager",
    "LiveViewportRelay",
    "_ALLOWED_KEY_TYPES",
    "_ALLOWED_MOUSE_BUTTONS",
    "_ALLOWED_MOUSE_TYPES",
    "_LoopbackWsServer",
    "_ServerWebSocketConn",
    "_WS_GUID",
    "_normalize_url",
    "cdp",
    "launcher",
    "live_manager",
    "time",
]
