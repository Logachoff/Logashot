""": реальный pin → unpin → следующий захват без скрытого оверлея 1×1."""

import os
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QKeyEvent, QPixmap
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

ROOT = Path(os.environ.get("LOGA_DS21_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))

import canvas as canvas_mod
import main
import overlay as overlay_mod
import settings
from history import History
from overlay import CaptureOverlay
from pin import PinWindow
from tray import TrayIcon


class FakeScreen:
    def __init__(self, geometry=(100, 50, 800, 600)):
        self._geometry = QRect(*geometry)

    def geometry(self):
        return self._geometry

    def availableGeometry(self):
        return self._geometry

    def devicePixelRatio(self):
        return 1.0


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
    screen = FakeScreen()
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: QPoint(400, 300)))
    monkeypatch.setattr(QGuiApplication, "screenAt", lambda point: screen)
    monkeypatch.setattr(QGuiApplication, "primaryScreen", lambda: screen)
    yield tmp_path
    settings.reset_store()
    for widget in QApplication.topLevelWidgets():
        if widget.isVisible():
            widget.hide()


def make_overlay(tmp_path):
    overlay = CaptureOverlay()
    frame = QPixmap(800, 600)
    frame.fill(QColor("#315a70"))
    overlay._snapshot = frame
    overlay._snapshot_origin = QPoint(100, 50)
    overlay._screen = (0, 0, 800, 600)
    overlay._selection = (100, 80, 400, 300)
    overlay._objects = [{"type": "frame", "rect": (120, 100, 80, 60),
                         "color": "#ff3344"}]
    overlay._history = History()
    overlay._history.push([])
    overlay._scale_percent = 75
    overlay._ann_color = "#12ab34"
    overlay._saved_path = tmp_path / "A.png"
    overlay._saved_path.write_bytes(b"A")
    overlay._mosaicked = object()
    overlay._blur_dirty = False
    overlay.setGeometry(100, 50, 800, 600)
    overlay._show_toast = lambda *args, **kwargs: None
    return overlay


def finish_fade(widget):
    widget._fade.stop()
    widget._on_fade_finished()


def open_real_pin(overlay):
    pin = PinWindow(overlay)
    pin.open()
    pin._fade.stop()
    pin.setWindowOpacity(1.0)
    return pin


def full_pin_cycle(overlay):
    prepared, opened = [], []

    def prepare():
        prepared.append(PinWindow(overlay))

    def show():
        pin = prepared.pop()
        pin.open()
        pin._fade.stop()
        pin.setWindowOpacity(1.0)
        opened.append(pin)

    overlay.pin_started.connect(prepare)
    overlay.pinned.connect(show)
    overlay.show()
    overlay._pin_action()
    finish_fade(overlay)
    pin = opened[-1]
    overlay.pin_started.disconnect(prepare)
    overlay.pinned.disconnect(show)
    pin._pin_action()
    finish_fade(pin)
    return pin


def start_capture(overlay):
    if hasattr(main, "_start_capture"):
        main._start_capture(overlay, lambda text: None)
    elif not overlay.isVisible():
        overlay.start()


def start_b(overlay):
    calls = []
    original_start = overlay.start
    new_frame = QPixmap(800, 600)
    new_frame.fill(QColor("#803060"))
    screen = FakeScreen()

    def start():
        calls.append(True)
        original_start()

    overlay.start = start
    overlay._grab_desktop = lambda vg: QPixmap(new_frame)
    return calls, new_frame, screen


def test_real_pin_unpin_three_cycles_then_common_next_capture(app, isolated):
    overlay = make_overlay(isolated)
    original = {
        "snapshot": overlay._snapshot,
        "origin": overlay._snapshot_origin,
        "screen": overlay._screen,
        "selection": overlay._selection,
        "objects": overlay._objects,
        "history": overlay._history,
        "scale": overlay._scale_percent,
        "color": overlay._ann_color,
        "saved": overlay._saved_path,
        "mosaic": overlay._mosaicked,
        "dirty": overlay._blur_dirty,
        "geometry": overlay.geometry(),
    }
    close_calls = []
    original_close = PinWindow.close

    def counted_close(pin):
        close_calls.append(pin)
        return original_close(pin)

    PinWindow.close = counted_close
    pins = []
    try:
        for _ in range(3):
            pins.append(full_pin_cycle(overlay))
            assert overlay.isVisible()
            assert overlay.geometry() == original["geometry"]
            assert overlay._snapshot is original["snapshot"]
            assert overlay._snapshot_origin == original["origin"]
            assert overlay._screen == original["screen"]
            assert overlay._selection == original["selection"]
            assert overlay._objects is original["objects"]
            assert overlay._history is original["history"]
            assert overlay._scale_percent == original["scale"]
            assert overlay._ann_color == original["color"]
            assert overlay._saved_path == original["saved"]
            assert overlay._mosaicked is original["mosaic"]
            assert overlay._blur_dirty is original["dirty"]
            overlay._fade.stop()
            overlay.setWindowOpacity(1.0)
        assert len(close_calls) == 3
        assert all(not pin.isVisible() for pin in pins)

        calls, new_frame, screen = start_b(overlay)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(QGuiApplication, "screens", lambda: [screen])
            start_capture(overlay)
        assert calls == [True]
        assert overlay._snapshot.cacheKey() == new_frame.cacheKey()
        assert overlay._snapshot.cacheKey() != original["snapshot"].cacheKey()
        assert overlay.geometry() == QRect(100, 50, 800, 600)
        assert overlay._objects == [] and overlay._objects is not original["objects"]
        assert overlay._selection is None
        start_capture(overlay)
        assert calls == [True], "активный B по-прежнему защищён от повторного входа"
    finally:
        PinWindow.close = original_close
        for pin in pins:
            pin.close()
        overlay.close()


def test_real_pin_unpin_then_tray_activation_starts_exactly_once(app, isolated):
    overlay = make_overlay(isolated)
    pin = full_pin_cycle(overlay)
    tray = None
    try:
        calls, new_frame, screen = start_b(overlay)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(QGuiApplication, "screens", lambda: [screen])
            tray = TrayIcon(QIcon(),
                            on_capture=lambda: start_capture(overlay),
                            on_settings=lambda: None, on_quit=lambda: None)
            tray._handle_activation(QSystemTrayIcon.ActivationReason.Trigger)
        assert calls == [True]
        assert overlay._snapshot.cacheKey() == new_frame.cacheKey()
        assert overlay.geometry() == QRect(100, 50, 800, 600)
    finally:
        if tray is not None:
            tray.deleteLater()
        pin.close()
        overlay.close()


def test_unpin_with_active_b_keeps_pin_a_and_b_untouched(app, isolated):
    overlay = make_overlay(isolated)
    pin = open_real_pin(overlay)
    overlay.hide()
    frame_b = QPixmap(800, 600)
    frame_b.fill(QColor("#1020aa"))
    objects_b = [{"type": "num", "pos": (200, 200), "value": 2,
                  "color": "#fff", "radius": 20}]
    history_b = History()
    overlay._snapshot = frame_b
    overlay._snapshot_origin = QPoint(300, 200)
    overlay._screen = (0, 0, 800, 600)
    overlay._selection = (20, 30, 300, 200)
    overlay._objects = objects_b
    overlay._history = history_b
    overlay._scale_percent = 50
    overlay.setGeometry(300, 200, 800, 600)
    overlay.show()
    close_calls = []
    original_close = pin.close
    pin.close = lambda: close_calls.append(True) or original_close()
    try:
        pin._pin_action()
        finish_fade(pin)
        assert close_calls == []
        assert pin.isVisible()
        assert pin.windowOpacity() == 1.0
        assert pin._closing is None
        assert overlay.isVisible()
        assert overlay._snapshot.cacheKey() == frame_b.cacheKey()
        assert overlay._snapshot_origin == QPoint(300, 200)
        assert overlay._screen == (0, 0, 800, 600)
        assert overlay._selection == (20, 30, 300, 200)
        assert overlay._objects is objects_b
        assert overlay._history is history_b
        assert overlay._scale_percent == 50
        assert overlay.geometry() == QRect(300, 200, 800, 600)
    finally:
        pin.close()
        overlay.close()


def test_pin_close_then_next_capture(app, isolated):
    overlay = make_overlay(isolated)
    pin = open_real_pin(overlay)
    overlay.hide()
    try:
        pin._finish()
        finish_fade(pin)
        assert not pin.isVisible()
        calls, new_frame, screen = start_b(overlay)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(QGuiApplication, "screens", lambda: [screen])
            start_capture(overlay)
        assert calls == [True]
        assert overlay._snapshot.cacheKey() == new_frame.cacheKey()
    finally:
        pin.close()
        overlay.close()


@pytest.mark.parametrize("exit_path", ["esc", "enter", "copy"])
def test_normal_exit_without_unpin_then_next_capture(exit_path, app, isolated):
    overlay = make_overlay(isolated)
    overlay.show()
    if exit_path == "enter":
        overlay._save_file = lambda pm: isolated / "enter.png"
        overlay._confirm()
    elif exit_path == "copy":
        overlay._copy_to_clipboard()
    else:
        overlay._escape()
    finish_fade(overlay)
    try:
        assert not overlay.isVisible()
        calls, new_frame, screen = start_b(overlay)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(QGuiApplication, "screens", lambda: [screen])
            start_capture(overlay)
        assert calls == [True]
        assert overlay._snapshot.cacheKey() == new_frame.cacheKey()
        assert overlay._objects == []
    finally:
        overlay.close()


def test_escape_closes_only_pin(app, isolated):
    overlay = make_overlay(isolated)
    pin = open_real_pin(overlay)
    try:
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                      Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(pin, event)
        finish_fade(pin)
        assert not pin.isVisible()
        assert not overlay.isVisible()
    finally:
        pin.close()
        overlay.close()
