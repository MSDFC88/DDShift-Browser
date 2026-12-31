"""Layer A proxy-routed HTTP protocol probes and safe same-host redirect transport."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import threading
import time
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from ddshift.services.core import proxy_checker
from ddshift.services.core.secret_store import decrypt

from .models_cookies import (
    _DEFAULT_UA,
    ProbeProxyError,
    ProbeResult,
    QuotaDetail,
    _facade,
    _str,
)
from .parsers import (
    _pretty_chatgpt_plan,
    extract_muse_sub_action_id,
    parse_chatgpt_wham_usage,
    parse_claude_usage,
    parse_cue_quota,
    parse_hark_billing_summary,
    parse_muse_subscription_response,
    parse_xiaodou_quota,
)


def _resolve_proxy_url(profile_row: dict[str, Any], proxy_row: dict[str, Any] | None) -> str | None:
    if profile_row.get("proxy_id"):
        if proxy_row is None:
            raise ProbeProxyError("该账号绑定的代理记录不存在，已拦截直连以防 IP 泄露")
        raw_pw = proxy_row.get("password")
        plain_pw = decrypt(raw_pw) if raw_pw else None
        return proxy_checker._proxy_url(
            str(proxy_row.get("protocol") or "http"),
            str(proxy_row.get("host") or ""),
            int(proxy_row.get("port") or 0),
            str(proxy_row.get("username") or "") or None,
            plain_pw,
        )
    return proxy_checker._system_proxy_url()


def _make_client(proxy_url: str | None, user_agent: str = "", timeout: float = 12.0) -> httpx.Client:
    ua = (user_agent or "").strip() or _DEFAULT_UA
    kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout, connect=min(8.0, timeout)),
        "follow_redirects": False,
        "trust_env": False,
        "headers": {"User-Agent": ua, "Accept": "application/json, text/plain, */*"},
    }
    if proxy_url:
        kwargs["proxy"] = proxy_url
    return httpx.Client(**kwargs)


def _safe_request(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    content: str | bytes | None = None,
    max_redirects: int = 3,
) -> httpx.Response:
    """Issue an HTTP probe request that ONLY follows same-host HTTPS redirects.

    Prevents leaking raw ``Cookie`` / ``Authorization`` headers to cross-domain
    redirect targets (e.g. external SSO or third-party hosts).
    """
    origin_host = (urlparse(url).hostname or "").lower()
    cur_url = url
    cur_method = method.upper()
    cur_content = content
    for _ in range(max_redirects + 1):
        req_kwargs: dict[str, Any] = {"headers": headers}
        if cur_content is not None and cur_method in ("POST", "PUT", "PATCH"):
            req_kwargs["content"] = cur_content
        resp = client.request(cur_method, cur_url, **req_kwargs)
        if resp.status_code not in (301, 302, 303, 307, 308):
            return resp
        loc = (resp.headers.get("location") or "").strip()
        if not loc:
            return resp
        nxt = urljoin(cur_url, loc)
        parsed = urlparse(nxt)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() != origin_host:
            return resp
        if resp.status_code in (301, 302, 303) and cur_method == "POST":
            cur_method = "GET"
            cur_content = None
        cur_url = nxt
    return resp


def _probe_hark_http(client: httpx.Client, cookie_header: str, res: ProbeResult) -> bool:
    safe_req = _facade("_safe_request", _safe_request)
    headers = {"Cookie": cookie_header, "Origin": "https://app.hark.com", "Referer": "https://app.hark.com/"}
    sess = safe_req(client, "GET", "https://app.hark.com/api/auth/get-session", headers=headers)
    if sess.status_code in (401, 403):
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    if not sess.is_success:
        return False
    txt = (sess.text or "").strip()
    if not txt or txt == "null":
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    data = sess.json()
    if not isinstance(data, dict) or (not data.get("user") and not data.get("session")):
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    res.auth_state = "authenticated"
    res.email = _str(user, ("email",)).lower()
    res.display_name = _str(user, ("name",))
    res.avatar_url = _str(user, ("image", "avatar"))
    res.probe_source = "protocol"

    bill = safe_req(client, "GET", "https://app.hark.com/api/billing/summary", headers=headers)
    if bill.status_code in (401, 403):
        res.auth_state = "logged_out"
        return True
    if bill.is_success:
        parsed = parse_hark_billing_summary(bill.json())
        if parsed is not None:
            qt, rem, detail = parsed
            res.quota_text = qt
            res.quota_remaining_percent = rem
            res.quota_used_percent = detail.plan_used_percent
            res.quota_detail = detail
            res.reset_text = detail.plan_subtext or ""
    return True


def _probe_chatgpt_http(client: httpx.Client, cookie_header: str, res: ProbeResult) -> bool:
    safe_req = _facade("_safe_request", _safe_request)
    headers = {"Cookie": cookie_header, "Origin": "https://chatgpt.com", "Referer": "https://chatgpt.com/"}
    sess = safe_req(client, "GET", "https://chatgpt.com/api/auth/session", headers=headers)
    if sess.status_code in (401, 403):
        # 403 with HTML is Cloudflare challenge -> fall back to CDP if running
        if "text/html" in (sess.headers.get("content-type") or "").lower():
            return False
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    if not sess.is_success:
        return False
    try:
        data = sess.json()
    except ValueError:
        return False
    if not isinstance(data, dict) or not data.get("accessToken"):
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True

    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    account = data.get("account") if isinstance(data.get("account"), dict) else {}
    access_token = str(data["accessToken"])
    plan_type = _str(account, ("planType", "plan_type"))
    res.auth_state = "authenticated"
    res.email = _str(user, ("email",)).lower()
    res.display_name = _str(user, ("name",))
    res.avatar_url = _str(user, ("image", "picture"))
    res.probe_source = "protocol"

    usage_headers = {
        **headers,
        "Authorization": f"Bearer {access_token}",
        "oai-app-brand": "codex",
        "x-openai-codex-pricing-chooser": "1",
    }
    usage = safe_req(client, "GET", "https://chatgpt.com/backend-api/wham/usage", headers=usage_headers)
    if usage.is_success:
        try:
            parsed = parse_chatgpt_wham_usage(usage.json(), fallback_plan_type=plan_type)
            if parsed is not None:
                qt, rem, detail = parsed
                res.quota_text = qt
                res.quota_remaining_percent = rem
                res.quota_used_percent = detail.plan_used_percent
                res.quota_detail = detail
                res.reset_text = detail.plan_subtext or ""
        except ValueError:
            pass
    elif plan_type:
        pretty = _pretty_chatgpt_plan(plan_type)
        res.quota_text = pretty
        res.quota_detail = QuotaDetail(plan_label=pretty, plan_value="在线可用")
    return True


def _probe_claude_http(client: httpx.Client, cookie_header: str, res: ProbeResult) -> bool:
    safe_req = _facade("_safe_request", _safe_request)
    headers = {"Cookie": cookie_header, "Origin": "https://claude.ai", "Referer": "https://claude.ai/"}
    orgs = safe_req(client, "GET", "https://claude.ai/api/organizations", headers=headers)
    if orgs.status_code in (401, 403):
        if "text/html" in (orgs.headers.get("content-type") or "").lower():
            return False
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    if not orgs.is_success:
        return False
    try:
        arr = orgs.json()
    except ValueError:
        return False
    if not isinstance(arr, list) or not arr:
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True

    chat_org = next((o for o in arr if isinstance(o, dict) and "chat" in (o.get("capabilities") or [])), arr[0])
    if not isinstance(chat_org, dict):
        return False
    org_id = _str(chat_org, ("uuid", "id"))
    org_name = _str(chat_org, ("name",))
    billing = _str(chat_org, ("billing_type", "rate_limit_tier"))
    plan_label = "Max" if "max" in billing.lower() else ("Pro" if "pro" in billing.lower() else ("Team" if "team" in billing.lower() else "Claude"))
    res.auth_state = "authenticated"
    if "@" in org_name:
        res.email = org_name.split("'s")[0].strip().lower()
    res.display_name = org_name
    res.probe_source = "protocol"

    if org_id:
        usage = safe_req(client, "GET", f"https://claude.ai/api/organizations/{org_id}/usage", headers=headers)
        if usage.is_success:
            try:
                parsed = parse_claude_usage(usage.json(), plan_label=plan_label)
                if parsed is not None:
                    qt, rem, detail = parsed
                    res.quota_text = qt
                    res.quota_remaining_percent = rem
                    res.quota_used_percent = detail.plan_used_percent
                    res.quota_detail = detail
                    res.reset_text = detail.plan_subtext or ""
            except ValueError:
                pass
    return True


_MUSE_DEFAULT_SUB_ACTION_ID = "40c985ea28ddf1a46e03882544f090568fddef8571"
_MUSE_SUB_ACTION_CACHE: dict[str, str] = {"id": _MUSE_DEFAULT_SUB_ACTION_ID}
_MUSE_DISCOVERY_LOCK = threading.Lock()


def _muse_base_headers(cookie_header: str, *, referer: str = "https://muse.ai/") -> dict[str, str]:
    hdrs = {
        "Origin": "https://muse.ai",
        "Referer": referer,
        "Accept": "application/json",
        "sec-fetch-site": "same-origin",
        "sec-fetch-mode": "cors",
        "sec-fetch-dest": "empty",
    }
    if cookie_header:
        hdrs["Cookie"] = cookie_header
    return hdrs


def _discover_muse_sub_action_id(client: httpx.Client, cookie_header: str) -> str | None:
    safe_req = _facade("_safe_request", _safe_request)
    headers = _muse_base_headers(cookie_header, referer="https://muse.ai/subscriptions")
    static_headers = _muse_base_headers("", referer="https://muse.ai/subscriptions")
    script_paths: list[str] = []
    seen_paths: set[str] = set()
    for page_path in ("/subscriptions", "/"):
        try:
            page_resp = safe_req(client, "GET", f"https://muse.ai{page_path}", headers=headers)
        except Exception:  # noqa: BLE001
            continue
        if not page_resp.is_success:
            continue
        for m in re.finditer(r'(/_next/static/[^"\'\s]+\.js)', page_resp.text or ""):
            p = m.group(1)
            if p not in seen_paths:
                seen_paths.add(p)
                script_paths.append(p)
            if len(script_paths) >= 300:
                break
        if len(script_paths) >= 300:
            break

    if not script_paths:
        return None

    # Prioritize immutable chunk bundles where Next.js Server Action references live
    script_paths.sort(key=lambda p: (0 if "/chunks/" in p else 1))
    stop = threading.Event()
    deadline = time.monotonic() + 18.0

    def _scan(path: str) -> str | None:
        if stop.is_set() or time.monotonic() >= deadline:
            return None
        try:
            sr = safe_req(client, "GET", f"https://muse.ai{path}", headers=static_headers)
            if sr.is_success:
                aid = extract_muse_sub_action_id(sr.text)
                if aid:
                    stop.set()
                    return aid
        except Exception:  # noqa: BLE001
            return None
        return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_scan, path) for path in script_paths]
        for fut in as_completed(futs):
            try:
                found = fut.result()
            except Exception:  # noqa: BLE001
                continue
            if found:
                stop.set()
                return found
    return None


def _post_muse_sub_action(
    client: httpx.Client, cookie_header: str, action_id: str
) -> tuple[int, tuple[str, int | None, QuotaDetail] | None]:
    safe_req = _facade("_safe_request", _safe_request)
    headers = {
        **_muse_base_headers(cookie_header, referer="https://muse.ai/subscriptions"),
        "Accept": "text/x-component",
        "Content-Type": "text/plain;charset=UTF-8",
        "Next-Action": action_id,
    }
    act_resp = safe_req(
        client,
        "POST",
        "https://muse.ai/subscriptions",
        headers=headers,
        content='[{"includeAgreement":true}]',
    )
    if not act_resp.is_success:
        return act_resp.status_code, None
    return act_resp.status_code, parse_muse_subscription_response(act_resp.text)


def _probe_muse_http(client: httpx.Client, cookie_header: str, res: ProbeResult) -> bool:
    safe_req = _facade("_safe_request", _safe_request)
    # Step 1: Official lightweight session check
    chk_headers = {**_muse_base_headers(cookie_header), "Content-Type": "application/json"}
    chk = safe_req(client, "POST", "https://muse.ai/api/auth/check", headers=chk_headers, content="{}")
    if chk.status_code == 401:
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    if chk.status_code == 403:
        ctype = (chk.headers.get("content-type") or "").lower()
        body_low = (chk.text or "").lstrip()[:120].lower()
        if "text/html" in ctype or body_low.startswith(("<!doctype", "<html")):
            return False
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    if not chk.is_success:
        return False
    try:
        chk_json = chk.json()
    except ValueError:
        return False
    if not isinstance(chk_json, dict):
        return False
    if chk_json.get("ok") is False:
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True

    res.auth_state = "authenticated"
    res.probe_source = "protocol"

    # Step 2: Fetch subscription & usage quota via Next.js Server Action (fast cached ID + single-flight discovery)
    action_id = _MUSE_SUB_ACTION_CACHE.get("id") or _MUSE_DEFAULT_SUB_ACTION_ID
    status_code, parsed = _post_muse_sub_action(client, cookie_header, action_id)
    if parsed is None and status_code not in (401, 403):
        with _MUSE_DISCOVERY_LOCK:
            cached_now = _MUSE_SUB_ACTION_CACHE.get("id") or _MUSE_DEFAULT_SUB_ACTION_ID
            if cached_now != action_id:
                fresh_id = cached_now
            else:
                fresh_id = _facade("_discover_muse_sub_action_id", _discover_muse_sub_action_id)(client, cookie_header)
                if fresh_id:
                    _MUSE_SUB_ACTION_CACHE["id"] = fresh_id
        if fresh_id and fresh_id != action_id:
            status_code, parsed = _post_muse_sub_action(client, cookie_header, fresh_id)

    if status_code == 401:
        res.auth_state = "logged_out"
        return True
    if parsed is not None:
        qt, rem, detail = parsed
        res.auth_state = "authenticated"
        res.quota_text = qt
        res.quota_remaining_percent = rem
        res.quota_used_percent = detail.plan_used_percent
        res.quota_detail = detail
        res.reset_text = detail.plan_subtext or ""
        res.probe_source = "protocol"
    return True


def _probe_xiaodou_http(client: httpx.Client, cookie_header: str, res: ProbeResult) -> bool:
    safe_req = _facade("_safe_request", _safe_request)
    headers = {"Cookie": cookie_header, "Origin": "https://www.doubao.com", "Referer": "https://www.doubao.com/"}
    resp = safe_req(
        client,
        "GET",
        "https://www.doubao.com/alice/commerce/sale/subscription/quota/summary/?aid=497858",
        headers=headers,
    )
    if resp.status_code in (401, 403):
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    if not resp.is_success:
        return False
    try:
        data = resp.json()
    except ValueError:
        return False
    if isinstance(data, dict) and data.get("code") in (10001, 10002, 401):
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    parsed = parse_xiaodou_quota(data)
    if parsed is not None:
        qt, rem, detail = parsed
        res.auth_state = "authenticated"
        res.quota_text = qt
        res.quota_remaining_percent = rem
        res.quota_used_percent = detail.plan_used_percent
        res.quota_detail = detail
        res.reset_text = detail.plan_subtext or ""
        res.probe_source = "protocol"
        return True
    return False


def _probe_cue_http(client: httpx.Client, cookie_header: str, res: ProbeResult) -> bool:
    safe_req = _facade("_safe_request", _safe_request)
    headers = {
        "Cookie": cookie_header,
        "Origin": "https://cue.im",
        "Referer": "https://cue.im/",
        "Content-Type": "application/json",
    }
    resp = safe_req(client, "POST", "https://api.manus.im/api/user/getUserInfo", headers=headers, content="{}")
    if resp.status_code in (401, 403):
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    if not resp.is_success:
        return False
    try:
        user_val = resp.json()
    except ValueError:
        return False
    if not isinstance(user_val, dict):
        return False
    user_info = user_val.get("user") if isinstance(user_val.get("user"), dict) else user_val
    email = _str(user_info, ("email",)).lower()
    if not email and not _str(user_info, ("uid", "id", "name")):
        res.auth_state = "logged_out"
        res.probe_source = "protocol"
        return True
    res.auth_state = "authenticated"
    res.email = email
    res.display_name = _str(user_info, ("name", "displayName", "display_name"))
    res.probe_source = "protocol"

    cred_resp = safe_req(client, "POST", "https://api.manus.im/api/user/getCredits", headers=headers, content="{}")
    credits_val = None
    if cred_resp.is_success:
        try:
            credits_val = cred_resp.json()
        except ValueError:
            credits_val = None
    parsed = parse_cue_quota(user_info, credits_val if isinstance(credits_val, dict) else None)
    if parsed is not None:
        qt, rem, detail = parsed
        res.quota_text = qt
        res.quota_remaining_percent = rem
        res.quota_used_percent = detail.plan_used_percent
        res.quota_detail = detail
        res.reset_text = detail.plan_subtext or ""
    return True
