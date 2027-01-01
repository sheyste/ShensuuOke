from __future__ import annotations
import hashlib
import os
import random
import re
import subprocess
import tempfile
import threading
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, QTimer, QUrl, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QGraphicsDropShadowEffect, QGraphicsScene, QGraphicsView,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QStackedLayout, QStyledItemDelegate, QStyle, QVBoxLayout, QWidget)
from app.audio.audio_decoder import find_ffmpeg
from app.services.video_optimizer import (
    get_cached_folder_videos,
    get_playable_video_fast,
    prewarm_background_folder,
)
from app.ui.lyrics_view import LyricsView
from app.ui.remote_panel import RemotePanel

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
except ImportError:  # Multimedia is optional; color backgrounds still work.
    QAudioOutput = QMediaPlayer = QGraphicsVideoItem = None


class _KaraokeBannerRow(QWidget):
    """TJ Karaoke-style top-left Now / Next banner with silver badge, lime bar, and outlined text."""

    def __init__(self, badge_label: str, parent=None, badge_width: float = 122.0):
        super().__init__(parent)
        self._badge = badge_label
        self._badge_width = badge_width
        self._number = ""
        self._text = ""
        self._text_color = QColor("#ffffff")
        self.setFixedHeight(52)
        self.setMinimumWidth(420)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def set_badge(self, badge_label: str):
        if badge_label != self._badge:
            self._badge = badge_label
            self.update()

    def set_entry(self, number: str, text: str, text_color: str = "#ffffff"):
        self._number = number or ""
        self._text = text or ""
        self._text_color = QColor(text_color)
        self.update()

    def setText(self, text: str):
        self.set_entry("", text)

    def text(self) -> str:
        return f"{self._number} {self._text}".strip() if self._number else self._text

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        # Angled lime-green bar along the lower portion
        bar_top = 16.0
        bar_bot = h - 3.0
        slant = 18.0
        bar_poly = QPolygonF([
            QPointF(16.0, bar_top),
            QPointF(w - slant - 4.0, bar_top),
            QPointF(w - 4.0, bar_bot),
            QPointF(2.0, bar_bot),
        ])
        bar_grad = QLinearGradient(0, bar_top, 0, bar_bot)
        bar_grad.setColorAt(0.0, QColor("#b7ff5e"))
        bar_grad.setColorAt(1.0, QColor("#74d81e"))
        p.setPen(QPen(QColor(255, 255, 255, 110), 1.0))
        p.setBrush(bar_grad)
        p.drawPolygon(bar_poly)

        # Silver badge on the left: [ Now (♪) ] / [ Next (♪) ]
        badge_rect = QRectF(26.0, 3.0, self._badge_width, h - 7.0)
        badge_grad = QLinearGradient(badge_rect.topLeft(), badge_rect.bottomLeft())
        badge_grad.setColorAt(0.0, QColor("#f2f4f7"))
        badge_grad.setColorAt(1.0, QColor("#c8cdd6"))
        p.setPen(QPen(QColor("#8c929c"), 1.0))
        p.setBrush(badge_grad)
        p.drawRoundedRect(badge_rect, 5.0, 5.0)

        p.setPen(QColor("#1c2026"))
        badge_font = QFont("Segoe UI", 16, QFont.Weight.Bold)
        p.setFont(badge_font)
        p.drawText(QRectF(badge_rect.left() + 10, badge_rect.top(),
                          self._badge_width - 54.0, badge_rect.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._badge)

        # Music-note circle icon inside badge
        icon_r = 12.0
        icon_cx = badge_rect.right() - 20.0
        icon_cy = badge_rect.center().y()
        p.setPen(QPen(QColor("#1c2026"), 1.8))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(icon_cx, icon_cy), icon_r, icon_r)
        note_font = QFont("Segoe UI Symbol", 13, QFont.Weight.Bold)
        p.setFont(note_font)
        p.drawText(QRectF(icon_cx - icon_r, icon_cy - icon_r, icon_r * 2, icon_r * 2),
                   Qt.AlignmentFlag.AlignCenter, "♪")

        # Outlined text to the right of the badge
        text_x = badge_rect.right() + 14.0
        max_w = max(40.0, w - text_x - 24.0)
        text_font = QFont("Segoe UI", 22, QFont.Weight.Bold)
        fm = QFontMetrics(text_font)
        baseline_y = badge_rect.center().y() + (fm.ascent() - fm.descent()) / 2.0

        def draw_outlined(x: float, txt: str, fill: QColor) -> float:
            if not txt:
                return x
            path = QPainterPath()
            path.addText(x, baseline_y, text_font, txt)
            p.strokePath(path, QPen(QColor("#000000"), 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.fillPath(path, fill)
            return x + fm.horizontalAdvance(txt)

        cur_x = text_x
        if self._number:
            cur_x = draw_outlined(cur_x, self._number + "  ", QColor("#e3ff6b"))
        elided = fm.elidedText(self._text, Qt.TextElideMode.ElideRight, int(max(40.0, w - cur_x - 22.0)))
        draw_outlined(cur_x, elided, self._text_color)


class _SongMenuDelegate(QStyledItemDelegate):
    """Renders each row of the Karaoke song search overlay (number, format pill, title, artist)."""

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 64)

    def paint(self, painter, option, index):
        song = index.data(Qt.ItemDataRole.UserRole)
        if not isinstance(song, dict):
            super().paint(painter, option, index)
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)

        if selected:
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0.0, QColor("#8f2424"))
            grad.setColorAt(1.0, QColor("#450c0c"))
            painter.fillRect(rect, grad)
            painter.setPen(QPen(QColor(255, 180, 180, 120), 1.0))
            painter.drawLine(rect.topLeft(), rect.topRight())
        elif index.row() % 2 == 1:
            painter.fillRect(rect, QColor(255, 255, 255, 10))

        pad = 14.0
        num = song.get("song_number")
        num_str = str(int(num)) if num else ""
        fmt = (song.get("format") or "MID").upper()
        title = song.get("title") or song.get("filename") or ""
        artist = song.get("artist") or ""

        font_bold = QFont("Segoe UI", 21, QFont.Weight.Bold)
        fm = QFontMetrics(font_bold)

        # 1. Song number
        num_w = 104.0
        num_rect = QRectF(rect.left() + pad, rect.top(), num_w, rect.height())
        painter.setFont(font_bold)
        painter.setPen(QColor("#ffffff" if selected else "#ffd54f"))
        painter.drawText(num_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, num_str)

        # 2. Format badge pill
        pill_w, pill_h = 72.0, 32.0
        pill_rect = QRectF(num_rect.right() + 8.0, rect.center().y() - pill_h / 2.0, pill_w, pill_h)
        pill_grad = QLinearGradient(pill_rect.topLeft(), pill_rect.bottomLeft())
        pill_grad.setColorAt(0.0, QColor("#29b6f6"))
        pill_grad.setColorAt(1.0, QColor("#0277bd"))
        painter.setPen(QPen(QColor(255, 255, 255, 130), 1.0))
        painter.setBrush(pill_grad)
        painter.drawRoundedRect(pill_rect, pill_h / 2.0, pill_h / 2.0)

        painter.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        painter.setPen(QColor("#ffffff"))
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, fmt[:5])

        # 3. Artist (right-aligned) and Title (left-aligned between pill & artist)
        avail = max(120.0, rect.right() - pad - (pill_rect.right() + 14.0))
        artist_w = min(avail * 0.38, max(120.0, float(fm.horizontalAdvance(artist) + 12))) if artist else 0.0
        artist_rect = QRectF(rect.right() - pad - artist_w, rect.top(), artist_w, rect.height())
        title_x = pill_rect.right() + 14.0
        title_w = max(60.0, artist_rect.left() - title_x - 16.0)
        title_rect = QRectF(title_x, rect.top(), title_w, rect.height())

        painter.setFont(font_bold)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         fm.elidedText(title, Qt.TextElideMode.ElideRight, int(title_w)))

        if artist:
            painter.setPen(QColor("#ffffff" if selected else "#52e39c"))
            painter.drawText(artist_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                             fm.elidedText(artist, Qt.TextElideMode.ElideRight, int(artist_w)))

        painter.restore()


class _SongSearchOverlay(QWidget):
    """Top-65% Karaoke song search overlay opened with Enter and closed with Esc."""

    song_queued = Signal(dict)
    closed = Signal()
    _results_ready = Signal(int, list)

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self._search_seq = 0
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            "_SongSearchOverlay { background: rgba(6, 10, 18, 238); "
            "border: 2px solid #00a8e8; border-radius: 12px; }"
        )

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(14, 10, 14, 8)
        top_bar.setSpacing(10)

        lbl = QLabel("🔍 Search")
        lbl.setStyleSheet("font-size: 24px; font-weight: 700; color: #ffffff; background: transparent;")

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search title, artist, or song number…")
        self.search_input.setStyleSheet(
            "QLineEdit { background: #0f1624; color: #ffffff; border: 1.5px solid #2b4c7e; "
            "border-radius: 6px; padding: 8px 14px; font-size: 24px; }"
            "QLineEdit:focus { border-color: #00b4d8; }"
        )
        self.search_input.installEventFilter(self)

        self.feedback_lbl = QLabel("")
        self.feedback_lbl.setStyleSheet("font-size: 19px; font-weight: 600; color: #52e39c; background: transparent;")

        top_bar.addWidget(lbl)
        top_bar.addWidget(self.search_input, 1)
        top_bar.addWidget(self.feedback_lbl)

        self.results_list = QListWidget()
        self.results_list.setItemDelegate(_SongMenuDelegate(self.results_list))
        self.results_list.setUniformItemSizes(True)
        self.results_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.results_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results_list.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; }"
        )
        self.results_list.installEventFilter(self)
        self.results_list.itemDoubleClicked.connect(lambda _it: self._queue_selected())

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 6)
        lay.setSpacing(0)
        lay.addLayout(top_bar)
        lay.addWidget(self.results_list, 1)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(40)
        self._search_timer.timeout.connect(self.refresh_results_async)
        self._results_ready.connect(self._apply_results)
        self.search_input.textChanged.connect(lambda _t: self._search_timer.start())
        self.hide()

    def open_menu(self):
        self.feedback_lbl.setText("")
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)
        self.show()
        self.raise_()
        self.search_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.refresh_results_async()

    def close_menu(self):
        self._search_seq += 1
        self.hide()
        self.closed.emit()

    def _apply_results(self, seq: int, songs: list):
        if seq != self._search_seq:
            return
        self.results_list.setUpdatesEnabled(False)
        try:
            self.results_list.clear()
            for s in songs:
                it = QListWidgetItem()
                it.setData(Qt.ItemDataRole.UserRole, s)
                self.results_list.addItem(it)
            if self.results_list.count() > 0:
                self.results_list.setCurrentRow(0)
        finally:
            self.results_list.setUpdatesEnabled(True)

    def refresh_results_async(self):
        if not hasattr(self.ctl, "db"):
            return
        self._search_seq += 1
        seq = self._search_seq
        query = self.search_input.text().strip()
        db = self.ctl.db

        def _worker():
            try:
                songs = self._search_songs(db, query)
            except Exception:
                songs = []
            self._results_ready.emit(seq, songs)

        threading.Thread(target=_worker, name="karaoke-song-search", daemon=True).start()

    @staticmethod
    def _search_songs(db, query):
        if not query:
            if hasattr(db, "list_remote_songs"):
                return db.list_remote_songs(
                    search="", limit=60, shuffle=True, seed=random.randrange(0, 2**31)
                )
            songs = db.fast_search_songs("", limit=60) if hasattr(db, "fast_search_songs") else db.list_songs(
                search="", sort="title", limit=60
            )
            random.shuffle(songs)
            return songs
        return db.fast_search_songs(query, limit=60) if hasattr(db, "fast_search_songs") else db.list_songs(
            search=query, sort="title", limit=60
        )

    def refresh_results(self):
        self._search_seq += 1
        if not hasattr(self.ctl, "db"):
            self.results_list.clear()
            return
        query = self.search_input.text().strip()
        db = self.ctl.db
        songs = self._search_songs(db, query)
        self._apply_results(self._search_seq, songs)

    def _queue_selected(self):
        it = self.results_list.currentItem()
        if not it:
            return
        song = it.data(Qt.ItemDataRole.UserRole)
        if isinstance(song, dict):
            self.ctl.enqueue([song])
            title = song.get("title") or song.get("filename") or "Song"
            self.feedback_lbl.setText(f"✓ Queued: {title}")
            self.song_queued.emit(song)
            self.close_menu()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            k = event.key()
            if k == Qt.Key.Key_Escape:
                self.close_menu()
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._queue_selected()
                return True
            if obj is self.search_input and k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                count = self.results_list.count()
                if count > 0:
                    cur = self.results_list.currentRow()
                    nxt = min(count - 1, cur + 1) if k == Qt.Key.Key_Down else max(0, cur - 1)
                    self.results_list.setCurrentRow(nxt)
                return True
        return super().eventFilter(obj, event)


class _BackgroundVideoView(QGraphicsView):
    def __init__(self, on_resize, parent=None):
        super().__init__(parent)
        self._on_resize = on_resize

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._on_resize:
            self._on_resize()


class KaraokeWindow(QWidget):
    """Full-screen singing view. F11 toggles full screen, Esc leaves it, Space pauses."""
    settings_requested = Signal()

    def __init__(self, ctl, settings, remote=None, parent=None):
        super().__init__(parent)
        self.ctl, self.settings, self.remote = ctl, settings, remote
        self._queued_count = len(ctl.queue.upcoming()) if hasattr(ctl, "queue") else 0
        self._devices_count = remote.connected_devices() if remote and hasattr(remote, "connected_devices") else 0
        self.setWindowTitle("ShensuuOke - Karaoke")
        logo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "resources", "icons", "logo.png")
        if os.path.exists(logo_path):
            self.setWindowIcon(QIcon(logo_path))
        self.resize(1280, 760)
        self.setMinimumSize(760, 480)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.video = None
        self.video_view = None
        self.video_player = None
        self.video_audio = None
        self._video_index = -1
        self._is_song_video = False
        self._is_song_url = False
        if QGraphicsVideoItem is not None:
            self.video_view = _BackgroundVideoView(self._resize_video, self)
            self.video_view.setFrameStyle(0)
            self.video_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.video_view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.video_view.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.video_view.setStyleSheet("background: transparent; border: 0;")
            scene = QGraphicsScene(self.video_view)
            self.video = QGraphicsVideoItem()
            self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            self.video.nativeSizeChanged.connect(lambda _: self._resize_video())
            scene.addItem(self.video)
            self.video_view.setScene(scene)
            self.video_audio = QAudioOutput(self)
            self.video_audio.setVolume(0.0)
            self.video_player = QMediaPlayer(self)
            self.video_player.setAudioOutput(self.video_audio)
            self.video_player.setVideoOutput(self.video)
            self.video_player.mediaStatusChanged.connect(self._video_status)
            self.video_player.errorOccurred.connect(self._on_video_error)
            bg_folder = settings.get("karaoke_video_folder") or ""
            if bg_folder:
                prewarm_background_folder(bg_folder)

        self.banner = _KaraokeBannerRow("Now")
        self.title = self.banner
        self._banner_mode = "now"
        self._render_banner()
        self._banner_timer = QTimer(self)
        self._banner_timer.setInterval(10000)
        self._banner_timer.timeout.connect(self._toggle_banner_mode)
        self._banner_timer.start()

        info_box = QWidget()
        info_box.setStyleSheet("background:transparent;")
        info_lay = QVBoxLayout(info_box)
        info_lay.setContentsMargins(0, 0, 0, 0)
        info_lay.setSpacing(0)
        info_lay.addWidget(self.banner)
        self.queue_confirmation = _KaraokeBannerRow("Queued", badge_width=152.0)
        self.queue_confirmation.hide()
        info_lay.addWidget(self.queue_confirmation)
        info_lay.addStretch(1)
        self._queue_confirmation_timer = QTimer(self)
        self._queue_confirmation_timer.setSingleShot(True)
        self._queue_confirmation_timer.setInterval(4000)
        self._queue_confirmation_timer.timeout.connect(self.queue_confirmation.hide)

        heading = QWidget()
        heading.setStyleSheet("background:transparent;")
        heading_row = QHBoxLayout(heading)
        heading_row.setContentsMargins(10, 8, 14, 0)
        heading_row.addWidget(info_box, 1, Qt.AlignmentFlag.AlignTop)
        heading_row.addSpacing(12)
        self.remote_panel = RemotePanel(remote.url, compact=True) if remote else None
        if self.remote_panel:
            heading_row.addWidget(self.remote_panel, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)

        self.lyrics = LyricsView(settings.get("karaoke_font_size"), bottom_margin=48, settings=settings, ctl=ctl)
        self.controls = QWidget(self)
        self.controls.setStyleSheet("background:transparent;")
        self.controls.setFixedHeight(56)
        row = QHBoxLayout(self.controls)
        row.setContentsMargins(0, 0, 0, 8)
        btns = {"A−": lambda: self._size(-6),
                "A+": lambda: self._size(6), "Background…": self._bg, "Full screen (F11)": self.toggle_fullscreen, "Menu (F1)": self.settings_requested.emit}
        btns.pop(next((key for key in btns if key.startswith("Background")), ""), None)
        row.addStretch(1)
        self.btn_font_dec = None
        self.btn_font_inc = None
        for t, fn in btns.items():
            b = QPushButton(t); b.clicked.connect(fn); b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            if t == "A−":
                self.btn_font_dec = b
            elif t == "A+":
                self.btn_font_inc = b
            row.addWidget(b)
        row.addStretch(1)
        overlay = QWidget(self)
        self.overlay = overlay
        overlay.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        overlay.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(overlay)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(heading, 0, Qt.AlignmentFlag.AlignTop)
        lay.addWidget(self.lyrics, 1)
        lay.addWidget(self.controls, 0, Qt.AlignmentFlag.AlignBottom)
        stack = QStackedLayout(self)
        stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
        if self.video_view:
            stack.addWidget(self.video_view)
        stack.addWidget(overlay)
        overlay.raise_()
        self.song_menu = _SongSearchOverlay(ctl, self)
        self.song_menu.song_queued.connect(self._show_queue_confirmation)
        self.song_menu.closed.connect(lambda: self.setFocus(Qt.FocusReason.OtherFocusReason))
        self._apply_bg(settings.get("karaoke_bg"))
        self._refresh_background_video()
        ctl.song_changed.connect(self._on_song_changed)
        ctl.queue_changed.connect(self._on_queue_changed)
        ctl.state_changed.connect(self._on_state_changed)
        ctl.lyrics_changed.connect(self._on_lyrics_changed)
        ctl.position_changed.connect(self._update_lyrics)
        self._sync_display()

    def _show_queue_confirmation(self, song):
        self.queue_confirmation.set_badge("Queued")
        number, title = self._split_song_banner(song)
        self.queue_confirmation.set_entry(number, title)
        self.queue_confirmation.show()
        self._queue_confirmation_timer.start()

    def _apply_bg(self, color):
        self.setStyleSheet(f"QWidget#kw {{ background:{color}; color:#fff; }} "
                           "QPushButton { background:#262833; border:1px solid #343747; border-radius:8px; padding:7px 14px; } "
                           "QPushButton:hover { background:#30334a; }")
        self.setObjectName("kw")

    def _is_video_song(self, song: dict | None) -> bool:
        if not song:
            return False
        path = song.get("path") or ""
        if path.startswith(("http://", "https://")):
            return True
        ext = os.path.splitext(path)[1].lower()
        if ext in (".mp4", ".mkv", ".avi", ".mov", ".webm"):
            return True
        fmt = (song.get("format") or "").upper()
        return fmt in ("MP4", "MKV", "AVI", "MOV", "WEBM", "VIDEO")

    def _ensure_playable_video(self, src_path: str) -> str:
        """Ensure the video file uses a codec compatible with Qt's multimedia backend without blocking the GUI."""
        return get_playable_video_fast(src_path, auto_transcode_async=True)

    def _play_song_video(self, song: dict):
        if not self.video_player or not self.video:
            return
        path = song.get("path")
        is_url = bool(path and path.startswith(("http://", "https://")))
        if not path or (not is_url and not os.path.isfile(path)):
            self.video_player.stop()
            self.video_view.hide()
            return
        playable_path = path if is_url else self._ensure_playable_video(path)
        self._is_song_video = True
        self._is_song_url = is_url
        self.lyrics.setVisible(True)
        self.lyrics.set_lyrics([], "")
        if self.btn_font_dec:
            self.btn_font_dec.setVisible(False)
        if self.btn_font_inc:
            self.btn_font_inc.setVisible(False)
        self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video_view.show()
        self._resize_video()
        url = QUrl(playable_path) if is_url else QUrl.fromLocalFile(playable_path)
        self.video_player.setLoops(1)
        if self.video_player.source() != url:
            self.video_player.setSource(url)
        self.video_player.setPosition(0)
        if self.ctl.state == "playing":
            self.video_player.play()
        else:
            self.video_player.pause()
        self.overlay.raise_()

    def _on_video_error(self, error, error_string=""):
        if not self.video_player:
            return
        # If an error occurred with a background video, try advancing to the next one
        if not self._is_song_video:
            QTimer.singleShot(500, lambda: self._refresh_background_video(advance=True))

    def _video_status(self, status):
        if not self.video_player:
            return
        if status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
            self._resize_video()
            QTimer.singleShot(60, self._resize_video)
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            if not self._is_song_video:
                QTimer.singleShot(500, lambda: self._refresh_background_video(advance=True))
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            if not self._is_song_video:
                self.video_player.setPosition(0)
                self.video_player.play()
            else:
                self.video_player.pause()

    def _update_lyrics(self, position, _duration):
        if not self._is_song_video:
            self.lyrics.set_position(position)
        elif self.video_player and self.ctl.state == "playing":
            target_ms = int(position * 1000)
            cur_ms = self.video_player.position()
            drift_limit = 2000 if self._is_song_url else 250
            if abs(cur_ms - target_ms) > drift_limit:
                self.video_player.setPosition(target_ms)
            if self.video_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.video_player.play()

    def _format_song_title(self, song):
        if not song:
            return ""
        title = song.get("title") or song.get("filename") or ""
        artist = song.get("artist") or ""
        full = f"{title} — {artist}" if (artist and artist.strip() and artist.lower() not in title.lower()) else title
        num = song.get("song_number")
        if not num and hasattr(self.ctl, "db") and song.get("id"):
            num = self.ctl.db.get_song_number(song["id"])
            if num:
                song["song_number"] = num
        if num:
            return f"#{num} - {full}"
        return full

    def _split_song_banner(self, song) -> tuple[str, str]:
        if not song:
            return "", ""
        title = song.get("title") or song.get("filename") or ""
        artist = song.get("artist") or ""
        full = f"{title} - {artist}" if (artist and artist.strip() and artist.lower() not in title.lower()) else title
        num = song.get("song_number")
        if not num and hasattr(self.ctl, "db") and song.get("id"):
            num = self.ctl.db.get_song_number(song["id"])
            if num:
                song["song_number"] = num
        num_str = f"{int(num):04d}" if num else ""
        return num_str, full

    def _toggle_banner_mode(self):
        self._banner_mode = "next" if self._banner_mode == "now" else "now"
        self._render_banner()

    def _render_banner(self):
        is_active = self.ctl.state in ("playing", "paused", "loading")
        upcoming = self.ctl.queue.upcoming() if hasattr(self.ctl, "queue") else []
        if self._banner_mode == "now":
            self.banner.set_badge("Now")
            if self.ctl.current and is_active:
                num_str, full = self._split_song_banner(self.ctl.current)
                self.banner.set_entry(num_str, full, "#ffffff")
            else:
                self.banner.set_entry("", "Select a song", "#ffd6e0")
        else:
            self.banner.set_badge("Next")
            if upcoming:
                nxt = upcoming[0].song
                num_str, full = self._split_song_banner(nxt)
                q_count = len(upcoming)
                suffix = f" ({q_count} queued)"
                self.banner.set_entry(num_str, f"{full or 'Queued song'}{suffix}", "#ffffff")
            else:
                self.banner.set_entry("", "No reserved songs", "#ffd6e0")

    def _update_next_song(self):
        self._render_banner()

    def _update_queue_status(self):
        self._queued_count = len(self.ctl.queue.upcoming()) if hasattr(self.ctl, "queue") else 0
        if self.remote and hasattr(self.remote, "connected_devices"):
            try:
                self._devices_count = self.remote.connected_devices()
            except Exception:
                pass
        if self.remote_panel:
            self.remote_panel.set_status(self._queued_count, self._devices_count)

    def _sync_display(self):
        upcoming = self.ctl.queue.upcoming() if hasattr(self.ctl, "queue") else []
        is_active = self.ctl.state in ("playing", "paused", "loading")
        if self.ctl.current and is_active:
            if self._is_video_song(self.ctl.current):
                self._is_song_video = True
                self.lyrics.setVisible(True)
                self.lyrics.set_lyrics([], "")
                if self.btn_font_dec:
                    self.btn_font_dec.setVisible(False)
                if self.btn_font_inc:
                    self.btn_font_inc.setVisible(False)
            else:
                self._is_song_video = False
                self.lyrics.setVisible(True)
                if self.btn_font_dec:
                    self.btn_font_dec.setVisible(True)
                if self.btn_font_inc:
                    self.btn_font_inc.setVisible(True)
                if self.video:
                    self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
                num = self.ctl.current.get("song_number")
                if not num and hasattr(self.ctl, "db") and self.ctl.current.get("id"):
                    num = self.ctl.db.get_song_number(self.ctl.current["id"])
                self.lyrics.set_song_info(self.ctl.current.get("title") or self.ctl.current.get("filename") or "",
                                         self.ctl.current.get("artist") or "",
                                         num)
                self.lyrics.set_lyrics(self.ctl.current_lyrics, self.ctl.current_lyrics_message)
                self.lyrics.set_position(self.ctl.engine.position)
        else:
            if not upcoming or self.ctl.state == "stopped":
                self.lyrics.set_song_info("", "", None)
                self._is_song_video = False
                self.lyrics.setVisible(True)
                if self.btn_font_dec:
                    self.btn_font_dec.setVisible(True)
                if self.btn_font_inc:
                    self.btn_font_inc.setVisible(True)
                if self.video:
                    self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
                self.lyrics.set_lyrics([], "Select a song")
        self._render_banner()
        self._update_queue_status()

    def _on_state_changed(self, state):
        if state == "stopped":
            was_song_video = self._is_song_video
            self._sync_display()
            if self.video_player:
                if was_song_video:
                    self.video_player.stop()
                self._is_song_video = False
                self._is_song_url = False
                self._refresh_background_video()
            self.controls.setVisible(True)
        elif state == "paused":
            if self.video_player:
                self.video_player.pause()
            self.controls.setVisible(True)
        elif state == "playing":
            if self.video_player:
                if self._is_song_video:
                    if self.video_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                        self.video_player.play()
                elif self.video_player.source().isValid():
                    if self.video_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                        self.video_player.play()
        elif state == "loading":
            if self.video_player and self._is_song_video:
                self.video_player.pause()
                self.video_player.setPosition(0)
            self.controls.setVisible(True)
        self._update_queue_status()

    def _on_queue_changed(self):
        self._sync_display()

    def _on_song_changed(self, song):
        if song:
            self._banner_mode = "now"
            self._banner_timer.start(10000)
            num_str, full = self._split_song_banner(song)
            self.banner.set_badge("Now")
            self.banner.set_entry(num_str, full, "#ffffff")
            self._update_queue_status()
            self._update_queue_status()
            num = song.get("song_number")
            if not num and hasattr(self.ctl, "db") and song.get("id"):
                num = self.ctl.db.get_song_number(song["id"])
            self.lyrics.set_song_info(song.get("title") or song.get("filename") or "",
                                     song.get("artist") or "",
                                     num)
            if self._is_video_song(song):
                self._play_song_video(song)
            else:
                self._is_song_video = False
                self.lyrics.setVisible(True)
                if self.btn_font_dec:
                    self.btn_font_dec.setVisible(True)
                if self.btn_font_inc:
                    self.btn_font_inc.setVisible(True)
                if self.video:
                    self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
                self._refresh_background_video(advance=True)
        else:
            self._sync_display()

    def _on_lyrics_changed(self, lyrics, msg):
        if self._is_song_video:
            return
        upcoming = self.ctl.queue.upcoming() if hasattr(self.ctl, "queue") else []
        is_active = self.ctl.state in ("playing", "paused", "loading")
        if not is_active and (not upcoming or self.ctl.state == "stopped"):
            self.lyrics.set_lyrics([], "Select a song")
        else:
            self.lyrics.set_lyrics(lyrics, msg)

    def set_remote_status(self, queued, devices):
        self._queued_count = queued
        self._devices_count = devices
        if self.remote_panel:
            self.remote_panel.set_status(queued, devices)

    def _bg(self):
        # Kept as a harmless compatibility target for older saved layouts;
        # the background control is no longer displayed.
        pass

    def _resize_video(self):
        if not self.video_view or not self.video:
            return
        vp = self.video_view.viewport()
        vp_w = vp.width() if vp else self.video_view.width()
        vp_h = vp.height() if vp else self.video_view.height()
        width = max(1, vp_w, self.video_view.width(), self.width())
        height = max(1, vp_h, self.video_view.height(), self.height())
        if self.video_view.scene():
            self.video_view.scene().setSceneRect(0, 0, width, height)
        self.video_view.setSceneRect(0, 0, width, height)
        self.video.setPos(0, 0)
        self.video.setSize(QSizeF(width, height))

    def _refresh_background_video(self, advance=False):
        if not self.video_player or self._is_song_video:
            return
        folder = self.settings.get("karaoke_video_folder") or ""
        files = get_cached_folder_videos(folder)
        if not files:
            self.video_player.stop()
            self.video_view.hide()
            return

        is_playing = (self.video_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)

        # If only 1 video exists and it is already playing, keep playing smoothly without restarting
        if len(files) == 1 and is_playing:
            return

        if advance or self._video_index < 0:
            self._video_index = (self._video_index + 1) % len(files)
        else:
            self._video_index %= len(files)

        chosen_file = files[self._video_index]
        video_file = get_playable_video_fast(chosen_file, auto_transcode_async=True)

        url = QUrl.fromLocalFile(video_file)
        if self.video_player.source() == url and is_playing:
            return

        if self.video:
            self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        self.video_view.show()
        self.video_player.setLoops(QMediaPlayer.Loops.Infinite)
        if self.video_player.source() != url:
            self.video_player.setSource(url)
        self.video_player.play()
        self.overlay.raise_()

    def _size(self, d):
        self.lyrics.set_font_size(self.lyrics.font_size + d); self.settings.set("karaoke_font_size", self.lyrics.font_size)

    def toggle_fullscreen(self):
        w = self.window()
        w.showNormal() if w.isFullScreen() else w.showFullScreen()
        self.controls.setVisible(True)
        self._resize_video()
        QTimer.singleShot(60, self._resize_video)
        QTimer.singleShot(200, self._resize_video)

    def open_fullscreen(self):
        w = self.window()
        w.showFullScreen()
        self.show()
        self.controls.setVisible(True)
        self._sync_display()
        if not self._is_song_video:
            self._refresh_background_video()
        self._resize_video()
        QTimer.singleShot(60, self._resize_video)
        QTimer.singleShot(200, self._resize_video)

    def open_windowed(self):
        w = self.window()
        if w.isFullScreen():
            w.showNormal()
        self.show()
        self.controls.setVisible(True)
        self._sync_display()
        if not self._is_song_video:
            self._refresh_background_video()
        self._resize_video()
        QTimer.singleShot(60, self._resize_video)
        QTimer.singleShot(200, self._resize_video)

    def _layout_song_menu(self):
        if getattr(self, "song_menu", None):
            margin_x = int(self.width() * 0.10)
            margin_top = int(self.height() * 0.05)
            w = max(320, self.width() - 2 * margin_x)
            h = max(240, int(self.height() * 0.65))
            h = min(h, max(240, self.height() - 2 * margin_top))
            self.song_menu.setGeometry((self.width() - w) // 2, margin_top, w, h)

    def showEvent(self, event):
        super().showEvent(event)
        self._layout_song_menu()
        self._resize_video()
        QTimer.singleShot(0, self._resize_video)
        QTimer.singleShot(60, self._resize_video)
        QTimer.singleShot(200, self._resize_video)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._layout_song_menu()
            self._resize_video()
            QTimer.singleShot(60, self._resize_video)
            QTimer.singleShot(200, self._resize_video)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_song_menu()
        self._resize_video()
        QTimer.singleShot(0, self._resize_video)

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._layout_song_menu()
            self.song_menu.open_menu()
        elif k == Qt.Key.Key_F1: self.settings_requested.emit()
        elif k == Qt.Key.Key_F11: self.toggle_fullscreen()
        elif k == Qt.Key.Key_Escape:
            if self.song_menu.isVisible():
                self.song_menu.close_menu()
                return
            w = self.window()
            if w.isFullScreen():
                w.showNormal()
            else:
                self.settings_requested.emit()
        elif k == Qt.Key.Key_Space: self.ctl.toggle_play_pause()
        elif k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal): self._size(6)
        elif k == Qt.Key.Key_Minus: self._size(-6)
        else: super().keyPressEvent(e)
