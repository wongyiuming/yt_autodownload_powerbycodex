"""Recognize explicit access restrictions without storing response bodies."""

from __future__ import annotations

import re


_HTTP = re.compile(r"\bHTTP(?: Error)?[ :]+(401|403|412|429)\b", re.I)
_BILI = re.compile(r"(?:video info: |code[=: ]+)-?(352|412|401)\b", re.I)


def access_reason(error: object) -> str | None:
    """Short, safe reason codes shared by the queue and anonymous checks."""
    message = str(error).casefold().replace("’", "'")
    status = getattr(getattr(error, "response", None), "status_code", None)
    if status in (401, 403, 412, 429):
        return f"http_{status}"
    if match := _HTTP.search(message):
        return f"http_{match[1]}"
    if match := _BILI.search(message):
        return f"api_{match[1]}"
    if any(marker in message for marker in (
        "too many requests", "rate limit", "访问过于频繁", "请求过于频繁",
    )):
        return "rate_limited"
    if any(marker in message for marker in (
        "not a bot", "captcha", "confirm you're human", "验证码", "风控", "访问被拦截",
    )):
        return "verification_required"
    if any(marker in message for marker in (
        "login required", "sign in to", "please log in", "请先登录", "需要登录",
    )):
        return "login_required"
    if any(marker in message for marker in (
        "private video", "members-only", "premium members only", "not available in your country",
        "需要付费", "只返回了试听片段", "登录、会员、版权或地区限制", "直链：30020",
    )):
        return "restricted"
    return None


def stop_collection(reason: str | None) -> bool:
    """A single paid/unavailable song does not block other songs."""
    return reason is not None and reason != "restricted"
