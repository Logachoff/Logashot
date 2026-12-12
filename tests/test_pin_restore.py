""" R06: возврат состояния A и запрет затирания активного B."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication

ROOT = Path(os.environ.get("LOGA_DS18_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))

import overlay as overlay_mod
import settings
from history import History
from overlay import CaptureOverlay


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _pixmap(color):
    pixmap = QPixmap(640, 480)
    pixmap.fill(QColor(*color))
    return pixmap


def _pin_state():
    return SimpleNamespace(
        _snapshot=_pixmap((200, 10, 20)),
        _selection=(30, 40, 300, 200),
        _objects=[{"type": "frame", "rect": (50, 60, 100, 80), "color": "#f00"}],
        _history=History(),
        _scale_percent=75,
        _ann_color="#12ab34",
        _saved_path=Path("temp-A.png"),
        _mosaicked=object(),
        _blur_dirty=True,
        _snapshot_origin=QPoint(-100, 50),
        _screen=(10, 20, 640, 480),
    )


def _active_overlay():
    overlay = CaptureOverlay()
    overlay._snapshot = _pixmap((10, 20, 200))
    overlay._snapshot_origin = QPoint(1920, -30)
    overlay._screen = (0, 0, 1280, 720)
    overlay._selection = (500, 50, 200, 100)
    overlay._objects = [{"type": "text", "pos": (510, 60), "text": "B", "size": 20,
                         "color": "#f00", "rect": (510, 60, 80, 30)}]
    overlay._history = History()
    overlay._scale_percent = 50
    overlay._ann_color = "#abcdef"
    overlay._saved_path = Path("temp-B.png")
    overlay._mosaicked = object()
    overlay._blur_dirty = False
    overlay.setGeometry(QRect(1900, -50, 1280, 720))
    return overlay


def test_restore_returns_exact_a_state_and_geometry(monkeypatch, app):
    pin = _pin_state()
    overlay = _active_overlay()
    monkeypatch.setattr(overlay_mod, "_force_foreground", lambda widget: None)
    monkeypatch.setattr(settings, "panel_mode", lambda: settings.MODE_CTRL)
    try:
        assert overlay.restore_from(pin) is True
        assert overlay._snapshot is pin._snapshot
        assert overlay._selection == pin._selection
        assert overlay._objects is pin._objects
        assert overlay._history is pin._history
        assert overlay._scale_percent == 75
        assert overlay._ann_color == "#12ab34"
        assert overlay._saved_path == pin._saved_path
        assert overlay._mosaicked is pin._mosaicked
        assert overlay._blur_dirty is True
        assert overlay._snapshot_origin == QPoint(-100, 50)
        assert overlay._screen == (10, 20, 640, 480)
        assert overlay.geometry() == QRect(-90, 70, 640, 480)
    finally:
        overlay.close()


def test_restore_rejects_active_b_before_any_mutation(monkeypatch, app):
    pin = _pin_state()
    overlay = _active_overlay()
    overlay.show()
    state = {
        "snapshot": overlay._snapshot,
        "origin": overlay._snapshot_origin,
        "screen": overlay._screen,
        "selection": overlay._selection,
        "objects": overlay._objects,
        "history": overlay._history,
        "scale": overlay._scale_percent,
        "color": overlay._ann_color,
        "saved": overlay._saved_path,
        "mosaicked": overlay._mosaicked,
        "dirty": overlay._blur_dirty,
        "geometry": overlay.geometry(),
        "closing": overlay._closing,
        "opacity": overlay.windowOpacity(),
    }
    monkeypatch.setattr(overlay_mod, "_force_foreground", lambda widget: None)
    try:
        assert overlay.restore_from(pin) is False
        assert overlay.isVisible()
        assert overlay._snapshot is state["snapshot"]
        assert overlay._snapshot_origin == state["origin"]
        assert overlay._screen == state["screen"]
        assert overlay._selection == state["selection"]
        assert overlay._objects is state["objects"]
        assert overlay._history is state["history"]
        assert overlay._scale_percent == state["scale"]
        assert overlay._ann_color == state["color"]
        assert overlay._saved_path == state["saved"]
        assert overlay._mosaicked is state["mosaicked"]
        assert overlay._blur_dirty is state["dirty"]
        assert overlay.geometry() == state["geometry"]
        assert overlay._closing == state["closing"]
        assert overlay.windowOpacity() == state["opacity"]
    finally:
        overlay.close()
