"""Profile lifecycle, fingerprint preset, CDP session, and batch mixins for DDShiftClient."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from .errors import DDShiftError


class _ProfilesMixin:
    """Profile CRUD, recycle bin, default browser, launch/stop, CDP, and batch operations."""

    def list_profiles(
        self,
        status: str = "",
        q: str = "",
        page_size: int = 200,
        group_id: str = "",
        tag: str = "",
        field: str = "all",
        op: str = "contains",
        sort: str = "last_opened",
        order: str = "desc",
        *,
        identity_only: bool = False,
        include_personal: bool = False,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "page": page,
            "page_size": page_size,
            "status": status,
            "q": q,
            "group_id": group_id,
            "tag": tag,
            "field": field,
            "op": op,
            "sort": sort,
            "order": order,
            "identity_only": identity_only,
        }
        if include_personal:
            params["include_personal"] = True
        data = self._request("GET", "/profiles", params=params)
        return data["items"]

    def get_profile(self, profile_id: str) -> dict[str, Any]:
        return self._request("GET", f"/profiles/{profile_id}")

    def create_profile(
        self,
        name: str,
        os_family: str = "auto",
        proxy_id: str | None = None,
        proxy_text: str = "",
        tags: list[str] | None = None,
        remark: str = "",
        group_id: str | None = None,
        headless: bool = False,
        auto_preset: bool = True,
        startup_urls: list[str] | None = None,
        **extra: Any,
    ) -> dict[str, Any]:
        legacy_os = extra.pop("os", None)
        if os_family == "auto" and legacy_os in ("windows", "macos", "linux"):
            os_family = legacy_os
        legacy_proxy = extra.pop("proxy_url", None)
        if not proxy_text and isinstance(legacy_proxy, str) and legacy_proxy.strip():
            proxy_text = legacy_proxy.strip()
        legacy_kernel = extra.pop("chromium_kernel_version", None)
        if legacy_kernel and not extra.get("chromium_version"):
            extra["chromium_version"] = legacy_kernel
        body: dict[str, Any] = {
            "name": name,
            "engine": "chromium",
            "proxy_id": proxy_id,
            "group_id": group_id,
            "tags": tags or [],
            "remark": remark,
            "headless": headless,
            **extra,
        }
        if startup_urls:
            body.setdefault("startup_page", "custom")
            body["startup_urls"] = startup_urls
        if auto_preset:
            preset = self.generate_chromium_preset(os_family=os_family)
            # Let server-side profile_defaults govern noise tier, WebRTC policy, local_fonts,
            # and native same-OS User-Agent (only fill UA on cross-OS presets).
            copy_keys = [
                "chromium_platform",
                "chromium_webgl",
                "chromium_screen",
                "browser_window_size",
                "chromium_hardware_concurrency",
                "chromium_device_memory",
                "geolocation",
            ]
            if preset.get("cross_os_simulated"):
                copy_keys.append("chromium_user_agent")
            for key in copy_keys:
                if key in preset:
                    body.setdefault(key, preset.get(key))
        created = self._request("POST", "/profiles", json=body)
        if proxy_text and proxy_text.strip():
            res = self.assign_proxy(created["id"], mode="custom", text=proxy_text)
            return res.get("profile", created)
        return created

    def update_profile(self, profile_id: str, **fields: Any) -> dict[str, Any]:
        payload = {k: v for k, v in fields.items() if v is not None}
        return self._request("PATCH", f"/profiles/{profile_id}", json=payload)

    def delete_profile(self, profile_id: str, delete_data: bool = True) -> dict[str, Any]:
        return self._request("DELETE", f"/profiles/{profile_id}", params={"delete_data": delete_data})

    def trash_profile(self, profile_id: str) -> dict[str, Any]:
        """Move a stopped profile to the recycle bin, keeping its local data."""
        return self._request("POST", f"/profiles/{profile_id}/trash")

    def list_trashed_profiles(self) -> list[dict[str, Any]]:
        return self._request("GET", "/trash/profiles")

    def restore_profile(self, profile_id: str) -> dict[str, Any]:
        return self._request("POST", f"/trash/profiles/{profile_id}/restore")

    def purge_trashed_profile(self, profile_id: str) -> dict[str, Any]:
        """Permanently delete a recycled profile and its local browser data."""
        return self._request("DELETE", f"/trash/profiles/{profile_id}")

    def duplicate_profile(self, profile_id: str) -> dict[str, Any]:
        return self._request("POST", f"/profiles/{profile_id}/duplicate")

    def get_default_browser(self, *, create_if_missing: bool = True) -> dict[str, Any]:
        """Return the designated Default Main Browser state."""
        params = None if create_if_missing else {"create_if_missing": "false"}
        return self._request("GET", "/default-browser", params=params)

    def focus_profile(self, profile_id: str) -> dict[str, Any]:
        """Bring a running profile window to the OS foreground."""
        return self._request("POST", f"/profiles/{profile_id}/focus")

    def set_default_browser(self, profile_id: str) -> dict[str, Any]:
        """Designate an existing non-store-guarded profile as the Default Main Browser."""
        return self._request("PUT", "/default-browser", json={"profile_id": profile_id})

    def launch_default_browser(
        self,
        *,
        url: str = "",
        focus: bool = True,
        actor: str = "cli",
    ) -> dict[str, Any]:
        """Launch or focus the Default Main Browser (optionally opening a URL)."""
        body: dict[str, Any] = {"focus": bool(focus), "actor": actor}
        if url:
            body["url"] = url
        return self._request("POST", "/default-browser/launch", json=body)

    def reset_fingerprint(self, profile_id: str, os_family: str = "auto") -> dict[str, Any]:
        """New coherent Chromium fingerprint preset, cookies kept. The profile must be stopped."""
        return self._request(
            "POST",
            f"/profiles/{profile_id}/randomize-chromium",
            json={"os_family": os_family},
        )

    def generate_chromium_preset(
        self,
        os_family: str = "auto",
        chromium_version: str = "",
        seed: int | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/chromium/fingerprint-preset",
            json={"os_family": os_family, "chromium_version": chromium_version, "seed": seed},
        )

    def randomize_chromium(self, profile_id: str, os_family: str = "auto") -> dict[str, Any]:
        return self.reset_fingerprint(profile_id, os_family=os_family)

    def launch(self, profile_id: str, *, background: bool = False) -> dict[str, Any]:
        payload = {"background": True} if background else None
        return self._request("POST", f"/profiles/{profile_id}/launch", json=payload)

    def stop(self, profile_id: str) -> dict[str, Any]:
        return self._request("POST", f"/profiles/{profile_id}/stop")

    def status(self, profile_id: str) -> dict[str, Any]:
        return self._request("GET", f"/profiles/{profile_id}/status")

    def cdp_endpoint(self, profile_id: str, *, timeout: float = 5.0) -> dict[str, Any]:
        """Return loopback CDP connection details (`cdp_url`, `ws_url`, `http_url`, `port`)."""
        return self._request(
            "GET", f"/profiles/{profile_id}/cdp", params={"timeout": timeout}
        )

    def cdp_url(
        self,
        profile_id: str,
        *,
        launch_if_stopped: bool = True,
        background: bool = False,
        timeout: float = 8.0,
    ) -> str:
        """Return a ready-to-use loopback CDP URL for Playwright, browser-use, or Stagehand."""
        if launch_if_stopped:
            try:
                info = self.status(profile_id)
            except DDShiftError:
                info = {}
            if str((info or {}).get("state") or "").lower() not in ("running", "starting"):
                self.launch(profile_id, background=background)
        ep = self.cdp_endpoint(profile_id, timeout=timeout)
        return str(ep.get("cdp_url") or ep.get("ws_url") or "")

    @contextmanager
    def cdp_session(
        self,
        profile_id: str,
        *,
        background: bool = False,
        stop_on_exit: bool = True,
        timeout: float = 8.0,
    ) -> Iterator[str]:
        """Context manager that launches an isolated profile, yields its CDP URL, and stops it."""
        url = self.cdp_url(
            profile_id,
            launch_if_stopped=True,
            background=background,
            timeout=timeout,
        )
        try:
            yield url
        finally:
            if stop_on_exit:
                try:
                    self.stop(profile_id)
                except DDShiftError:
                    pass

    def verify(self, profile_id: str) -> dict[str, Any]:
        return self._request("POST", f"/profiles/{profile_id}/verify")

    def self_test(self, profile_id: str) -> dict[str, Any]:
        return self._request("POST", f"/profiles/{profile_id}/self-test")

    def batch_async(self, action: str, ids: list[str]) -> dict[str, Any]:
        return self._request("POST", "/profiles/batch-async", json={"action": action, "ids": ids})

    def job(self, job_id: str) -> dict[str, Any]:
        return self._request("GET", f"/jobs/{job_id}")

    def batch(
        self,
        action: str,
        ids: list[str],
        group_id: str | None = None,
        tags: list[str] | None = None,
        delete_data: bool = True,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/profiles/batch",
            json={
                "action": action,
                "ids": ids,
                "group_id": group_id,
                "tags": tags,
                "delete_data": delete_data,
            },
        )
