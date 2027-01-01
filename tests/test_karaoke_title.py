import pytest
from app.library.database import Database
from app.services.settings import Settings
from app.services.playback import PlaybackController
from app.ui.karaoke_window import KaraokeWindow
from PySide6.QtWidgets import QApplication

def info(title, artist="", fmt="MID"):
    return dict(filename=title + ".mid", title=title, artist=artist, format=fmt,
                duration=60.0, size=1, mtime=1.0, fingerprint=None, has_lyrics=0, error=None)

def test_karaoke_song_number_before_title():
    app = QApplication.instance() or QApplication([])
    d = Database()
    s = Settings(d)
    ctl = PlaybackController(d, s)

    # Insert songs
    s_b, _ = d.upsert_song("/b.mid", info("Banana Song", "Artist B"))
    s_a, _ = d.upsert_song("/a.mid", info("Apple Song", "Artist A"))

    kw = KaraokeWindow(ctl, s)

    song_a = d.get_song(s_a)
    song_b = d.get_song(s_b)

    # In title order: Apple is 1, Banana is 2
    title_a = kw._format_song_title(song_a)
    title_b = kw._format_song_title(song_b)

    assert title_a == "#1 - Apple Song — Artist A"
    assert title_b == "#2 - Banana Song — Artist B"

    # When song has no song_number in dict yet, it resolves it automatically from DB
    raw_song = dict(id=s_a, title="Apple Song", filename="Apple Song.mid")
    assert kw._format_song_title(raw_song) == "#1 - Apple Song"


def test_karaoke_tj_banners_and_phone_counter():
    from app.ui.remote_panel import RemotePanel

    app = QApplication.instance() or QApplication([])
    d = Database()
    s = Settings(d)
    ctl = PlaybackController(d, s)
    s_a, _ = d.upsert_song("/a.mid", info("Apple Song", "Artist A"))
    s_b, _ = d.upsert_song("/b.mid", info("Banana Song", "Artist B"))
    song_a = d.get_song(s_a)
    song_b = d.get_song(s_b)

    kw = KaraokeWindow(ctl, s)
    assert kw._banner_timer.interval() == 10000
    assert kw.banner.text() == "Select a song"

    kw._on_song_changed(song_a)
    assert kw.banner._badge == "Now"
    assert kw.banner.text() == "0001 Apple Song - Artist A"

    ctl.queue.add([song_a, song_b])
    ctl.queue.jump(ctl.queue.items[0].uid)
    kw._toggle_banner_mode()
    assert kw.banner._badge == "Next"
    assert kw.banner.text() == "0002 Banana Song - Artist B (1 queued)"

    kw._toggle_banner_mode()
    assert kw.banner._badge == "Now"

    rp = RemotePanel("http://127.0.0.1:8765/", compact=True)
    assert rp.phone_counter is not None
    assert rp.phone_counter._count == 0
    rp.set_status(2, 3)
    assert rp.phone_counter._count == 3


def test_karaoke_song_search_overlay_enter_and_esc(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent

    app = QApplication.instance() or QApplication([])
    d = Database()
    s = Settings(d)
    ctl = PlaybackController(d, s)
    monkeypatch.setattr(ctl, "play_song", lambda _s: True)

    d.upsert_song("/a.mid", info("Apple Song", "Zeppelin"))
    d.upsert_song("/b.mid", info("Banana Song", "Ashe"))
    random_list_calls = []
    list_remote_songs = d.list_remote_songs

    def record_random_list(**kwargs):
        random_list_calls.append(kwargs)
        return list_remote_songs(**kwargs)

    monkeypatch.setattr(d, "list_remote_songs", record_random_list)

    kw = KaraokeWindow(ctl, s)
    kw.resize(1280, 800)
    kw.show()

    # Press Enter -> opens song menu covering 65% height with margins
    kw.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
    assert kw.song_menu.isVisible()
    assert kw.song_menu.height() == int(800 * 0.65)
    assert kw.song_menu.width() == int(1280 * 0.80)
    from PySide6.QtTest import QTest
    for _ in range(20):
        app.processEvents()
        if kw.song_menu.results_list.count() == 2:
            break
        QTest.qWait(10)
    assert kw.song_menu.results_list.count() == 2
    assert random_list_calls
    assert random_list_calls[0]["shuffle"] is True
    assert isinstance(random_list_calls[0]["seed"], int)

    # Search by number
    kw.song_menu.search_input.setText("2")
    kw.song_menu.refresh_results()
    assert kw.song_menu.results_list.count() == 1
    assert kw.song_menu.results_list.item(0).data(Qt.ItemDataRole.UserRole)["title"] == "Banana Song"

    # Search by artist
    kw.song_menu.search_input.setText("Zeppelin")
    kw.song_menu.refresh_results()
    assert kw.song_menu.results_list.count() == 1
    assert kw.song_menu.results_list.item(0).data(Qt.ItemDataRole.UserRole)["title"] == "Apple Song"

    # Press Enter inside search_input -> queues selected song
    ev_enter = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    assert kw.song_menu.eventFilter(kw.song_menu.search_input, ev_enter) is True
    assert len(ctl.queue.items) == 1
    assert ctl.queue.items[0].song["title"] == "Apple Song"
    assert not kw.song_menu.isVisible()
    assert kw.queue_confirmation.isVisible()
    assert kw.queue_confirmation._badge == "Queued"
    assert kw.queue_confirmation._number == "0001"
    assert kw.queue_confirmation._text == "Apple Song - Zeppelin"

    # Press Esc -> closes song menu
    kw.song_menu.open_menu()
    ev_esc = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert kw.song_menu.eventFilter(kw.song_menu.search_input, ev_esc) is True
    assert not kw.song_menu.isVisible()
