"""Bilibili list extraction with the pinned yt-dlp version."""

from yt_dlp.extractor.bilibili import BilibiliCollectionListIE, BilibiliSeriesListIE


def configure_lists(ydl) -> None:
    """Omit the optional uploader display name on this downloader only.

    In yt-dlp 2026.12.12 the space profile fetch is nonfatal, but a failed
    fetch returns False to a regex and aborts a valid list. The list itself
    supplies the title and uploader ID. Avoid that extra profile request.
    Leave all list, video and permission checks to their original extractors.
    """
    for extractor in (BilibiliCollectionListIE, BilibiliSeriesListIE):
        instance = ydl.get_info_extractor(extractor.ie_key())
        instance._get_uploader = lambda uid, playlist_id: None
