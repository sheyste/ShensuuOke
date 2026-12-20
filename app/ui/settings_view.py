from __future__ import annotations
import os
from app.version import __version__
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)


class AudioSettingsView(QWidget):
    def __init__(self, db, settings, ctl, parent=None):
        super().__init__(parent)
        self.settings, self.ctl = settings, ctl
        title = QLabel("Audio Settings"); title.setObjectName("h1")
        self.dev = QComboBox(); self.dev.setMinimumWidth(380)
        self.current = QLabel(); self.current.setObjectName("muted")
        apply_b, test_b, refresh_b = QPushButton("Use this device"), QPushButton("Test output (440 Hz tone)"), QPushButton("Refresh")
        r = QHBoxLayout(); r.addWidget(self.dev, 1); r.addWidget(refresh_b); r.addWidget(apply_b)
        box = QGroupBox("Output device"); bl = QVBoxLayout(box); bl.addLayout(r); bl.addWidget(self.current); bl.addWidget(test_b)

        lay = QVBoxLayout(self); lay.addWidget(title); lay.addWidget(box); lay.addStretch(1)
        refresh_b.clicked.connect(self.refresh_devices); apply_b.clicked.connect(self._apply); test_b.clicked.connect(self._test)
        self.refresh_devices()

    def refresh_devices(self):
        self.dev.clear(); self.dev.addItem("System default", None)
        try:
            import sounddevice as sd
            for i, d in enumerate(sd.query_devices()):
                if d["max_output_channels"] > 0:
                    self.dev.addItem(f"{d['name']}  (#{i})", i)
        except Exception as e:
            self.dev.addItem(f"Devices unavailable: {e}", None)
        saved = self.settings.get("audio_device")
        for i in range(self.dev.count()):
            if self.dev.itemData(i) == saved: self.dev.setCurrentIndex(i)
        self.current.setText(f"Currently using: {self.ctl.device_name()}")

    def _apply(self):
        if self.ctl.set_output_device(self.dev.currentData()):
            self.current.setText(f"Currently using: {self.ctl.device_name()}")

    def _test(self):
        if self.ctl.state == "playing":
            QMessageBox.information(self, "Test output", "Stop playback first."); return
        self.ctl.stop(); self.ctl.engine.test_tone(1.0)


def pick_fast_directory(parent, title="Select folder", initial_dir=""):
    """Fast directory picker that avoids Windows Explorer freezing on folders with thousands of files.

    Uses Qt's directory mode with ShowDirsOnly and DontUseNativeDialog to bypass Windows Shell
    audio property handlers and thumbnail generators that cause Windows File Explorer to freeze.
    """
    dialog = QFileDialog(parent, title, initial_dir or "")
    dialog.setFileMode(QFileDialog.FileMode.Directory)
    dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
    dialog.setOption(QFileDialog.Option.DontResolveSymlinks, True)
    dialog.setOption(QFileDialog.Option.DontUseCustomDirectoryIcons, True)
    dialog.setOption(QFileDialog.Option.DontUseNativeDialog, True)
    if dialog.exec() == QFileDialog.DialogCode.Accepted:
        selected = dialog.selectedFiles()
        if selected and selected[0]:
            return os.path.normpath(selected[0])
    return ""


class FolderListWidget(QListWidget):
    """QListWidget supporting drag-and-drop of folders directly from Windows File Explorer."""
    def __init__(self, on_folder_dropped=None, parent=None):
        super().__init__(parent)
        self.on_folder_dropped = on_folder_dropped
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                p = url.toLocalFile()
                if os.path.isdir(p):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                p = url.toLocalFile()
                if os.path.isdir(p) and self.on_folder_dropped:
                    self.on_folder_dropped(os.path.normpath(p))
            event.acceptProposedAction()


class AppSettingsView(QWidget):
    def __init__(self, db, settings, ctl, parent=None):
        super().__init__(parent)
        self.db, self.settings, self.ctl = db, settings, ctl
        self.w = None
        title = QLabel("Application Settings"); title.setObjectName("h1")

        # Karaoke background videos
        self.video_folder = QLineEdit(settings.get("karaoke_video_folder"))
        self.video_folder.setPlaceholderText("Optional folder containing karaoke background videos")
        video_browse = QPushButton("Browse")
        video_save = QPushButton("Save")
        video_row = QHBoxLayout(); video_row.addWidget(self.video_folder, 1); video_row.addWidget(video_browse); video_row.addWidget(video_save)
        video_box = QGroupBox("Karaoke background videos")
        video_layout = QVBoxLayout(video_box)
        video_layout.addWidget(QLabel("Folder containing karaoke background videos."))
        video_layout.addLayout(video_row)

        # YouTube Karaoke
        self.yt_api_key = QLineEdit(settings.get("youtube_api_key") or "")
        self.yt_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.yt_api_key.setPlaceholderText("Enter YouTube Data API v3 key")
        yt_toggle = QPushButton("Show")
        yt_toggle.setCheckable(True)
        yt_save = QPushButton("Save")
        yt_row = QHBoxLayout()
        yt_row.addWidget(self.yt_api_key, 1)
        yt_row.addWidget(yt_toggle)
        yt_row.addWidget(yt_save)
        yt_box = QGroupBox("YouTube Karaoke")
        yt_layout = QVBoxLayout(yt_box)
        yt_hint = QLabel("Used on the remote to search YouTube karaoke when 5 or fewer local results match.")
        yt_hint.setObjectName("muted")

        self.yt_cookies_browser = QComboBox()
        self.yt_cookies_browser.addItem("None (no browser cookies)", "")
        for browser in ("firefox", "chrome", "edge", "brave", "opera", "vivaldi"):
            self.yt_cookies_browser.addItem(browser.capitalize(), browser)
        saved_browser = (settings.get("youtube_cookies_browser") or "").strip().lower()
        for i in range(self.yt_cookies_browser.count()):
            if self.yt_cookies_browser.itemData(i) == saved_browser:
                self.yt_cookies_browser.setCurrentIndex(i)
                break

        self.yt_cookies_file = QLineEdit(settings.get("youtube_cookies_file") or "")
        self.yt_cookies_file.setPlaceholderText("Optional path to cookies.txt (if browser cookies fail)")
        yt_cookies_browse = QPushButton("Browse")

        cookies_row = QHBoxLayout()
        cookies_row.addWidget(QLabel("Cookies browser:"))
        cookies_row.addWidget(self.yt_cookies_browser)
        cookies_row.addWidget(self.yt_cookies_file, 1)
        cookies_row.addWidget(yt_cookies_browse)

        yt_layout.addWidget(yt_hint)
        yt_layout.addLayout(yt_row)
        yt_layout.addLayout(cookies_row)

        # Library folders
        self.folder_input = QLineEdit()
        self.folder_input.setPlaceholderText("Enter or paste folder path (e.g. D:\\Karaoke Songs)")
        self.folder_input.returnPressed.connect(self._add_from_input)

        self.add_b = QPushButton("Add folder…")
        self.add_b.setToolTip("Browse and select a folder with fast directory picker")
        self.add_b.clicked.connect(self._add)

        self.add_direct_b = QPushButton("Add")
        self.add_direct_b.setToolTip("Add folder from the path entered above")
        self.add_direct_b.clicked.connect(self._add_from_input)

        input_row = QHBoxLayout()
        input_row.addWidget(self.folder_input, 1)
        input_row.addWidget(self.add_b)
        input_row.addWidget(self.add_direct_b)

        self.folders = FolderListWidget(on_folder_dropped=self._add_folder_path)

        tip_label = QLabel("💡 Tip: You can also drag & drop folders directly from File Explorer into the list above.")
        tip_label.setObjectName("muted")

        self.rm_b = QPushButton("Remove folder")
        self.clean_b = QPushButton("Clean missing songs")
        self.clean_b.setToolTip("Permanently purge database entries for files no longer on disk")
        self.scan_b = QPushButton("Rescan library")
        btn_row = QHBoxLayout()
        btn_row.addWidget(self.rm_b)
        btn_row.addWidget(self.clean_b)
        btn_row.addStretch()
        btn_row.addWidget(self.scan_b)

        box = QGroupBox("Library folders (removing a folder never deletes files)")
        bl = QVBoxLayout(box)
        bl.addLayout(input_row)
        bl.addWidget(self.folders)
        bl.addWidget(tip_label)
        bl.addLayout(btn_row)

        self.info = QLabel(f"ShensuuOke v{__version__}  •  Database: schema v{db.version}"); self.info.setObjectName("muted")
        lay = QVBoxLayout(self); lay.addWidget(title); lay.addWidget(video_box); lay.addWidget(yt_box); lay.addWidget(box, 1); lay.addWidget(self.info)
        self.rm_b.clicked.connect(self._rm); self.clean_b.clicked.connect(self._clean_missing); self.scan_b.clicked.connect(self._rescan)
        video_browse.clicked.connect(self._browse_video_folder); video_save.clicked.connect(self._save_video_folder)
        yt_toggle.toggled.connect(self._toggle_yt_key_visibility); yt_save.clicked.connect(self._save_yt_api_key)
        yt_cookies_browse.clicked.connect(self._browse_yt_cookies_file)
        self.refresh()

    def refresh(self):
        self.folders.clear(); self.folders.addItems(self.db.library_folders())

    def _add_from_input(self):
        p = self.folder_input.text().strip()
        if not p:
            return
        if not os.path.isdir(p):
            QMessageBox.warning(self, "Invalid Folder", f"The folder does not exist:\n{p}")
            return
        self.folder_input.clear()
        self._add_folder_path(os.path.normpath(p))

    def _add_folder_path(self, path):
        if not path or not os.path.isdir(path):
            return
        p = os.path.normpath(path)
        existing = [os.path.normpath(f) for f in self.db.library_folders()]
        if p in existing:
            self.info.setText(f"Folder already in library: {p}")
            return
        self.db.add_library_folder(p)
        self.refresh()
        self._run("folder", [p])

    def _add(self):
        start = self.folder_input.text().strip()
        p = pick_fast_directory(self, "Add library folder", start)
        if p:
            self._add_folder_path(p)

    def _rm(self):
        it = self.folders.currentItem()
        if it:
            folder_path = it.text()
            self.db.remove_library_folder(folder_path)
            folder_songs = self.db.get_path_map(folder_path)
            if folder_songs:
                self.db.remove_songs([s["id"] for s in folder_songs.values()])
            self.refresh()
            self.ctl.library_changed.emit()
            self.info.setText(f"Removed folder from library: {folder_path}")

    def _clean_missing(self):
        from app.library import scanner
        scanner.refresh_missing(self.db)
        count = self.db.purge_missing_songs()
        self.ctl.library_changed.emit()
        self.info.setText(f"Cleaned {count} missing song(s) from database.")
        QMessageBox.information(self, "Clean Missing Songs",
                                f"Cleaned {count} missing song(s) from the library database.")

    def _rescan(self):
        self._run("rescan", [])

    def _browse_video_folder(self):
        path = pick_fast_directory(self, "Select karaoke background video folder", self.video_folder.text())
        if path:
            self.video_folder.setText(path)

    def _save_video_folder(self):
        path = self.video_folder.text().strip()
        if path and not os.path.isdir(path):
            QMessageBox.warning(self, "Background videos", "That folder does not exist.")
            return
        self.settings.set("karaoke_video_folder", path)
        if path:
            from app.services.video_optimizer import prewarm_background_folder
            prewarm_background_folder(path)
        self.info.setText("Karaoke background video folder saved.")

    def _toggle_yt_key_visibility(self, checked: bool):
        self.yt_api_key.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password)
        sender = self.sender()
        if isinstance(sender, QPushButton):
            sender.setText("Hide" if checked else "Show")

    def _browse_yt_cookies_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select YouTube cookies.txt", self.yt_cookies_file.text(), "Text files (*.txt);;All files (*)"
        )
        if path:
            self.yt_cookies_file.setText(os.path.normpath(path))

    def _save_yt_api_key(self):
        key = self.yt_api_key.text().strip()
        browser = self.yt_cookies_browser.currentData() or ""
        cookies_file = self.yt_cookies_file.text().strip()
        if cookies_file and not os.path.isfile(cookies_file):
            QMessageBox.warning(self, "YouTube Karaoke", f"Cookies file does not exist:\n{cookies_file}")
            return
        self.settings.set("youtube_api_key", key)
        self.settings.set("youtube_cookies_browser", browser)
        self.settings.set("youtube_cookies_file", cookies_file)
        self.info.setText("YouTube settings saved." if key else "YouTube API key cleared (settings saved).")

    def _run(self, mode, paths):
        from app.services.scan_worker import ScanWorker
        if self.w and self.w.isRunning():
            self.info.setText("A scan is already running…")
            return
        self._set_buttons_enabled(False)
        self.w = ScanWorker(self.db, mode, paths, self)
        self.w.progress.connect(lambda n, p: self.info.setText(f"Scanning… {n}: {os.path.basename(p)}"))
        self.w.finished_scan.connect(self._scan_done)
        self.w.failed.connect(lambda e: (self._set_buttons_enabled(True), QMessageBox.warning(self, "Scan failed", e)))
        self.info.setText("Scanning…")
        self.w.start()

    def _set_buttons_enabled(self, enabled: bool):
        for b in (self.add_b, self.add_direct_b, self.rm_b, self.clean_b, self.scan_b):
            b.setEnabled(enabled)
        self.folder_input.setEnabled(enabled)

    def _scan_done(self, res):
        self._set_buttons_enabled(True)
        self.info.setText(res.summary())
        self.ctl.library_changed.emit()
        if res.errors:
            box = QMessageBox(QMessageBox.Icon.Warning, "Some files had problems",
                              f"{len(res.errors)} file(s) could not be imported or read. They are listed below.", parent=self)
            box.setDetailedText("\n".join(f"{p}\n    → {m}" for p, m in res.errors))
            box.exec()
