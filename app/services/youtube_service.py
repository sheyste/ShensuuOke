"""YouTube Data API v3 search and yt-dlp download helper for remote karaoke requests."""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from app.audio.audio_decoder import DecodeError, find_ffmpeg

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,32}$")


class YouTubeError(RuntimeError):
    pass


def default_cache_dir() -> str:
    path = os.path.join(tempfile.gettempdir(), "shensuuoke_yt_cache")
    os.makedirs(path, exist_ok=True)
    return path


def is_valid_video_id(video_id: str) -> bool:
    return bool(_VIDEO_ID_RE.match((video_id or "").strip()))


def is_video_cached(video_id: str, cache_dir: str | None = None) -> bool:
    vid = (video_id or "").strip()
    if not _VIDEO_ID_RE.match(vid):
        return False
    out_dir = cache_dir or default_cache_dir()
    expected_mp4 = os.path.join(out_dir, f"{vid}.mp4")
    return os.path.isfile(expected_mp4) and os.path.getsize(expected_mp4) > 0


def _detect_js_runtimes() -> dict:
    """Return available JS runtimes for yt-dlp's YouTube JS challenge solver."""
    runtimes = {}
    for name in ("deno", "node", "bun"):
        exe = shutil.which(name)
        if exe:
            runtimes[name] = {"path": exe}
    if "node" not in runtimes:
        win_node = r"C:\Program Files\nodejs\node.exe"
        if os.path.isfile(win_node):
            runtimes["node"] = {"path": win_node}
    return runtimes


def search_karaoke(query: str, api_key: str, max_results: int = 5, timeout: float = 10.0) -> list[dict]:
    """Search YouTube Data API v3 for karaoke videos matching *query*."""
    q = (query or "").strip()
    if not q:
        return []
    key = (api_key or "").strip()
    if not key:
        raise YouTubeError("YouTube API key not configured in Settings.")

    if "karaoke" not in q.lower():
        q = f"{q} Karaoke"

    limit = max(1, min(5, int(max_results)))
    params = urllib.parse.urlencode({
        "part": "snippet",
        "type": "video",
        "maxResults": limit,
        "q": q,
        "key": key,
    })
    req = urllib.request.Request(f"{YOUTUBE_SEARCH_URL}?{params}", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            err_body = json.loads(e.read().decode("utf-8"))
            detail = err_body.get("error", {}).get("message", "")
        except Exception:
            pass
        raise YouTubeError(detail or f"YouTube search failed (HTTP {e.code}).") from e
    except urllib.error.URLError as e:
        raise YouTubeError(f"YouTube search network error: {e.reason}") from e
    except Exception as e:
        raise YouTubeError(f"YouTube search failed: {e}") from e

    results = []
    for item in data.get("items") or []:
        vid = (item.get("id") or {}).get("videoId")
        if not vid or not _VIDEO_ID_RE.match(vid):
            continue
        snippet = item.get("snippet") or {}
        results.append({
            "video_id": vid,
            "title": html.unescape(snippet.get("title") or vid),
            "channel": html.unescape(snippet.get("channelTitle") or "YouTube"),
        })
    return results[:limit]


def resolve_karaoke_stream(
    video_id: str,
    title: str = "",
    channel: str = "",
    ffmpeg_path: str | None = None,
    cache_dir: str | None = None,
    cookies_browser: str = "",
    cookies_file: str = "",
) -> dict:
    """Resolve a direct playable YouTube stream URL (falling back to download if needed)."""
    vid = (video_id or "").strip()
    if not _VIDEO_ID_RE.match(vid):
        raise YouTubeError("Invalid YouTube video ID.")

    out_dir = cache_dir or default_cache_dir()
    expected_mp4 = os.path.join(out_dir, f"{vid}.mp4")
    if os.path.isfile(expected_mp4) and os.path.getsize(expected_mp4) > 0:
        return _build_song_dict(vid, expected_mp4, title, channel, 0.0)

    try:
        import yt_dlp
    except ImportError as e:
        raise YouTubeError("yt-dlp is not installed. Run 'pip install yt-dlp' to play YouTube songs.") from e

    opts = {
        "format": "b[vcodec^=avc1][height<=720]/b[ext=mp4][height<=720]/b[height<=720]/b",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    js_runtimes = _detect_js_runtimes()
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes
        opts["remote_components"] = ["ejs:github"]

    cfile = (cookies_file or "").strip()
    cbrowser = (cookies_browser or "").strip().lower()
    if cfile and os.path.isfile(cfile):
        opts["cookiefile"] = cfile
        opts["extractor_args"] = {"youtube": {"player_client": ["web"]}}
    elif cbrowser:
        opts["cookiesfrombrowser"] = (cbrowser,)
        opts["extractor_args"] = {"youtube": {"player_client": ["web"]}}

    url = f"https://www.youtube.com/watch?v={vid}"
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info and info.get("url"):
                duration = float(info.get("duration") or 0.0)
                resolved_title = title or info.get("title") or vid
                resolved_channel = channel or info.get("uploader") or info.get("channel") or "YouTube"
                return {
                    "id": None,
                    "path": info["url"],
                    "filename": f"{vid}.mp4",
                    "title": resolved_title,
                    "artist": resolved_channel,
                    "format": "MP4",
                    "duration": duration,
                    "youtube_id": vid,
                }
    except Exception:
        pass

    return download_karaoke_video(
        vid,
        title=title,
        channel=channel,
        ffmpeg_path=ffmpeg_path,
        cache_dir=cache_dir,
        cookies_browser=cookies_browser,
        cookies_file=cookies_file,
    )


def download_karaoke_video(
    video_id: str,
    title: str = "",
    channel: str = "",
    ffmpeg_path: str | None = None,
    cache_dir: str | None = None,
    cookies_browser: str = "",
    cookies_file: str = "",
) -> dict:
    """Download a YouTube video as MP4 (cached) and return a playable song dict."""
    vid = (video_id or "").strip()
    if not _VIDEO_ID_RE.match(vid):
        raise YouTubeError("Invalid YouTube video ID.")

    out_dir = cache_dir or default_cache_dir()
    os.makedirs(out_dir, exist_ok=True)
    expected_mp4 = os.path.join(out_dir, f"{vid}.mp4")

    if os.path.isfile(expected_mp4) and os.path.getsize(expected_mp4) > 0:
        return _build_song_dict(vid, expected_mp4, title, channel, 0.0)

    try:
        import yt_dlp
    except ImportError as e:
        raise YouTubeError("yt-dlp is not installed. Run 'pip install yt-dlp' to play YouTube songs.") from e

    opts = {
        "format": (
            "18/"
            "bv*[vcodec^=avc1][height<=480]+ba[ext=m4a]/"
            "bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]/"
            "bv*[vcodec^=avc1][height<=720]+ba/"
            "bv*[vcodec!*=av01][height<=720]+ba/"
            "bv*[height<=720]+ba/"
            "b[height<=720]/bv*+ba/b"
        ),
        "merge_output_format": "mp4",
        "concurrent_fragment_downloads": 8,
        "http_chunk_size": 2097152,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "outtmpl": os.path.join(out_dir, f"{vid}.%(ext)s"),
    }
    try:
        opts["ffmpeg_location"] = find_ffmpeg(ffmpeg_path)
    except DecodeError:
        pass

    js_runtimes = _detect_js_runtimes()
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes
        opts["remote_components"] = ["ejs:github"]

    cfile = (cookies_file or "").strip()
    cbrowser = (cookies_browser or "").strip().lower()
    if cfile and os.path.isfile(cfile):
        opts["cookiefile"] = cfile
        opts["extractor_args"] = {"youtube": {"player_client": ["web"]}}
    elif cbrowser:
        opts["cookiesfrombrowser"] = (cbrowser,)
        opts["extractor_args"] = {"youtube": {"player_client": ["web"]}}

    url = f"https://www.youtube.com/watch?v={vid}"
    duration = 0.0
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info:
                duration = float(info.get("duration") or 0.0)
                if not title:
                    title = info.get("title") or vid
                if not channel:
                    channel = info.get("uploader") or info.get("channel") or "YouTube"
                prepared = ydl.prepare_filename(info)
                base, _ = os.path.splitext(prepared)
                if os.path.isfile(base + ".mp4"):
                    expected_mp4 = base + ".mp4"
                elif os.path.isfile(prepared):
                    expected_mp4 = prepared
    except Exception as e:
        msg = str(e)
        low = msg.lower()
        if "cookie database" in low:
            raise YouTubeError(
                "Could not read browser cookies (Chrome/Edge locks cookies while running). "
                "Close the browser completely, switch to Firefox, or export a cookies.txt file in Settings → YouTube Karaoke."
            ) from e
        if "not a robot" in low or "cookies" in low:
            raise YouTubeError(
                "YouTube requires sign-in cookies. Set 'Cookies Browser' or a 'cookies.txt' file in Settings → YouTube Karaoke."
            ) from e
        raise YouTubeError(f"Failed to download YouTube video: {e}") from e

    if not os.path.isfile(expected_mp4):
        raise YouTubeError("Downloaded YouTube video file could not be found.")

    return _build_song_dict(vid, expected_mp4, title, channel, duration)


def _build_song_dict(video_id: str, path: str, title: str, channel: str, duration: float) -> dict:
    return {
        "id": None,
        "path": path,
        "filename": os.path.basename(path),
        "title": title or video_id,
        "artist": channel or "YouTube",
        "format": os.path.splitext(path)[1].lstrip(".").upper() or "MP4",
        "duration": duration,
        "youtube_id": video_id,
    }
