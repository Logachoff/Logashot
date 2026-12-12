""": контроль переноса пина; fake QPA не эмулирует WM_DPICHANGED."""

import json
import os
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QImage, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

ROOT = Path(os.environ.get("LOGA_DS21_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))

import canvas as canvas_mod
import overlay as overlay_mod
import settings
from overlay import CaptureOverlay
from pin import PinWindow


class FakeScreen:
    def __init__(self, name, logical, dpr, color):
        self.name = name
        self._geometry = QRect(*logical)
        self._dpr = dpr
        width = round(logical[2] * dpr)
        height = round(logical[3] * dpr)
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        marker = QColor("#ff00ff") if name == "A" else QColor("#00ffff")
        marker_size = max(12, round(20 * dpr))
        painter = QPainter(image)
        painter.fillRect(0, 0, marker_size, marker_size, marker)
        painter.fillRect(width - marker_size, height - marker_size,
                         marker_size, marker_size, marker)
        painter.end()
        self.color = QColor(color)
        self.marker = marker
        self.pixmap = QPixmap.fromImage(image)
        self.pixmap.setDevicePixelRatio(dpr)
        self.grab_calls = 0

    def geometry(self):
        return self._geometry

    def availableGeometry(self):
        return self._geometry

    def devicePixelRatio(self):
        return self._dpr

    def grabWindow(self, handle):
        assert handle == 0
        self.grab_calls += 1
        return QPixmap(self.pixmap)


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    application.setQuitOnLastWindowClosed(False)
    return application


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, app):
    (tmp_path / "portable").touch()
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    settings.reset_store()
    settings.set_watermark_enabled(False)
    settings.mark_pin_hint_shown()
    settings.set_panel_mode(settings.MODE_CTRL)
    monkeypatch.setattr(overlay_mod, "_force_foreground", lambda widget: None)
    monkeypatch.setattr(canvas_mod.storage, "shot_dir", lambda home: tmp_path)
    monkeypatch.setattr(canvas_mod.storage, "latest_shot", lambda folder: None)
    yield tmp_path
    settings.reset_store()
    for widget in QApplication.topLevelWidgets():
        if widget.isVisible():
            widget.hide()


def screens():
    return [
        FakeScreen("A", (0, 0, 800, 600), 1.0, "#305070"),
        FakeScreen("B", (800, 0, 1280, 720), 1.5, "#703050"),
    ]


class JournalPinWindow(PinWindow):
    def __init__(self, overlay):
        super().__init__(overlay)
        self.journal = []

    def _record(self, event_name, event):
        screen = QGuiApplication.screenAt(self.geometry().center())
        self.journal.append({
            "event": event_name,
            "geometry": list(self.geometry().getRect()),
            "frameGeometry": list(self.frameGeometry().getRect()),
            "screen": screen.name if screen is not None and hasattr(screen, "name") else None,
            "screen_dpr": screen.devicePixelRatio() if screen is not None else None,
            "widget_dpr": self.devicePixelRatioF(),
            "zoom": self._zoom,
            "offset": list(self._offset),
            "snapshot_size": [self._snapshot.width(), self._snapshot.height()],
            "snapshot_dpr": self._snapshot.devicePixelRatio(),
            "minimum_size": [self.minimumWidth(), self.minimumHeight()],
            "selection": self._selection,
            "objects": len(self._objects),
            "history": len(self._history._undo),
        })

    def moveEvent(self, event):
        self._record("move", event)
        super().moveEvent(event)

    def resizeEvent(self, event):
        self._record("resize", event)
        super().resizeEvent(event)


def drag_to(pin, target):
    local = QPointF(30, 5)
    global_pos = QPointF(target[0] + 30, target[1] + 5)
    event = QMouseEvent(QEvent.Type.MouseMove, local, global_pos,
                        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(pin, event)


def test_synthetic_pin_a_b_a_b_journal_has_no_code_level_growth(monkeypatch, isolated):
    pair = screens()
    monkeypatch.setattr(QGuiApplication, "screens", lambda: pair)
    monkeypatch.setattr(QGuiApplication, "screenAt",
                        lambda point: pair[0] if pair[0].geometry().contains(point) else pair[1])
    monkeypatch.setattr(QGuiApplication, "primaryScreen", lambda: pair[0])
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: QPoint(100, 100)))
    overlay = CaptureOverlay()
    overlay._snapshot = pair[0].pixmap
    overlay._snapshot_origin = QPoint(0, 0)
    overlay._screen = (0, 0, 800, 600)
    overlay._selection = (100, 100, 400, 300)
    overlay._objects = [{"type": "frame", "rect": (120, 120, 100, 80),
                         "color": "#ff0000"}]
    pin = JournalPinWindow(overlay)
    pin.setGeometry(50, 50, 600, 450)
    pin._header_h = 100
    pin._zoom = 0.75
    pin._offset = (20.0, 30.0)
    pin.show()
    pin._fade.stop()
    pin.setWindowOpacity(1.0)
    initial = (pin.width(), pin.height(), pin._zoom, pin._offset,
               pin._selection, pin._objects, pin._history)
    try:
        press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(30, 5), QPointF(80, 55),
                            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(pin, press)
        for target in ((1000, 80), (60, 60), (1100, 100)):
            drag_to(pin, target)
        release = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(30, 5), QPointF(1130, 105),
                              Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                              Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(pin, release)
        assert (pin.width(), pin.height(), pin._zoom, pin._offset,
                pin._selection, pin._objects, pin._history) == initial
        assert pin.isVisible()
        journal_path = os.environ.get("LOGA_DS21_JOURNAL")
        if journal_path:
            Path(journal_path).write_text(json.dumps({
                "model": "fake QPA; no Windows WM_DPICHANGED synthesis",
                "screens": [{"name": screen.name,
                             "logical": list(screen.geometry().getRect()),
                             "dpr": screen.devicePixelRatio(),
                             "source_size": [screen.pixmap.width(), screen.pixmap.height()],
                             "source_dpr": screen.pixmap.devicePixelRatio()}
                            for screen in pair],
                "events": pin.journal,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        pin.close()
        overlay.close()
