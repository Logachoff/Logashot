"""У блюра и текста — тоже 4 угловые ручки.

Машинерия холста общая с hl/frame, поэтому проверяем именно то,
что зависит от типа: хит-тесты углов, ресайз каждым углом с закреплённым
противоположным, минимум MIN_RECT и то, что номер остался с одной ручкой.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

import annotations as ann
import canvas as canvas_mod
import theme
from overlay import CaptureOverlay

SELECTION = (10, 10, 400, 300)
RECT = (40, 40, 200, 120)  # рамка блюра в тестах (больше MIN_RECT)
TEXT_SIZE = 32  # кегль тестового текста: рамка заведомо выше минимума


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ov(app):
    widget = CaptureOverlay()
    widget.setGeometry(0, 0, 800, 600)  # виджет = кадр: _to_view тождественен
    pm = QPixmap(800, 600)
    pm.fill(QColor(theme.BG))
    widget._snapshot = pm
    widget._screen = (0, 0, 800, 600)
    widget._snapshot_origin = QPoint(0, 0)
    widget._selection = SELECTION
    widget._objects = []
    widget._selected = None
    widget._finish = lambda: None
    yield widget
    widget.close()


def _place(ov, tool, start=(40, 40), end=(240, 160)):
    """Постановка инструментом как мышью: press → драг → отпускание."""
    ov._set_tool(None)
    ov._set_tool(tool)
    assert ov._press_inside(start)
    ov._obj_drag_move(end)
    ov._obj_drag_release(ov._drag_mode, end)


def _text_object(ov, size=TEXT_SIZE):
    """Текстовая аннотация с измеренной рамкой (постановка не нужна)."""
    ov._objects = [{"type": "text", "pos": (60, 60), "text": "Текст аннотации",
                    "color": theme.ANN_RED, "size": size,
                    "rect": (60, 60, 1, 1)}]
    ov._measure_text(ov._objects[0])
    ov._selected = 0
    return ov._objects[0]


def _drag_corner(ov, rect, corner, target):
    """Взять объект за угол corner и потянуть в target."""
    assert ov._press_selected_handles(ann.rect_corners(rect)[corner])
    ov._obj_drag_move(target)
    ov._drag_mode = canvas_mod._DRAG_NONE


OUTWARD = {0: (-30, -30), 1: (30, -30), 2: (30, 30), 3: (-30, 30)}


# --- блюр ---

def test_blur_has_four_corner_handles(ov):
    _place(ov, "blur")
    rect = ov._objects[0]["rect"]
    assert rect == RECT
    tol = ann.ANCHOR_HALF + 2
    for i, (cx, cy) in enumerate(ann.rect_corners(rect)):
        assert ann.hit_rect_corner(rect, (cx + 1, cy + 1), tol) == i
        assert ov._press_selected_handles((cx, cy))
        ov._end_blur_drag()  # снять режим «блюр тащат»
        ov._drag_mode = canvas_mod._DRAG_NONE
    # боковых ручек нет: середины сторон — не ручки
    x, y, w, h = rect
    for pos in ((x + w // 2, y), (x + w, y + h // 2),
                (x + w // 2, y + h), (x, y + h // 2)):
        assert ann.hit_rect_corner(rect, pos, tol) is None
        assert not ov._press_selected_handles(pos)


@pytest.mark.parametrize("corner", [0, 1, 2, 3])
def test_blur_corner_resize_keeps_opposite(ov, corner):
    _place(ov, "blur")
    cx, cy = ann.rect_corners(RECT)[corner]
    dx, dy = OUTWARD[corner]
    _drag_corner(ov, RECT, corner, (cx + dx, cy + dy))
    new = ov._objects[0]["rect"]
    opposite = (corner + 2) % 4
    assert ann.rect_corners(new)[opposite] == ann.rect_corners(RECT)[opposite]
    assert new[2] > RECT[2] and new[3] > RECT[3]  # тянем наружу — рамка выросла


def test_blur_corner_resize_min_size(ov):
    _place(ov, "blur")
    # тянем левый верх далеко за правый низ: рамка упирается в минимум
    _drag_corner(ov, RECT, 0, (RECT[0] + RECT[2] + 10, RECT[1] + RECT[3] + 10))
    x, y, w, h = ov._objects[0]["rect"]
    assert (w, h) == (ann.MIN_RECT, ann.MIN_RECT)
    assert (x + w, y + h) == (RECT[0] + RECT[2], RECT[1] + RECT[3])


# --- текст ---

def test_text_has_four_corner_handles(ov):
    obj = _text_object(ov)
    rect = obj["rect"]
    assert rect[3] > ann.MIN_RECT  # кегль 32: минимум не мешает
    tol = ann.ANCHOR_HALF + 2
    for i, (cx, cy) in enumerate(ann.rect_corners(rect)):
        assert ann.hit_rect_corner(rect, (cx, cy), tol) == i
        assert ov._press_selected_handles((cx, cy))
        ov._drag_mode = canvas_mod._DRAG_NONE
    x, y, w, h = rect
    for pos in ((x + w // 2, y), (x + w, y + h // 2),
                (x + w // 2, y + h), (x, y + h // 2)):
        assert not ov._press_selected_handles(pos)  # боковых ручек нет


@pytest.mark.parametrize("corner", [0, 1, 2, 3])
def test_text_corner_resize_keeps_opposite(ov, corner):
    obj = _text_object(ov)
    rect, size = obj["rect"], obj["size"]
    cx, cy = ann.rect_corners(rect)[corner]
    dx, dy = OUTWARD[corner]
    _drag_corner(ov, rect, corner, (cx + dx, cy + dy))
    new = obj["rect"]
    opposite = (corner + 2) % 4
    assert ann.rect_corners(new)[opposite] == ann.rect_corners(rect)[opposite]
    assert obj["size"] > size  # наружу — кегль вырос


@pytest.mark.parametrize("corner", [0, 1, 2, 3])
def test_text_corner_resize_shrinks_toward_anchor(ov, corner):
    obj = _text_object(ov, size=64)
    rect, size = obj["rect"], obj["size"]
    cx, cy = ann.rect_corners(rect)[corner]
    dx, dy = OUTWARD[corner]
    _drag_corner(ov, rect, corner, (cx - dx // 2, cy - dy // 2))  # внутрь
    assert obj["size"] < size
    opposite = (corner + 2) % 4
    assert ann.rect_corners(obj["rect"])[opposite] == ann.rect_corners(rect)[opposite]


def test_text_resize_min_size_and_font_floor(ov):
    """Минимум — больший из MIN_RECT и высоты строки при минимальном кегле."""
    obj = _text_object(ov)
    _drag_corner(ov, obj["rect"], 2, (obj["rect"][0] + 4, obj["rect"][1] + 4))
    x, y, _w, h = obj["rect"]
    assert h >= ann.MIN_RECT  # минимум соблюдён
    assert obj["size"] >= ann.TEXT_MIN_SIZE  # кегль не упал ниже читаемого
    assert (x, y) == (60, 60)  # закреплён левый верх


def test_num_still_single_corner(ov):
    """Номер — круглый бейдж, у него по-прежнему одна ручка BR."""
    ov._set_tool(None)
    ov._set_tool("num")
    assert ov._press_inside((100, 100))
    ov._obj_drag_release(ov._drag_mode, (100, 100))
    obj = ov._objects[0]
    assert obj["type"] == "num"
    x, y, w, h = ann.object_rect(obj)
    assert ov._press_selected_handles((x + w, y + h))
    ov._drag_mode = canvas_mod._DRAG_NONE
    assert not ov._press_selected_handles((x, y))
    assert not ann.has_rect_corners(obj)


def test_text_blur_chrome_paints_without_error(ov):
    """Отрисовка 4 ручек блюра и текста не падает (кадр 400×300)."""
    obj = _text_object(ov)
    blur = {"type": "blur", "rect": RECT}
    pm = QPixmap(400, 300)
    pm.fill(QColor(theme.BG))
    painter = QPainter(pm)
    ov._paint_selection_chrome(painter, obj)
    ov._paint_selection_chrome(painter, blur)
    painter.end()
    assert len(ann.rect_corners(obj["rect"])) == 4
    assert len(ann.rect_corners(RECT)) == 4
