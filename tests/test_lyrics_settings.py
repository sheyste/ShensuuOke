from PySide6.QtWidgets import QApplication

from app.library.database import Database
from app.services.playback import PlaybackController
from app.services.settings import Settings
from app.ui.lyrics_settings_view import LyricsSettingsView
from app.ui.lyrics_view import LyricsView


def test_lyrics_advance_lead_time_defaults_to_zero_and_persists():
    app = QApplication.instance() or QApplication([])
    db = Database()
    settings = Settings(db)
    ctl = PlaybackController(db, settings)

    assert settings.get("lyrics_highlight_offset") == 0.0

    view = LyricsSettingsView(db, settings, ctl)
    assert view.timing_slider.value() == 0
    assert view.timing_val_label.text() == "+0 ms"

    # Change to 250 ms and verify it persists on reload
    view.timing_slider.setValue(250)
    assert settings.get("lyrics_highlight_offset") == 0.25

    reloaded = LyricsSettingsView(db, settings, ctl)
    assert reloaded.timing_slider.value() == 250
    assert reloaded.timing_val_label.text() == "+250 ms"

    # Change back to 0 ms and verify it stays 0 (not reset to 150 ms)
    reloaded.timing_slider.setValue(0)
    assert settings.get("lyrics_highlight_offset") == 0.0

    reloaded_zero = LyricsSettingsView(db, settings, ctl)
    assert reloaded_zero.timing_slider.value() == 0
    assert LyricsView(settings=settings).highlight_offset == 0.0

    # Reset button also resets to 0 ms
    reloaded_zero.timing_slider.setValue(300)
    reloaded_zero._reset_timing()
    assert reloaded_zero.timing_slider.value() == 0
    assert settings.get("lyrics_highlight_offset") == 0.0
