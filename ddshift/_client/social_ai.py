"""Social media staging/calendar and AI Account Hub plugin mixin for DDShiftClient."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .errors import DDShiftError


class _SocialAIMixin:
    """Media Vault staging, AI Account Hub pooling, and Social Ops calendar scheduling."""

    def _upload_local_media_stream(self, path: Path) -> dict[str, Any]:
        size = path.stat().st_size
        headers = {
            "Content-Type": "application/octet-stream",
            "Content-Length": str(size),
        }
        if size <= 16 * 1024 * 1024:
            return self._request(
                "POST",
                "/social-ops/media",
                params={"filename": path.name},
                content=path.read_bytes(),
                headers=headers,
            )

        def _chunks():
            with path.open("rb") as fh:
                while True:
                    chunk = fh.read(1024 * 1024)
                    if not chunk:
                        break
                    yield chunk

        return self._request(
            "POST",
            "/social-ops/media",
            params={"filename": path.name},
            content=_chunks(),
            headers=headers,
            timeout=max(180.0, 60.0 + size / (1024 * 1024)),
        )

    def stage_social_media(self, file_path: str) -> dict[str, Any]:
        raw = str(file_path or "").strip()
        p = Path(raw).expanduser().resolve()
        is_local = "127.0.0.1" in self.base_url or "localhost" in self.base_url
        is_scoped = bool(getattr(self, "_is_scoped_token", False))
        if p.is_file():
            if is_local and not is_scoped:
                try:
                    return self._request("POST", "/social-ops/media", json={"file_path": str(p)})
                except DDShiftError as exc:
                    if exc.code != "SCOPE_DENIED":
                        raise
            return self._upload_local_media_stream(p)
        return self._request("POST", "/social-ops/media", json={"file_path": raw})

    # AI Account Hub (ai_accounts plugin) -------------------------------------

    def ai_accounts_list(self, provider_id: str = "all", query: str = "") -> dict[str, Any]:
        return self._request(
            "GET",
            "/ext/ai-accounts/state",
            params={"provider_id": (provider_id or "all").strip().lower(), "q": query or ""},
        )

    def ai_accounts_refresh_quotas(
        self,
        provider_id: str = "all",
        *,
        account_id: str = "",
        allow_network: bool = True,
    ) -> dict[str, Any]:
        aid = str(account_id or "").strip()
        if aid:
            return self._request(
                "POST",
                f"/ext/ai-accounts/accounts/{aid}/refresh",
                json={"allow_network": bool(allow_network)},
            )
        return self._request(
            "POST",
            "/ext/ai-accounts/refresh-all",
            json={"provider_id": (provider_id or "all").strip().lower(), "allow_network": bool(allow_network)},
        )

    def ai_accounts_smart_switch(
        self,
        provider_id: str,
        *,
        exclude_account_id: str = "",
        open_browser: bool = True,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/ext/ai-accounts/smart-switch",
            json={
                "provider_id": str(provider_id or "").strip().lower(),
                "exclude_account_id": str(exclude_account_id or "").strip(),
                "open_browser": bool(open_browser),
            },
        )

    def ai_accounts_cooldown(self, account_id: str, minutes: int = 15) -> dict[str, Any]:
        aid = str(account_id or "").strip()
        return self._request(
            "POST",
            f"/ext/ai-accounts/accounts/{aid}/cooldown",
            json={"minutes": int(minutes)},
        )

    # Social Ops Calendar -----------------------------------------------------

    def schedule_social_post(
        self,
        title: str,
        *,
        content_body: str = "",
        media_paths: list[str] | None = None,
        media_urls: list[str] | None = None,
        profile_id: str | None = None,
        platform: str = "TikTok",
        scheduled_at: str = "",
        target_url: str = "",
        jitter_minutes: int = 12,
        slice_duration_min: int = 10,
        swap_out_after: bool = True,
        publish_mode: str = "auto",
        run_now: bool = False,
    ) -> dict[str, Any]:
        urls = list(media_urls or [])
        for fp in media_paths or []:
            if str(fp or "").strip():
                staged = self.stage_social_media(str(fp).strip())
                if staged["url"] not in urls:
                    urls.append(staged["url"])
        created = self._request(
            "POST",
            "/social-ops/calendar",
            json={
                "domain": "social",
                "task_type": "post",
                "title": title,
                "content_body": content_body,
                "media_urls": urls,
                "profile_id": profile_id or None,
                "platform": platform,
                "scheduled_at": scheduled_at,
                "target_url": target_url,
                "jitter_minutes": jitter_minutes,
                "slice_duration_min": slice_duration_min,
                "swap_out_after": swap_out_after,
                "publish_mode": publish_mode,
            },
        )
        if run_now:
            exec_res = self.run_social_calendar_task(str(created["id"]))
            return {"task": created, "execution": exec_res}
        return created

    def fanout_social_post(
        self,
        title: str,
        profile_ids: list[str],
        *,
        content_body: str = "",
        media_paths: list[str] | None = None,
        media_urls: list[str] | None = None,
        platform: str = "",
        scheduled_at: str = "",
        target_url: str = "",
        stagger_minutes: int = 15,
        jitter_minutes: int = 12,
        auto_match_platform: bool = True,
        slice_duration_min: int = 10,
        swap_out_after: bool = True,
        publish_mode: str = "auto",
    ) -> dict[str, Any]:
        urls = list(media_urls or [])
        for fp in media_paths or []:
            if str(fp or "").strip():
                staged = self.stage_social_media(str(fp).strip())
                if staged["url"] not in urls:
                    urls.append(staged["url"])
        return self._request(
            "POST",
            "/social-ops/calendar/fanout",
            json={
                "domain": "social",
                "task_type": "post",
                "title": title,
                "content_body": content_body,
                "media_urls": urls,
                "profile_ids": profile_ids,
                "platform": platform,
                "scheduled_at": scheduled_at,
                "target_url": target_url,
                "stagger_minutes": stagger_minutes,
                "jitter_minutes": jitter_minutes,
                "auto_match_platform": auto_match_platform,
                "slice_duration_min": slice_duration_min,
                "swap_out_after": swap_out_after,
                "publish_mode": publish_mode,
            },
        )

    def batch_schedule_social_posts(
        self,
        items: list[dict[str, Any]],
        *,
        profile_id: str | None = None,
        platform: str = "TikTok",
        start_at: str = "",
        interval_minutes: int = 720,
        jitter_minutes: int = 12,
        swap_out_after: bool = True,
        publish_mode: str = "auto",
    ) -> dict[str, Any]:
        normalized_items: list[dict[str, Any]] = []
        for raw in items:
            entry = dict(raw)
            urls = list(entry.get("media_urls") or [])
            for fp in entry.pop("media_paths", None) or []:
                if str(fp or "").strip():
                    staged = self.stage_social_media(str(fp).strip())
                    if staged["url"] not in urls:
                        urls.append(staged["url"])
            entry["media_urls"] = urls
            normalized_items.append(entry)
        return self._request(
            "POST",
            "/social-ops/calendar/batch",
            json={
                "items": normalized_items,
                "profile_id": profile_id or None,
                "platform": platform,
                "start_at": start_at,
                "interval_minutes": interval_minutes,
                "jitter_minutes": jitter_minutes,
                "swap_out_after": swap_out_after,
                "publish_mode": publish_mode,
            },
        )

    def list_social_calendar(
        self,
        *,
        month: str = "",
        profile_id: str = "",
        status: str = "all",
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"domain": "social", "status": status}
        if month:
            params["month"] = month
        if profile_id:
            params["profile_id"] = profile_id
        return self._request("GET", "/social-ops/calendar", params=params)

    def run_social_calendar_task(self, task_id: str) -> dict[str, Any]:
        return self._request("POST", f"/social-ops/calendar/{task_id}/run", json={})

    def delete_social_calendar_task(self, task_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/social-ops/calendar/{task_id}")

    def emergency_pause_social_calendar(self, *, profile_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"domain": "social"}
        if profile_id:
            payload["profile_id"] = profile_id
        return self._request("POST", "/social-ops/calendar/emergency-pause", json=payload)

    def resume_paused_social_calendar(self) -> dict[str, Any]:
        return self._request("POST", "/social-ops/calendar/resume-paused", json={"domain": "social"})
