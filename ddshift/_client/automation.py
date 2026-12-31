"""2FA/autofill, window synchronizer, Cookie Robot warmup, and bookmarks mixin for DDShiftClient."""

from __future__ import annotations

from typing import Any


class _AutomationMixin:
    """2FA/OTP autofill, human paste, window layout/synchronizer, warmup, and bookmarks."""

    def get_totp(self, profile_id: str, *, platform: str = "") -> dict[str, Any]:
        params = {"platform": platform} if platform else None
        return self._request("GET", f"/profiles/{profile_id}/totp", params=params)

    def autofill(
        self,
        profile_id: str,
        *,
        submit: bool = False,
        target_id: str = "",
        platform: str = "",
        speed: float = 1.15,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"submit": submit, "target_id": target_id}
        if platform:
            payload["platform"] = platform
        if speed != 1.15:
            payload["speed"] = speed
        return self._request("POST", f"/profiles/{profile_id}/autofill", json=payload)

    def autofill_email_otp(
        self,
        profile_id: str,
        *,
        target_id: str = "",
        submit: bool = False,
        timeout_sec: float = 12.0,
        fill: bool = True,
        max_age_sec: float | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "target_id": target_id,
            "submit": submit,
            "timeout_sec": timeout_sec,
            "fill": fill,
        }
        if max_age_sec is not None:
            payload["max_age_sec"] = max_age_sec
        return self._request("POST", f"/profiles/{profile_id}/autofill-email-otp", json=payload)

    def autofill_sms_otp(
        self,
        profile_id: str,
        *,
        target_id: str = "",
        submit: bool = False,
        timeout_sec: float = 10.0,
        fill: bool = True,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/profiles/{profile_id}/autofill-sms-otp",
            json={
                "target_id": target_id,
                "submit": submit,
                "timeout_sec": timeout_sec,
                "fill": fill,
            },
        )

    def paste_human(
        self,
        profile_id: str,
        text: str,
        *,
        selector: str = "",
        clear: bool = False,
        submit: bool = False,
        target_id: str = "",
        speed: float = 1.2,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/profiles/{profile_id}/paste-human",
            json={
                "text": text,
                "selector": selector,
                "clear": clear,
                "submit": submit,
                "target_id": target_id,
                "speed": speed,
            },
        )

    def arrange_windows(
        self,
        *,
        layout: str = "grid",
        profile_ids: list[str] | None = None,
        screen_width: int = 1728,
        screen_height: int = 1040,
        columns: int = 0,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/windows/arrange",
            json={
                "layout": layout,
                "profile_ids": profile_ids or [],
                "screen_width": screen_width,
                "screen_height": screen_height,
                "columns": columns,
            },
        )

    def broadcast_windows(
        self,
        action: str = "navigate",
        *,
        profile_ids: list[str] | None = None,
        url: str = "",
        text: str = "",
        texts_per_window: list[str] | None = None,
        selector: str = "",
        delta_y: float = 500.0,
        clear: bool = False,
        submit: bool = False,
        speed: float = 1.3,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/synchronizer/broadcast",
            json={
                "action": action,
                "profile_ids": profile_ids or [],
                "url": url,
                "text": text,
                "texts_per_window": texts_per_window or [],
                "selector": selector,
                "delta_y": delta_y,
                "clear": clear,
                "submit": submit,
                "speed": speed,
            },
        )

    def warmup_profile(
        self,
        profile_id: str,
        *,
        preset: str = "social_global",
        urls: list[str] | None = None,
        dwell_seconds: float = 2.0,
        scroll_rounds: int = 2,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/profiles/{profile_id}/warmup",
            json={
                "preset": preset,
                "urls": urls or [],
                "dwell_seconds": dwell_seconds,
                "scroll_rounds": scroll_rounds,
            },
        )

    def warmup_batch(
        self,
        profile_ids: list[str],
        *,
        preset: str = "social_global",
        urls: list[str] | None = None,
        dwell_seconds: float = 2.0,
        scroll_rounds: int = 2,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/warmup/batch",
            json={
                "ids": profile_ids,
                "preset": preset,
                "urls": urls or [],
                "dwell_seconds": dwell_seconds,
                "scroll_rounds": scroll_rounds,
            },
        )

    def list_bookmarks(self, group_id: str = "") -> list[dict[str, Any]]:
        return self._request("GET", "/bookmarks", params={"group_id": group_id})

    def create_bookmark(self, title: str, url: str, *, folder: str = "", group_id: str = "") -> dict[str, Any]:
        return self._request("POST", "/bookmarks", json={"title": title, "url": url, "folder": folder, "group_id": group_id})

    def delete_bookmark(self, bookmark_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/bookmarks/{bookmark_id}")
