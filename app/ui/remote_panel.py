from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QVBoxLayout, QWidget


class _PhoneCounterWidget(QWidget):
    """Smartphone icon displaying the number of connected remote devices."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._count = 0
        self.setFixedSize(46, 68)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def set_count(self, count: int):
        val = max(0, int(count or 0))
        if val != self._count:
            self._count = val
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        body = QRectF(3, 3, self.width() - 6, self.height() - 6)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1.2))
        p.setBrush(QColor("#171920"))
        p.drawRoundedRect(body, 7, 7)

        screen = QRectF(body.left() + 4, body.top() + 7, body.width() - 8, body.height() - 20)
        grad = QLinearGradient(screen.topLeft(), screen.bottomLeft())
        grad.setColorAt(0.0, QColor("#ea7352"))
        grad.setColorAt(1.0, QColor("#cf7b16"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawRoundedRect(screen, 2, 2)

        # Home button
        btn_r = 2.6
        p.setBrush(QColor("#d5d9e0"))
        p.drawEllipse(QRectF(body.center().x() - btn_r, body.bottom() - 8.5, btn_r * 2, btn_r * 2))

        # Device count
        p.setPen(QColor("#ffffff"))
        f = QFont("Segoe UI", 16, QFont.Weight.Bold)
        p.setFont(f)
        p.drawText(screen, Qt.AlignmentFlag.AlignCenter, str(self._count))


class RemotePanel(QWidget):
    def __init__(self, url, compact=False, parent=None):
        super().__init__(parent)
        self._compact = compact
        self.qr = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        qr_size = 134 if compact else 180
        self.qr.setFixedSize(qr_size, qr_size)
        self.qr.setStyleSheet("background:white; padding:6px; border-radius:6px;")
        self.phone_counter = _PhoneCounterWidget(self) if compact else None

        title = QLabel("Phone remote")
        title.setObjectName("h2")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.address = QLabel(url.rstrip('/') if compact else f"Scan to browse and queue songs:\n{url}")
        self.address.setWordWrap(True)
        self.address.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status = QLabel("Queued: 0 · Devices: 0")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)

        if compact:
            self.setFixedWidth(234)
            title.hide()
            self.status.hide()
            self.address.setStyleSheet("font-size:12px;font-weight:700;color:#ffffff;background:transparent;")
            shadow = QGraphicsDropShadowEffect(self.address)
            shadow.setBlurRadius(8)
            shadow.setColor(QColor(0, 0, 0, 220))
            shadow.setOffset(0, 1)
            self.address.setGraphicsEffect(shadow)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4) if compact else lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(4 if compact else 6)
        lay.addWidget(title)
        if compact and self.phone_counter is not None:
            top_row = QHBoxLayout()
            top_row.setContentsMargins(0, 0, 0, 0)
            top_row.setSpacing(8)
            top_row.addWidget(self.phone_counter, 0, Qt.AlignmentFlag.AlignBottom)
            top_row.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignRight)
            lay.addLayout(top_row)
        else:
            lay.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.address, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.status)
        self._make_qr(url)

    def set_status(self, queued, devices):
        self.status.setText(f"Queued: {queued} · Devices: {devices}")
        if self.phone_counter is not None:
            self.phone_counter.set_count(devices)

    def _make_qr(self, text):
        try:
            import qrcode
            matrix = qrcode.QRCode(box_size=5, border=4)
            matrix.add_data(text); matrix.make(fit=True)
            cells = matrix.get_matrix()
            scale = 5
            image = QImage(len(cells) * scale, len(cells) * scale, QImage.Format.Format_RGB32)
            image.fill(QColor("white"))
            painter = QPainter(image); painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor("black"))
            for y, row in enumerate(cells):
                for x, dark in enumerate(row):
                    if dark: painter.drawRect(x * scale, y * scale, scale, scale)
            painter.end()
            size = self.qr.width() - 12
            self.qr.setPixmap(QPixmap.fromImage(image).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                                               Qt.TransformationMode.FastTransformation))
        except Exception:
            self.qr.setText("QR unavailable")
