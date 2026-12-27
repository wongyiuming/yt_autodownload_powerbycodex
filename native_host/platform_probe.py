"""Read-only, credential-free diagnostics for every supported platform."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import yt_dlp

from bilibili_runtime import configure_lists
from platform_urls import classify_source
from youtube_runtime import youtube_options


def _usable_formats(info: dict) -> list[dict]:
    # Storyboards and thumbnails can survive even when the video is gated.
    return [fmt for fmt in info.get("formats") or []
            if isinstance(fmt, dict) and fmt.get("url") and not fmt.get("has_drm")
            and fmt.get("protocol") != "mhtml" and fmt.get("ext") != "mhtml"
            and any(fmt.get(key) not in (None, "", "none") for key in ("vcodec", "acodec"))]


def probe_source(raw_url: str, node_path: str | None) -> dict:
    source = classify_source(raw_url)
    if source.platform == "kugou":
        from kugou import KugouClient
        with KugouClient() as client:
            collection = client.resolve_collection(source.url)
            result = {"platform": "kugou", "backend": "httpx", "id": collection.id,
                      "title": collection.title, "item_count": len(collection.tracks)}
            if source.kind == "song":
                media = client.resolve_track(collection.tracks[0])
                result.update({"media_available": True, "format_count": 1, "title": media.title})
            return result

    # No host.log writes or remote component downloads during a public check.
    logger = logging.Logger("public-probe")
    logger.addHandler(logging.NullHandler())
    options = {
        "quiet": True, "no_warnings": False, "skip_download": True,
        "noplaylist": source.kind == "video" and source.platform == "youtube",
        "logger": logger, "socket_timeout": 15, "check_formats": False,
        "extractor_retries": 0, "retries": 0, "cachedir": False,
        "no_plugins": True,
    }
    if source.kind != "video":
        options["extract_flat"] = "in_playlist"
    if source.platform == "youtube":
        options.update(youtube_options(node_path, Path(os.devnull)))
        options.pop("remote_components", None)
    with yt_dlp.YoutubeDL(options) as ydl:
        if source.platform == "bilibili":
            configure_lists(ydl)
        info = ydl.extract_info(source.url, download=False)
    if not isinstance(info, dict):
        raise RuntimeError("平台未返回有效的来源信息")
    formats = _usable_formats(info)
    result = {"platform": source.platform, "backend": "yt-dlp", "id": info.get("id"),
              "title": info.get("title"), "format_count": len(formats),
              "video_format_count": sum(f.get("vcodec") not in (None, "", "none") for f in formats),
              "audio_format_count": sum(f.get("acodec") not in (None, "", "none") for f in formats)}
    if "entries" in info:
        result["item_count"] = sum(1 for entry in info["entries"] or []
                                   if isinstance(entry, dict) and (entry.get("id") or entry.get("url")))
    return result
