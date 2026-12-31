"""Pure quota response parsers for Muse, Hark, ChatGPT, Claude, Cue/Manus, and Xiaodou/Doubao."""

from __future__ import annotations

import json
import re
import time
from typing import Any

from .models_cookies import (
    QuotaDetail,
    _clamp_pct,
    _num,
    _str,
    format_reset_epoch,
    format_reset_iso,
)


def map_muse_subscription_value(node: Any) -> tuple[str, int | None, QuotaDetail] | None:
    if not isinstance(node, dict):
        return None
    sub = node.get("subscription") if isinstance(node.get("subscription"), dict) and isinstance(node["subscription"].get("usage"), dict) else node
    usage = sub.get("usage") if isinstance(sub, dict) else None
    if not isinstance(usage, dict):
        return None
    if not any(k in usage for k in ("state", "percentUsed", "percent_used", "quotaStatus", "quota_status")):
        return None

    sub_type = _str(sub, ("subscriptionType", "subscription_type")).upper()
    tier_name = ""
    if isinstance(sub.get("tier"), dict):
        tier_name = _str(sub["tier"], ("name",))
    plan_label = (
        _str(sub, ("usageRowLabel", "usage_row_label"))
        or tier_name
        or {"PAID": "订阅版", "COMPLIMENTARY": "赠送版", "FREE": "免费版"}.get(sub_type, "基础额度")
    )

    state_str = _str(usage, ("state",)).upper()
    q_status = _str(usage, ("quotaStatus", "quota_status")).upper()
    raw_pct = _num(usage, ("percentUsed", "percent_used"))

    plan_used_percent: int | None = None
    if state_str != "UNLIMITED":
        if raw_pct is not None:
            plan_used_percent = _clamp_pct(raw_pct)
        elif q_status == "DEPLETED":
            plan_used_percent = 100

    raw_val = _str(sub, ("usageRowValueLabel", "usage_row_value_label"))
    if raw_val:
        plan_value = raw_val
    elif state_str == "UNLIMITED":
        plan_value = "无限额度"
    elif plan_used_percent is not None:
        plan_value = f"已用 {plan_used_percent}%"
    elif q_status == "DEPLETED":
        plan_value = "已用尽"
    elif q_status == "LOW":
        plan_value = "额度偏低"
    else:
        plan_value = "额度充足"

    plan_subtext = _str(sub, ("statusSubtitle", "status_subtitle", "usageRowFooter", "usage_row_footer")) or None
    if not plan_subtext:
        resets_at = _num(usage, ("resetsAt", "resets_at"))
        if resets_at is not None:
            plan_subtext = format_reset_epoch(resets_at)

    topup_val = _str(sub, ("topupRowValueLabel", "topup_row_value_label"))
    topup_bal = _num(sub, ("topupBalance", "topup_balance"))
    topup_tot = _num(sub, ("topupTotal", "topup_total"))

    extra_label: str | None = None
    extra_value: str | None = None
    extra_subtext: str | None = None
    extra_used_percent: int | None = None
    if topup_val or (topup_tot is not None and topup_tot > 0):
        extra_label = _str(sub, ("topupRowLabel", "topup_row_label")) or "额外额度"
        if topup_tot is not None and topup_tot > 0 and topup_bal is not None:
            extra_used_percent = _clamp_pct(((topup_tot - topup_bal) / topup_tot) * 100.0)
        extra_value = topup_val or (f"已用 {extra_used_percent}%" if extra_used_percent is not None else None)
        extra_subtext = "从不过期"

    rem_pct = (100 - plan_used_percent) if plan_used_percent is not None else None
    detail = QuotaDetail(
        plan_label=plan_label,
        plan_value=plan_value,
        plan_subtext=plan_subtext,
        plan_used_percent=plan_used_percent,
        extra_label=extra_label,
        extra_value=extra_value,
        extra_subtext=extra_subtext,
        extra_used_percent=extra_used_percent,
    )
    return plan_value, rem_pct, detail


def _find_muse_sub_recursive(val: Any, depth: int = 0) -> tuple[str, int | None, QuotaDetail] | None:
    if depth > 4:
        return None
    direct = map_muse_subscription_value(val)
    if direct is not None:
        return direct
    if isinstance(val, dict):
        for child in val.values():
            found = _find_muse_sub_recursive(child, depth + 1)
            if found is not None:
                return found
    elif isinstance(val, list):
        for child in val:
            found = _find_muse_sub_recursive(child, depth + 1)
            if found is not None:
                return found
    return None


def parse_muse_subscription_response(body: str) -> tuple[str, int | None, QuotaDetail] | None:
    """Parse Muse Next.js RSC/JSON subscription response payload."""
    for line in (body or "").splitlines():
        trimmed = line.strip()
        if not trimmed:
            continue
        start_obj = trimmed.find("{")
        start_arr = trimmed.find("[")
        candidates = [i for i in (start_obj, start_arr) if i >= 0]
        if not candidates:
            continue
        start = min(candidates)
        try:
            parsed = json.loads(trimmed[start:])
        except ValueError:
            continue
        found = _find_muse_sub_recursive(parsed, 0)
        if found is not None:
            return found
    return None


def extract_muse_sub_action_id(js_text: str) -> str | None:
    idx = (js_text or "").find("fetchSubscriptionAction")
    if idx < 0:
        return None
    window = js_text[max(0, idx - 240) : idx]
    ref_idx = window.rfind("createServerReference")
    segment = window[ref_idx:] if ref_idx >= 0 else window
    matches = re.findall(r'["\']([0-9a-fA-F]{32,64})["\']', segment)
    return matches[-1] if matches else None


def parse_hark_billing_summary(node: Any) -> tuple[str, int | None, QuotaDetail] | None:
    """Parse Hark ``/api/billing/summary`` daily & monthly token meters."""
    if not isinstance(node, dict):
        return None
    meters_root = node.get("meters")
    meters = None
    if isinstance(meters_root, dict):
        meters = meters_root.get("harkTokens") if isinstance(meters_root.get("harkTokens"), dict) else meters_root
    elif isinstance(node.get("harkTokens"), dict):
        meters = node["harkTokens"]
    elif "dailyLimit" in node or "poolLimit" in node:
        meters = node

    if isinstance(meters, dict):
        daily_limit = _num(meters, ("dailyLimit",))
        daily_used = _num(meters, ("dailyUsed",))
        pool_limit = _num(meters, ("poolLimit",))
        pool_used = _num(meters, ("poolUsed",))
        has_daily = daily_limit is not None and daily_limit > 0 and daily_used is not None
        has_monthly = pool_limit is not None and pool_limit > 0 and pool_used is not None
        if has_daily or has_monthly:
            raw_plan = ""
            if isinstance(node.get("plan"), dict):
                raw_plan = _str(node["plan"], ("name",))
            if not raw_plan:
                raw_plan = _str(node, ("planName", "plan"))
            short_plan = re.sub(r"^hark\s+", "", raw_plan, flags=re.I).strip()

            daily_pct = _clamp_pct((daily_used / daily_limit) * 100.0) if has_daily and daily_limit and daily_used is not None else None
            monthly_pct = _clamp_pct((pool_used / pool_limit) * 100.0) if has_monthly and pool_limit and pool_used is not None else None

            if daily_pct is not None:
                plan_label = f"{short_plan} · 每日" if short_plan else "每日上限"
                plan_value = f"已用 {daily_pct}%"
                detail = QuotaDetail(
                    plan_label=plan_label,
                    plan_value=plan_value,
                    plan_subtext=format_reset_iso(_str(meters, ("dailyResetsAt",))),
                    plan_used_percent=daily_pct,
                    extra_label="每月上限" if monthly_pct is not None else None,
                    extra_value=f"已用 {monthly_pct}%" if monthly_pct is not None else None,
                    extra_subtext=format_reset_iso(_str(meters, ("poolResetsAt",))) if monthly_pct is not None else None,
                    extra_used_percent=monthly_pct,
                )
                return plan_value, 100 - daily_pct, detail

            if monthly_pct is not None:
                plan_label = f"{short_plan} · 每月" if short_plan else "每月上限"
                plan_value = f"已用 {monthly_pct}%"
                detail = QuotaDetail(
                    plan_label=plan_label,
                    plan_value=plan_value,
                    plan_subtext=format_reset_iso(_str(meters, ("poolResetsAt",))),
                    plan_used_percent=monthly_pct,
                )
                return plan_value, 100 - monthly_pct, detail

    u = None
    for key in ("usage", "billing", "credits", "subscription"):
        if isinstance(node.get(key), dict):
            u = node[key]
            break
    if u is None:
        u = node
    rem = _num(u, ("remaining", "remaining_credits", "remainingCredits", "credits_remaining", "creditsRemaining", "balance", "creditBalance", "left"))
    tot = _num(u, ("total", "limit", "total_credits", "totalCredits", "max", "allowance"))
    used = _num(u, ("used", "used_credits", "usedCredits", "consumed"))
    if rem is None and used is None:
        return None

    plan_name = (
        _str(u, ("plan_name", "planName", "plan", "name"))
        or _str(node, ("plan_name", "planName", "plan", "tier"))
        or "Hark 额度"
    )
    used_pct: int | None = None
    rem_pct: int | None = None
    if tot is not None and tot > 0:
        actual_used = used if used is not None else max(0.0, tot - (rem or 0.0))
        used_pct = _clamp_pct((actual_used / tot) * 100.0)
        rem_pct = 100 - used_pct
        plan_val = f"已用 {used_pct}%"
    elif rem is not None:
        plan_val = f"余 {int(round(rem))}"
    else:
        plan_val = plan_name

    detail = QuotaDetail(
        plan_label=plan_name,
        plan_value=plan_val,
        plan_subtext=format_reset_iso(_str(u, ("resets_at", "resetsAt"))),
        plan_used_percent=used_pct,
    )
    return plan_val, rem_pct, detail


def _pretty_chatgpt_plan(plan_raw: str) -> str:
    low = (plan_raw or "").strip().lower()
    mapping = {
        "free": "Free",
        "plus": "Plus",
        "pro": "Pro",
        "team": "Team",
        "enterprise": "Enterprise",
        "edu": "Edu",
        "go": "Go",
        "self_serve_business_prolite": "Team",
        "self_serve_business_usage_based": "Team",
    }
    return mapping.get(low, plan_raw.strip().capitalize() if plan_raw.strip() else "")


def _chatgpt_window_label(secs: float | None, is_secondary: bool = False) -> tuple[str, str]:
    if secs is not None and secs > 0:
        hours = round(secs / 3600.0)
        if hours >= 144:
            days = max(1, round(hours / 24.0))
            return (f"{days}天限额" if days != 7 else "周限额"), ("周" if days == 7 else f"{days}天")
        if hours >= 24:
            days = max(1, round(hours / 24.0))
            return f"{days}天限额", f"{days}天"
        return f"{max(1, hours)}小时限额", f"{max(1, hours)}h"
    return ("周限额", "周") if is_secondary else ("5小时限额", "5h")


def parse_chatgpt_wham_usage(
    val: Any, fallback_plan_type: str | None = None
) -> tuple[str, int | None, QuotaDetail] | None:
    """Parse ChatGPT ``/backend-api/wham/usage`` 5-hour/weekly windows & credits."""
    if not isinstance(val, dict):
        return None
    plan_raw = _str(val, ("plan_type", "planType")) or (fallback_plan_type or "")
    plan_pretty = _pretty_chatgpt_plan(plan_raw)

    rl = val.get("rate_limit") if isinstance(val.get("rate_limit"), dict) else {}
    primary = rl.get("primary_window") if isinstance(rl.get("primary_window"), dict) else None
    secondary = rl.get("secondary_window") if isinstance(rl.get("secondary_window"), dict) else None

    credits = val.get("credits") if isinstance(val.get("credits"), dict) else {}
    unlimited = bool(credits.get("unlimited"))
    has_credits = bool(credits.get("has_credits"))
    raw_bal = _num(credits, ("balance",))
    credits_note = (
        "无限 Credits"
        if unlimited
        else (f"Credits 余 {raw_bal:g}" if raw_bal is not None and raw_bal > 0 else ("有 Credits" if has_credits else None))
    )

    def _extract_win(w: dict[str, Any] | None) -> tuple[int, float | None, str | None] | None:
        if not isinstance(w, dict):
            return None
        used = _num(w, ("used_percent", "usedPercent"))
        if used is None:
            return None
        secs = _num(w, ("limit_window_seconds", "limitWindowSeconds"))
        reset_at = _num(w, ("reset_at", "resetAt"))
        reset_after = _num(w, ("reset_after_seconds", "resetAfterSeconds"))
        if reset_at is not None and reset_at > 0:
            reset_str = format_reset_epoch(reset_at)
        elif reset_after is not None and reset_after > 0:
            reset_str = format_reset_epoch(time.time() + reset_after)
        else:
            reset_str = None
        return _clamp_pct(used), secs, reset_str

    p_win = _extract_win(primary)
    s_win = _extract_win(secondary)

    if p_win is not None:
        p_used, p_secs, p_reset = p_win
        p_label_base, p_short = _chatgpt_window_label(p_secs, False)
        plan_label = f"{plan_pretty} · {p_label_base}" if plan_pretty else p_label_base
        plan_value = "已限额 (100%)" if p_used >= 100 else f"已用 {p_used}%"

        extra_label: str | None = None
        extra_value: str | None = None
        extra_subtext: str | None = None
        extra_used_percent: int | None = None
        max_used = p_used

        if s_win is not None:
            s_used, s_secs, s_reset = s_win
            s_label_base, _ = _chatgpt_window_label(s_secs, True)
            max_used = max(max_used, s_used)
            extra_label = s_label_base
            extra_value = f"已用 {s_used}%"
            extra_subtext = f"{s_reset} · {credits_note}" if (s_reset and credits_note) else (s_reset or credits_note)
            extra_used_percent = s_used
        elif credits_note:
            extra_label = "Credits"
            extra_value = credits_note
            extra_used_percent = 0

        summary_parts = [p for p in (plan_pretty,) if p]
        summary_parts.append("已限额" if max_used >= 100 else f"{p_short} {p_used}%")
        rem_pct = 0 if (max_used >= 100 and not unlimited and not has_credits) else (100 - max_used)
        detail = QuotaDetail(
            plan_label=plan_label,
            plan_value=plan_value,
            plan_subtext=p_reset,
            plan_used_percent=p_used,
            extra_label=extra_label,
            extra_value=extra_value,
            extra_subtext=extra_subtext,
            extra_used_percent=extra_used_percent,
        )
        return " · ".join(summary_parts), rem_pct, detail

    if s_win is not None:
        s_used, s_secs, s_reset = s_win
        s_label_base, s_short = _chatgpt_window_label(s_secs, True)
        plan_label = f"{plan_pretty} · {s_label_base}" if plan_pretty else s_label_base
        plan_value = "已限额 (100%)" if s_used >= 100 else f"已用 {s_used}%"
        detail = QuotaDetail(
            plan_label=plan_label,
            plan_value=plan_value,
            plan_subtext=s_reset,
            plan_used_percent=s_used,
            extra_label="Credits" if credits_note else None,
            extra_value=credits_note,
            extra_used_percent=0 if credits_note else None,
        )
        summary = f"{plan_pretty} · {s_short} {s_used}%" if plan_pretty else f"{s_short} {s_used}%"
        return summary, 100 - s_used, detail

    if plan_pretty or credits_note:
        label = plan_pretty or "ChatGPT"
        val_txt = credits_note or f"{label} 在线"
        detail = QuotaDetail(plan_label=label, plan_value=val_txt)
        return val_txt, None, detail
    return None


def parse_claude_usage(
    usage_data: Any,
    *,
    plan_label: str = "Claude",
) -> tuple[str, int | None, QuotaDetail] | None:
    """Parse Claude ``/api/organizations/{org_id}/usage`` 5-hour & 7-day utilization."""
    if not isinstance(usage_data, dict):
        return None
    five_h = usage_data.get("five_hour") if isinstance(usage_data.get("five_hour"), dict) else None
    seven_d = usage_data.get("seven_day") if isinstance(usage_data.get("seven_day"), dict) else None

    fh_util = _num(five_h, ("utilization", "used_percent")) if five_h else None
    sd_util = _num(seven_d, ("utilization", "used_percent")) if seven_d else None

    if fh_util is None and sd_util is None:
        return None

    fh_pct = _clamp_pct(fh_util) if fh_util is not None else None
    sd_pct = _clamp_pct(sd_util) if sd_util is not None else None

    if fh_pct is not None:
        max_used = max(fh_pct, sd_pct or 0)
        plan_value = "已限额 (100%)" if fh_pct >= 100 else f"已用 {fh_pct}%"
        detail = QuotaDetail(
            plan_label=f"{plan_label} · 5小时限额",
            plan_value=plan_value,
            plan_subtext=format_reset_iso(_str(five_h or {}, ("resets_at",))),
            plan_used_percent=fh_pct,
            extra_label="7天限额" if sd_pct is not None else None,
            extra_value=f"已用 {sd_pct}%" if sd_pct is not None else None,
            extra_subtext=format_reset_iso(_str(seven_d or {}, ("resets_at",))) if sd_pct is not None else None,
            extra_used_percent=sd_pct,
        )
        return plan_value, 100 - max_used, detail

    assert sd_pct is not None
    plan_value = f"已用 {sd_pct}%"
    detail = QuotaDetail(
        plan_label=f"{plan_label} · 7天限额",
        plan_value=plan_value,
        plan_subtext=format_reset_iso(_str(seven_d or {}, ("resets_at",))),
        plan_used_percent=sd_pct,
    )
    return plan_value, 100 - sd_pct, detail


def parse_cue_quota(
    user_info: dict[str, Any] | None,
    credits: dict[str, Any] | None,
    free_quota: dict[str, Any] | None = None,
) -> tuple[str, int | None, QuotaDetail] | None:
    """Parse Cue · Manus credit & daily refresh quota."""
    if not isinstance(credits, dict):
        if isinstance(free_quota, dict):
            left = _num(free_quota, ("leftQuota", "left_quota"))
            if left is not None:
                left_i = max(0, int(round(left)))
                used_pct = 100 if left_i <= 0 else None
                plan_val = "已用尽（剩余 0）" if left_i <= 0 else f"余 {left_i} 积分"
                detail = QuotaDetail(
                    plan_label="免费额度",
                    plan_value=plan_val,
                    plan_subtext=f"剩余 {left_i}",
                    plan_used_percent=used_pct,
                )
                return plan_val, (0 if left_i <= 0 else None), detail
        return None

    total = _num(credits, ("totalCredits", "total_credits"))
    refresh = _num(credits, ("refreshCredits", "refresh_credits"))
    max_refresh = _num(credits, ("maxRefreshCredits", "max_refresh_credits"))
    periodic = _num(credits, ("periodicCredits", "periodic_credits", "proMonthlyCredits", "pro_monthly_credits"))
    free = _num(credits, ("freeCredits", "free_credits"))
    addon = _num(credits, ("addonCredits", "addon_credits", "eventCredits", "event_credits", "giftCardCredits", "gift_card_credits"))
    refresh_interval = _str(credits, ("refreshInterval", "refresh_interval"))
    membership = _str(user_info or {}, ("membershipVersion", "membership_version"))

    cap_daily = max(0.0, max_refresh or 0.0)
    if cap_daily > 0:
        rem_daily = max(0.0, refresh or 0.0)
        used_pct = _clamp_pct((max(0.0, cap_daily - rem_daily) / cap_daily) * 100.0)
        rem_i = int(round(rem_daily))
        cap_i = int(round(cap_daily))
        plan_label = "每日积分" if refresh_interval == "daily" else (f"{membership.upper()} 积分" if membership else "周期积分")
        extra_pool = max(0.0, total - rem_daily) if total is not None else max(0.0, (free or 0.0) + (periodic or 0.0) + (addon or 0.0))
        extra_i = int(round(extra_pool))
        plan_value = "已用尽（剩余 0）" if rem_i <= 0 else f"已用 {used_pct}% · 余 {rem_i}"
        detail = QuotaDetail(
            plan_label=plan_label,
            plan_value=plan_value,
            plan_subtext=f"余 {rem_i}/{cap_i} 积分",
            plan_used_percent=used_pct,
            extra_label="额外积分" if extra_i > 0 else None,
            extra_value=f"余 {extra_i}" if extra_i > 0 else None,
            extra_subtext=f"总可用 {int(round(total))} 积分" if total is not None else None,
        )
        return plan_value, 100 - used_pct, detail

    if all(x is None for x in (total, free, periodic, addon)):
        return None
    rem_total = max(0.0, total if total is not None else ((free or 0.0) + (periodic or 0.0) + (addon or 0.0)))
    rem_i = int(round(rem_total))
    plan_label = f"{membership.upper()} 积分" if membership else "可用积分"
    used_pct = 100 if rem_i <= 0 else None
    rem_pct = 0 if rem_i <= 0 else None
    plan_val = "已用尽（剩余 0）" if rem_i <= 0 else f"余 {rem_i} 积分"
    detail = QuotaDetail(
        plan_label=plan_label,
        plan_value=plan_val,
        plan_subtext=f"剩余 {rem_i} 积分",
        plan_used_percent=used_pct,
    )
    return plan_val, rem_pct, detail


def parse_xiaodou_quota(val: Any) -> tuple[str, int | None, QuotaDetail] | None:
    """Parse Doubao / Xiaodou ``/alice/commerce/sale/subscription/quota/summary/``."""
    if not isinstance(val, dict):
        return None
    data = val.get("data") if isinstance(val.get("data"), dict) else val
    if not isinstance(data, dict):
        return None
    cur_sub = data.get("current_subscription") if isinstance(data.get("current_subscription"), dict) else {}
    plan_label = _str(cur_sub, ("plan_name", "subscription_name", "name")) or "豆包额度"

    usage_arr = data.get("quota_blance_usage") or data.get("quota_balance_usage")
    win_sec = data.get("window_limit_section") if isinstance(data.get("window_limit_section"), dict) else {}
    inc_sec = data.get("incentive_quota_section") if isinstance(data.get("incentive_quota_section"), dict) else {}

    used_sum = 0.0
    total_sum = 0.0
    if isinstance(usage_arr, list):
        for item in usage_arr:
            if not isinstance(item, dict):
                continue
            u = _num(item, ("used", "used_quota", "consumed")) or 0.0
            t = _num(item, ("total", "total_quota", "limit")) or 0.0
            r = _num(item, ("remaining", "left"))
            if t <= 0 and r is not None:
                t = u + r
            used_sum += max(0.0, u)
            total_sum += max(0.0, t)

    window_exhausted = bool(win_sec.get("usage_exhausted"))
    incentive_exhausted = bool(inc_sec.get("usage_exhausted")) if inc_sec else False

    used_pct: int | None = None
    if total_sum > 0:
        used_pct = _clamp_pct((used_sum / total_sum) * 100.0)
    elif window_exhausted:
        used_pct = 100

    if used_pct is None and not cur_sub and not win_sec:
        return None

    plan_value = "已限额" if (window_exhausted or used_pct == 100) else (f"已用 {used_pct}%" if used_pct is not None else "可用")
    rem_pct = (100 - used_pct) if used_pct is not None else None
    reset_ts = _num(win_sec, ("reset_at", "next_reset_time", "resets_at"))
    detail = QuotaDetail(
        plan_label=plan_label,
        plan_value=plan_value,
        plan_subtext=format_reset_epoch(reset_ts),
        plan_used_percent=used_pct,
        extra_label="激励额度" if inc_sec else None,
        extra_value=("已用尽" if incentive_exhausted else "可用") if inc_sec else None,
        extra_used_percent=(100 if incentive_exhausted else 0) if inc_sec else None,
    )
    return plan_value, rem_pct, detail
