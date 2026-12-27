"""Offline contracts for the public monitor and the pinned Bilibili extractors."""

import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import yt_dlp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "native_host"))

from access_policy import access_reason
from bilibili_runtime import configure_lists
import platform_health as health
from platform_probe import probe_source
from platform_urls import classify_source


RUNTIME = {"node_compatible": True, "ejs_available": True}


def success(url):
    return {"ok": True, "platform": classify_source(url).platform, "item_count": 2,
            "format_count": 1, "video_format_count": 1, "audio_format_count": 1,
            "media_available": True, "title": "SECRET", "url": "https://local/?token=SECRET"}


class HealthTests(unittest.TestCase):
    def test_samples_match_both_platform_and_kind_and_drop_private_fields(self):
        for platform, kind, url in health.SAMPLES:
            source = classify_source(url)
            self.assertEqual((source.platform, source.kind), (platform, kind))
        with patch.object(health, "_probe", side_effect=success):
            report = health.check_platforms(RUNTIME)
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["checks"]), 6)
        self.assertNotIn("SECRET", json.dumps(report))

    def test_limit_stops_only_that_platform_and_report_has_no_upstream_text(self):
        def limited(url):
            if "bilibili" in url:
                return {"ok": False, "error": "HTTP Error 412: https://site/?token=SECRET"}
            return success(url)
        with patch.object(health, "_probe", side_effect=limited) as probe:
            report = health.check_platforms(RUNTIME)
        self.assertFalse(report["ok"])
        bili = [item for item in report["checks"] if item["platform"] == "bilibili"]
        self.assertEqual([item["status"] for item in bili], ["limited", "skipped", "skipped"])
        self.assertEqual(bili[0]["reason"], "http_412")
        self.assertEqual(probe.call_count, 4)
        self.assertNotIn("SECRET", json.dumps(report))

    def test_timeout_and_invalid_host_output_do_not_mask_other_checks(self):
        responses = [subprocess.TimeoutExpired("probe", 60), ValueError("SECRET")]
        responses.extend(success(url) for _, _, url in health.SAMPLES[2:])
        with patch.object(health, "_probe", side_effect=responses):
            report = health.check_platforms(RUNTIME)
        self.assertFalse(report["ok"])
        self.assertEqual([item.get("reason") for item in report["checks"][:2]], ["timeout", "host_error"])
        self.assertEqual(report["checks"][-1]["status"], "ok")

    def test_missing_runtime_is_local_to_youtube(self):
        with patch.object(health, "_probe", side_effect=success) as probe:
            report = health.check_platforms({**RUNTIME, "ejs_available": False})
        self.assertEqual(report["checks"][0]["reason"], "runtime_missing")
        self.assertEqual(probe.call_count, len(health.SAMPLES) - 1)

    def test_subprocess_checks_exit_status_and_enforces_deadline(self):
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 1, b"", b'{"ok": true}')) as run:
            with self.assertRaises(ValueError):
                health._probe(health.SAMPLES[0][2])
        self.assertEqual(run.call_args.kwargs["timeout"], 60)
        self.assertEqual(run.call_args.args[0][-2], "--probe-url")

    def test_empty_or_ambiguous_results_are_failures(self):
        for platform, kind, url in health.SAMPLES:
            data = dict(success(url), video_format_count=0, item_count=0, media_available=False)
            self.assertEqual(health._evaluate(platform, kind, data)["status"], "failed")
        self.assertEqual(health._evaluate("kugou", "song", success(health.SAMPLES[0][2]))["reason"],
                         "wrong_platform")

    def test_probe_ignores_images_drm_and_audio_only_as_video_evidence(self):
        with patch.object(yt_dlp, "YoutubeDL") as ctor:
            ydl = ctor.return_value.__enter__.return_value
            ydl.extract_info.return_value = {"formats": [
                {"url": "image", "ext": "mhtml", "vcodec": "images"},
                {"url": "locked", "vcodec": "avc1", "has_drm": True},
                {"url": "audio", "acodec": "opus", "vcodec": "none"},
                {"vcodec": "avc1"}, None,
            ]}
            result = probe_source(health.SAMPLES[0][2], "node")
            options = ctor.call_args.args[0]
        self.assertEqual(result["video_format_count"], 0)
        self.assertEqual(result["audio_format_count"], 1)
        self.assertNotIn("cookiefile", options)
        self.assertNotIn("remote_components", options)
        self.assertFalse(options["check_formats"])
        self.assertEqual(ydl.extract_info.call_args.kwargs["download"], False)

    def test_explicit_restrictions_vs_transient_failures(self):
        for message, reason in [
            ("HTTP Error 429: Too Many Requests", "http_429"),
            ("Sign in to confirm you’re not a bot", "verification_required"),
            ("Unable to download video info: -352", "api_352"),
            ("HTTP 403（www.kugou.com）", "http_403"),
            ("获取验证码", "verification_required"),
            ("HTTP Error 503", None), ("failed to read 30020 bytes", None),
        ]:
            self.assertEqual(access_reason(message), reason)


class BilibiliListTests(unittest.TestCase):
    def test_real_extractors_keep_list_data_without_optional_space_profile(self):
        for kind, key in [("season", "BilibiliCollectionList"), ("series", "BilibiliSeriesList")]:
            with self.subTest(kind=kind), yt_dlp.YoutubeDL({"quiet": True}) as ydl:
                configure_lists(ydl)
                extractor = ydl.get_info_extractor(key)
                page = {"data": {"page": {"size": 1, "page_size": 1, "total": 2},
                                 "meta": {"name": "合集", "mid": 12},
                                 "archives": [{"bvid": "BV1iy411i7ab"}]}}
                with patch.object(extractor, "_download_json", return_value=page) as fetch, \
                     patch.object(extractor, "_download_webpage", return_value=False) as profile:
                    result = extractor.extract(f"https://space.bilibili.com/12/lists/34?type={kind}")
                    self.assertEqual(result["title"], "合集")
                    self.assertEqual(result["uploader_id"], "12")
                    self.assertEqual(len(list(result["entries"])), 2)
                    self.assertEqual(fetch.call_count, 2 if kind == "season" else 3)
                    profile.assert_not_called()
                with patch.object(extractor, "_download_json", side_effect=RuntimeError("HTTP 412")):
                    with self.assertRaisesRegex(RuntimeError, "HTTP 412"):
                        extractor.extract(f"https://space.bilibili.com/12/lists/34?type={kind}")
        with yt_dlp.YoutubeDL({"quiet": True}) as untouched:
            self.assertNotIn("_get_uploader", vars(untouched.get_info_extractor("BilibiliCollectionList")))
