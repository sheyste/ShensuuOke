from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication

from app.library.database import Database
from app.services.playback import PlaybackController
from app.services.settings import Settings
from app.ui.karaoke_window import KaraokeWindow


def _make_song(song_id, title, fmt="MID"):
    return {
        "id": song_id,
        "filename": f"{title}.mid",
        "path": f"/{title}.mid",
        "title": title,
        "artist": "Artist",
        "format": fmt,
        "duration": 60.0,
    }


def test_bgv_loops_until_next_song(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    db = Database()
    settings = Settings(db)
    ctl = PlaybackController(db, settings)

    bg1 = tmp_path / "bg1.mp4"
    bg2 = tmp_path / "bg2.mp4"
    bg1.write_bytes(b"fake1")
    bg2.write_bytes(b"fake2")
    settings.set("karaoke_video_folder", str(tmp_path))

    monkeypatch.setattr(
        "app.ui.karaoke_window.get_cached_folder_videos",
        lambda _folder: [str(bg1), str(bg2)],
    )
    monkeypatch.setattr(
        "app.ui.karaoke_window.get_playable_video_fast",
        lambda path, auto_transcode_async=True: path,
    )

    kw = KaraokeWindow(ctl, settings)
    assert kw.video_player is not None

    # Track calls on video_player without relying on real media decoding
    calls = {"loops": [], "positions": [], "play_count": 0}
    monkeypatch.setattr(kw.video_player, "setLoops", lambda v: calls["loops"].append(v))
    monkeypatch.setattr(kw.video_player, "setPosition", lambda pos: calls["positions"].append(pos))
    monkeypatch.setattr(kw.video_player, "play", lambda: calls.__setitem__("play_count", calls["play_count"] + 1))

    # Start song 1 -> advances to a BGV with infinite loop
    kw._on_song_changed(_make_song(1, "Song One"))
    idx_song1 = kw._video_index
    assert calls["loops"][-1] == QMediaPlayer.Loops.Infinite

    # Simulate BGV finishing while song 1 is still playing -> should loop, not advance
    play_before = calls["play_count"]
    kw._video_status(QMediaPlayer.MediaStatus.EndOfMedia)
    assert kw._video_index == idx_song1
    assert calls["positions"][-1] == 0
    assert calls["play_count"] == play_before + 1

    # Start song 2 -> now BGV should advance to next video
    kw._on_song_changed(_make_song(2, "Song Two"))
    assert kw._video_index == (idx_song1 + 1) % 2
    assert calls["loops"][-1] == QMediaPlayer.Loops.Infinite

    # When playback stops (Select a song), BGV should still be active/playing
    play_before_stop = calls["play_count"]
    kw._is_song_video = True
    kw._on_state_changed("stopped")
    assert kw._is_song_video is False
    assert calls["play_count"] == play_before_stop + 1
