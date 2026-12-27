""" R19: cancelled не позволяет переиспользовать prepared pin."""

import os
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QRect, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import QApplication

ROOT = Path(os.environ.get("LOGA_DS18_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))

import main
from overlay import CaptureOverlay


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _pixmap(color):
    pixmap = QPixmap(320, 240)
    pixmap.fill(QColor(*color))
    return pixmap


class FakeHotkey(QObject):
    triggered = Signal()
    quiet = Signal()

    def start(self):
        pass

    def stop(self):
        pass


class FakeTray:
    def __init__(self, *args, **kwargs):
        pass

    def show(self):
        pass

    def geometry(self):
        return QRect(0, 0, 20, 20)


class FakeClipboard:
    def setPixmap(self, pixmap):
        pass


class FakePin(QObject):
    def __init__(self, overlay):
        super().__init__()
        self.source_snapshot = overlay._snapshot
        self.source_selection = overlay._selection
        self.source_objects = overlay._objects
        self.opened = 0
        self.closed = 0
        self.deleted = 0

    def open(self):
        self.opened += 1

    def close(self):
        self.closed += 1
        return True

    def deleteLater(self):
        self.deleted += 1


def _cancel_via(overlay, path, monkeypatch, tmp_path):
    if path == "Esc":
        overlay.cancel()
    elif path == "Enter":
        monkeypatch.setattr(overlay, "_save_file", lambda pm: tmp_path / "enter.png")
        overlay._confirm()
    else:
        overlay._copy_to_clipboard()
    overlay._on_fade_finished()


@pytest.mark.parametrize("cancel_path", ["Esc", "Enter", "Ctrl+C"])
def test_cancelled_prepared_pin_is_closed_and_b_opens(
        cancel_path, monkeypatch, app, tmp_path):
    overlay = CaptureOverlay()
    overlay._selection = (10, 10, 200, 160)
    overlay._snapshot = _pixmap((200, 10, 20))
    overlay._objects = [{"type": "frame", "rect": (20, 20, 40, 40), "color": "#f00"}]
    overlay._show_toast = lambda *args: None
    pins = []

    def make_pin(source):
        pin = FakePin(source)
        pins.append(pin)
        return pin

    monkeypatch.setattr(main, "QApplication", lambda argv: app)
    monkeypatch.setattr(main, "CaptureOverlay", lambda: overlay)
    monkeypatch.setattr(main, "PinWindow", make_pin)
    monkeypatch.setattr(main, "_sync_autostart", lambda: None)
    monkeypatch.setattr(main.i18n, "install", lambda: "ru")
    monkeypatch.setattr(main, "_load_icon", lambda: QIcon())
    monkeypatch.setattr(main, "_load_tray_icon", lambda: QIcon())
    monkeypatch.setattr(main.QSystemTrayIcon, "isSystemTrayAvailable",
                        staticmethod(lambda: True))
    fake_hotkey = FakeHotkey()
    monkeypatch.setattr(main.hotkey_mod, "get_listener", lambda: fake_hotkey)
    monkeypatch.setattr(main, "TrayIcon", FakeTray)
    monkeypatch.setattr(main, "show_first_run", lambda tray_icon: None)
    monkeypatch.setattr(main, "_announce_startup", lambda *args: None)
    monkeypatch.setattr(main, "_tray_status", lambda tray: (1, "ok"))
    monkeypatch.setattr(main, "_log_startup", lambda *args: None)
    monkeypatch.setattr(QGuiApplication, "clipboard", lambda: FakeClipboard())

    def scenario():
        overlay._pin_action()
        assert len(pins) == 1
        first = pins[0]
        _cancel_via(overlay, cancel_path, monkeypatch, tmp_path)
        assert first.closed == 1
        assert first.deleted == 1

        overlay._snapshot = _pixmap((10, 20, 200))
        overlay._selection = (20, 30, 180, 140)
        overlay._objects = [{"type": "text", "pos": (30, 40), "text": "B", "size": 20,
                             "color": "#f00", "rect": (30, 40, 30, 20)}]
        overlay._pin_action()
        assert len(pins) == 2
        second = pins[1]
        assert second is not first
        assert second.source_snapshot is overlay._snapshot
        assert second.source_selection == overlay._selection
        assert second.source_objects is overlay._objects
        overlay.pinned.emit()
        assert second.opened == 1
        assert first.opened == 0

        overlay.cancelled.emit()
        assert second.closed == 0
        assert second.deleted == 0
        assert first.closed == 1
        assert first.deleted == 1
        return 0

    monkeypatch.setattr(QApplication, "exec", lambda self=None: scenario())
    assert main._run_app() == 0
