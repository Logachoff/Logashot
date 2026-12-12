""" R20: Delete/undo/redo завершают объектный drag без устаревших индексов."""

import os
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

ROOT = Path(os.environ.get("LOGA_DS18_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))

import blur
import canvas as canvas_mod
import settings
from overlay import CaptureOverlay


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_watermark(monkeypatch, app):
    monkeypatch.setattr(settings, "watermark_enabled", lambda: False)


def _pixmap():
    pixmap = QPixmap(640, 480)
    pixmap.fill(QColor(240, 240, 240))
    return pixmap


def _object(kind, x=40):
    if kind == "text":
        return {"type": "text", "pos": (x, 60), "text": "A", "size": 20,
                "color": "#f00", "rect": (x, 60, 80, 30)}
    if kind == "arrow":
        return {"type": "arrow", "pts": [(x, 60), (x + 40, 90), (x + 80, 120)],
                "color": "#f00", "width": 3}
    obj = {"type": kind, "rect": (x, 60, 80, 60)}
    if kind == "frame":
        obj["color"] = "#f00"
    return obj


def _canvas(kind="blur", count=2):
    overlay = CaptureOverlay()
    overlay._snapshot = _pixmap()
    overlay._snapshot_origin = QPoint(0, 0)
    overlay._screen = (0, 0, 640, 480)
    overlay._selection = (0, 0, 640, 480)
    for index in range(count):
        overlay._place_object(_object(kind, 40 + index * 150))
    return overlay


def _press_pos(obj):
    x, y, _, _ = obj["rect"]
    return (x + 2, y + 2) if obj["type"] == "frame" else (x + 20, y + 20)


def _command(overlay, command):
    if command == "delete":
        overlay._delete_selected()
    elif command == "undo":
        overlay._undo()
    else:
        overlay._redo()


def _assert_drag_reset(overlay):
    assert overlay._drag_mode == canvas_mod._DRAG_NONE
    assert overlay._drag_anchor is None
    assert overlay._drag_blur_idx is None
    assert overlay._blur_dirty is True


def _finish_safely(overlay):
    assert overlay._drag_mode == canvas_mod._DRAG_NONE
    assert overlay._drag_anchor is None
    assert overlay._drag_blur_idx is None
    remaining = deepcopy(overlay._objects)
    overlay._obj_drag_move((400, 300))
    overlay._obj_drag_release(overlay._drag_mode, (400, 300))
    image = overlay._render_final().toImage()
    assert not image.isNull()
    assert overlay._objects == remaining
    assert overlay._drag_mode == canvas_mod._DRAG_NONE
    assert overlay._drag_anchor is None
    assert overlay._drag_blur_idx is None


@pytest.mark.parametrize("kind", ["blur", "text", "frame"])
@pytest.mark.parametrize("command", ["delete", "undo", "redo"])
@pytest.mark.parametrize("count", [1, 2])
def test_commands_during_object_drag_reset_state(kind, command, count):
    overlay = _canvas(kind, count + int(command == "redo"))
    if command == "redo":
        overlay._undo()
    overlay._press_object(_press_pos(overlay._objects[0]))
    assert overlay._drag_mode == canvas_mod._DRAG_OBJ

    try:
        _command(overlay, command)
        _finish_safely(overlay)
    finally:
        overlay.close()


@pytest.mark.parametrize("command,key,modifiers", [
    ("delete", Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier),
    ("undo", Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier),
    ("redo", Qt.Key.Key_Z,
     Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier),
])
def test_each_command_has_real_qt_shortcut_path(command, key, modifiers):
    overlay = _canvas("blur", 2)
    if command == "redo":
        overlay._undo()
    overlay._press_object(_press_pos(overlay._objects[0]))
    overlay.show()
    overlay.activateWindow()
    overlay.setFocus()
    QApplication.processEvents()
    try:
        QTest.keyClick(overlay, key, modifiers)
        QApplication.processEvents()
        _finish_safely(overlay)
    finally:
        overlay.close()


def test_delete_during_corner_drag_resets_state():
    overlay = _canvas("frame", 1)
    x, y, width, height = overlay._objects[0]["rect"]
    assert overlay._press_selected_handles((x + width, y + height))
    assert overlay._drag_mode == canvas_mod._DRAG_CORNER
    overlay._delete_selected()
    _finish_safely(overlay)


def test_delete_during_arrow_anchor_drag_resets_state():
    overlay = _canvas("arrow", 1)
    assert overlay._press_selected_handles(overlay._objects[0]["pts"][0])
    assert overlay._drag_mode == canvas_mod._DRAG_ANCHOR
    overlay._delete_selected()
    _finish_safely(overlay)


@pytest.mark.parametrize("command", ["delete", "undo", "redo"])
def test_early_command_branch_still_cancels_object_drag(command):
    overlay = _canvas("blur", 0)
    overlay._drag_mode = canvas_mod._DRAG_OBJ
    overlay._drag_anchor = (0, (20, 20), False)
    overlay._drag_blur_idx = 0
    overlay._selected = None
    _command(overlay, command)
    _finish_safely(overlay)


def test_blur_cache_recomputed_after_delete(monkeypatch):
    overlay = _canvas("blur", 1)
    assert overlay._mosaic_source() is not None
    overlay._press_object(_press_pos(overlay._objects[0]))
    assert overlay._mosaic_source() is None
    calls = []
    real_mosaic = blur.mosaic_image

    def counted(*args, **kwargs):
        calls.append(args[1])
        return real_mosaic(*args, **kwargs)

    monkeypatch.setattr(blur, "mosaic_image", counted)
    overlay._delete_selected()
    assert overlay._mosaic_source() is None
    assert calls == []
    _finish_safely(overlay)

    overlay._undo()
    assert overlay._mosaic_source() is not None
    assert len(calls) == 1


def test_completed_drag_history_after_mid_drag_reset():
    overlay = _canvas("frame", 2)
    overlay._press_object(_press_pos(overlay._objects[0]))
    overlay._delete_selected()
    _assert_drag_reset(overlay)

    overlay._press_object(_press_pos(overlay._objects[0]))
    overlay._obj_drag_move((250, 180))
    overlay._obj_drag_release(overlay._drag_mode, (250, 180))
    moved = deepcopy(overlay._objects)
    overlay._undo()
    undone = deepcopy(overlay._objects)
    overlay._redo()
    assert overlay._objects == moved
    assert undone != moved
    _assert_drag_reset(overlay)
