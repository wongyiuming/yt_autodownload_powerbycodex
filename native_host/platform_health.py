"""Bounded, anonymous metadata checks for source and frozen Windows hosts."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

from access_policy import access_reason, stop_collection


# Use fixed public samples. Never accept a URL, credentials or a command from CI.
SAMPLES = (
    ("youtube", "video", "https://www.youtube.com/watch?v=jNQXAC9IVRw"),
    ("bilibili", "favorites", "https://www.bilibili.com/medialist/detail/ml213003412"),
    ("kugou", "playlist", "https://www.kugou.com/yy/special/single/collection_3_1556150471_784_0.html"),
    ("bilibili", "collection", "https://space.bilibili.com/2142762/lists/3662502?type=season"),
    ("kugou", "song", "https://www.kugou.com/song/#hash=FE2A4AC53981BB3FAF077CCA2461401A"),
    ("bilibili", "video", "https://www.bilibili.com/video/BV1iy411i7ab?p=1"),
)


def _probe(url: str) -> dict:
    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command.append(str(Path(__file__).with_name("host.py")))
    # A stalled endpoint must not keep the other platforms from being checked.
    proc = subprocess.run([*command, "--probe-url", url], stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=60)
    data = json.loads(proc.stderr if proc.returncode else proc.stdout)
    if not isinstance(data, dict) or type(data.get("ok")) is not bool or data["ok"] != (proc.returncode == 0):
        raise ValueError("Unexpected host response")
    return data


def _failure(error: str) -> dict:
    if reason := access_reason(error):
        return {"status": "limited", "reason": reason}
    message = error.casefold()
    if any(word in message for word in ("timeout", "timed out", "超时")):
        reason = "timeout"
    elif any(word in message for word in ("connection", "连接失败", "certificate", "getaddrinfo", "http error 5")):
        reason = "network"
    elif any(word in message for word in ("unavailable", "not found", "http error 404", "已删除")):
        reason = "sample_unavailable"
    else:
        reason = "extraction_failed"
    return {"status": "failed", "reason": reason}


def _evaluate(platform: str, kind: str, data: dict) -> dict:
    # Only allow counts and fixed codes into the report. The extractor can
    # include signed URLs, private paths or arbitrary page text in errors.
    if not data["ok"]:
        return _failure(str(data.get("error", "")))
    if data.get("platform") != platform:
        return {"status": "failed", "reason": "wrong_platform"}
    if kind == "video":
        fields = ("video_format_count", "audio_format_count")
    elif kind == "song":
        if data.get("media_available") is not True:
            return {"status": "failed", "reason": "missing_song_metadata"}
        fields = ("format_count",)
    else:
        fields = ("item_count",)
    counts = {key: data.get(key) for key in fields}
    if not all(type(value) is int and value > 0 for value in counts.values()):
        return {"status": "failed", "reason": "missing_formats" if kind in ("video", "song") else "empty_list"}
    return {"status": "ok", **counts}


def check_platforms(runtime: dict) -> dict:
    checks, paused = [], set()
    for platform, kind, url in SAMPLES:
        if platform in paused:
            result = {"status": "skipped", "reason": "previous_access_limit"}
        elif platform == "youtube" and not (runtime["node_compatible"] and runtime["ejs_available"]):
            result = {"status": "failed", "reason": "runtime_missing"}
        else:
            try:
                result = _evaluate(platform, kind, _probe(url))
            except subprocess.TimeoutExpired:
                result = {"status": "failed", "reason": "timeout"}
            except (OSError, ValueError):
                result = {"status": "failed", "reason": "host_error"}
            if result["status"] == "limited" and stop_collection(result["reason"]):
                paused.add(platform)
        checks.append({"platform": platform, "kind": kind, **result})
    return {"ok": all(item["status"] == "ok" for item in checks),
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "runtime": runtime, "checks": checks}
