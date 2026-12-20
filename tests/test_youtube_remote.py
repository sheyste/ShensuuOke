import io
import json
import urllib.request

import pytest
from PySide6.QtWidgets import QApplication, QLineEdit

from app.library.database import Database
from app.library.metadata import kind_of
from app.services.playback import PlaybackController
from app.services.remote_server import PAGE, RemoteServer
from app.services.settings import Settings
from app.services.youtube_service import YouTubeError, download_karaoke_video, resolve_karaoke_stream, search_karaoke
from app.ui.karaoke_window import KaraokeWindow
from app.ui.settings_view import AppSettingsView


def test_youtube_api_key_settings_view():
    app = QApplication.instance() or QApplication([])
    db = Database()
    settings = Settings(db)
    ctl = PlaybackController(db, settings)
    view = AppSettingsView(db, settings, ctl)

    assert settings.get("youtube_api_key") == ""
    assert view.yt_api_key.echoMode() == QLineEdit.EchoMode.Password

    view._toggle_yt_key_visibility(True)
    assert view.yt_api_key.echoMode() == QLineEdit.EchoMode.Normal
    view._toggle_yt_key_visibility(False)
    assert view.yt_api_key.echoMode() == QLineEdit.EchoMode.Password

    view.yt_api_key.setText("  AIzaTestKey123  ")
    idx = view.yt_cookies_browser.findData("firefox")
    view.yt_cookies_browser.setCurrentIndex(idx)
    view._save_yt_api_key()
    assert settings.get("youtube_api_key") == "AIzaTestKey123"
    assert settings.get("youtube_cookies_browser") == "firefox"


def test_search_karaoke_requires_key():
    with pytest.raises(YouTubeError, match="API key"):
        search_karaoke("bohemian rhapsody", "")


def test_search_karaoke_parses_and_unescapes(monkeypatch):
    captured = {}

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({
                "items": [{
                    "id": {"videoId": "dQw4w9WgXcQ"},
                    "snippet": {
                        "title": "Rock &amp; Roll Karaoke",
                        "channelTitle": "Karaoke &#39;Channel&#39;",
                    },
                }]
            }).encode("utf-8")

    def fake_urlopen(req, timeout=10.0):
        captured["url"] = req.full_url
        return FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    results = search_karaoke("rock and roll", "test-key")
    assert "Karaoke" in captured["url"]
    assert "maxResults=5" in captured["url"]
    assert "key=test-key" in captured["url"]
    assert results == [{
        "video_id": "dQw4w9WgXcQ",
        "title": "Rock & Roll Karaoke",
        "channel": "Karaoke 'Channel'",
    }]


def test_download_karaoke_video_uses_cache_and_validates_id(tmp_path):
    with pytest.raises(YouTubeError, match="Invalid"):
        download_karaoke_video("../bad")

    cached = tmp_path / "abcDEF12345.mp4"
    cached.write_bytes(b"mp4data")
    song = download_karaoke_video("abcDEF12345", title="My Song", channel="YT", cache_dir=str(tmp_path))
    assert song["id"] is None
    assert song["path"] == str(cached)
    assert song["format"] == "MP4"
    assert song["title"] == "My Song"


def test_download_karaoke_video_passes_cookies(tmp_path, monkeypatch):
    import sys
    import types

    captured_opts = {}
    cookies_txt = tmp_path / "cookies.txt"
    cookies_txt.write_text("# Netscape HTTP Cookie File\n")

    class FakeYDL:
        def __init__(self, opts):
            captured_opts.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=True):
            out = tmp_path / "xyz123456.mp4"
            out.write_bytes(b"video")
            return {"duration": 90, "title": "Test", "uploader": "Chan"}

        def prepare_filename(self, info):
            return str(tmp_path / "xyz123456.mp4")

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=FakeYDL))

    download_karaoke_video("xyz123456", cache_dir=str(tmp_path), cookies_file=str(cookies_txt))
    assert captured_opts["cookiefile"] == str(cookies_txt)

    captured_opts.clear()
    download_karaoke_video("xyz789012", cache_dir=str(tmp_path), cookies_browser="Firefox")
    assert captured_opts["cookiesfrombrowser"] == ("firefox",)


def test_remote_youtube_endpoints(tmp_path):
    db = Database()
    settings = Settings(db)
    queued = []

    fake_mp4 = tmp_path / "vid123456.mp4"
    fake_mp4.write_bytes(b"video")

    srv = RemoteServer(
        db,
        queued.append,
        settings=settings,
        youtube_search_fn=lambda q, k: [{"video_id": "vid123456", "title": f"{q} (Karaoke)", "channel": "KaraokeStar"}],
        youtube_download_fn=lambda vid, title="", channel="", ffmpeg_path=None: {
            "id": None, "path": str(fake_mp4), "filename": fake_mp4.name,
            "title": title, "artist": channel, "format": "MP4", "duration": 120.0,
        },
        host="127.0.0.1",
        port=0,
    )
    srv.start()
    try:
        base = f"http://127.0.0.1:{srv.port}"

        # Unconfigured API key
        with urllib.request.urlopen(f"{base}/api/youtube/search?q=queen") as r:
            res = json.loads(r.read().decode("utf-8"))
        assert res["ok"] is False
        assert res["configured"] is False

        # Configured API key
        settings.set("youtube_api_key", "MY_KEY")
        with urllib.request.urlopen(f"{base}/api/youtube/search?q=queen") as r:
            res = json.loads(r.read().decode("utf-8"))
        assert res["ok"] is True
        assert res["configured"] is True
        assert res["results"][0]["video_id"] == "vid123456"

        # Queue YouTube song
        req = urllib.request.Request(
            f"{base}/api/youtube/queue",
            data=json.dumps({"video_id": "vid123456", "title": "Queen (Karaoke)", "channel": "KaraokeStar"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            qres = json.loads(r.read().decode("utf-8"))
        assert qres == {"ok": True, "title": "Queen (Karaoke)", "artist": "KaraokeStar"}
        assert len(queued) == 1
        assert queued[0]["path"] == str(fake_mp4)
    finally:
        srv.stop()

    assert "a.songs.length<=5" in PAGE
    assert "/api/youtube/search" in PAGE
    assert "/api/youtube/queue" in PAGE


def test_resolve_karaoke_stream_returns_direct_url(tmp_path, monkeypatch):
    import sys
    import types

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            assert download is False
            return {
                "url": "https://example.googlevideo.com/videoplayback?id=123",
                "duration": 210,
                "title": "Stream Song",
                "uploader": "YT Channel",
            }

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=FakeYDL))

    song = resolve_karaoke_stream("stream12345", cache_dir=str(tmp_path))
    assert song["path"] == "https://example.googlevideo.com/videoplayback?id=123"
    assert kind_of(song["path"]) == "video"

    app = QApplication.instance() or QApplication([])
    db = Database()
    settings = Settings(db)
    ctl = PlaybackController(db, settings)
    kw = KaraokeWindow(ctl, settings)
    assert kw._is_video_song(song) is True


def test_remote_youtube_queue_nonblocking_background(tmp_path, monkeypatch):
    import threading

    db = Database()
    settings = Settings(db)
    ctl = PlaybackController(db, settings)
    ready_ev = threading.Event()
    fake_mp4 = tmp_path / "async12345.mp4"
    fake_mp4.write_bytes(b"video")

    monkeypatch.setattr("app.services.youtube_service.is_video_cached", lambda vid: False)
    monkeypatch.setattr(
        "app.services.youtube_service.download_karaoke_video",
        lambda vid, title="", channel="", ffmpeg_path=None, cookies_browser="", cookies_file="": {
            "id": None, "path": str(fake_mp4), "filename": fake_mp4.name,
            "title": title, "artist": channel, "format": "MP4", "duration": 95.0,
        },
    )

    ready_calls = []

    def on_queue(song):
        ctl.enqueue([song])

    def on_ready(pid, song, err):
        ready_calls.append((pid, song, err))
        ready_ev.set()

    srv = RemoteServer(db, on_queue, settings=settings, youtube_ready_callback=on_ready, host="127.0.0.1", port=0)
    srv.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.port}/api/youtube/queue",
            data=json.dumps({"video_id": "async12345", "title": "Async Song", "channel": "YT"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            res = json.loads(r.read().decode("utf-8"))
        assert res == {"ok": True, "title": "Async Song", "artist": "YT"}

        # Immediately shown in queue as downloading
        assert len(ctl.queue.items) == 1
        assert ctl.queue.items[0].song["yt_status"] == "downloading"

        assert ready_ev.wait(timeout=3.0)
        pid, dl_song, err = ready_calls[0]
        assert err == ""
        assert dl_song["yt_status"] == "ready"

        # Prevent actual audio playback in test; just verify queue item updates to ready
        monkeypatch.setattr(ctl, "play_song", lambda s: True)
        ctl.update_pending_youtube_song(pid, dl_song, "")
        assert ctl.queue.items[0].song["yt_status"] == "ready"
        assert ctl.queue.items[0].song["path"] == str(fake_mp4)
    finally:
        srv.stop()
