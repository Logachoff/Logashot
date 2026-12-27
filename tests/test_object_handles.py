""": auto-select после постановки, 4 угловые ручки у
прямоугольных инструментов, плавающая кнопка цвета.

Холст — оверлей без показа окна: снапшот сгенерирован, рамка выделения
задана, драги вызываются как у мыши. Координаты виджета и кадра совпадают
(окно стоит в (0,0) кадра), поэтому позиции кнопки цвета проверяются
напрямую.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

import annotations as ann
import canvas as canvas_mod
import pin as pin_mod
import theme
from overlay import CaptureOverlay

SELECTION = (10, 10, 400, 300)
RECT = (40, 40, 160, 120)  # рамка объектов в тестах


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _blank_overlay(app):
    ov = CaptureOverlay()
    ov.setGeometry(0, 0, 800, 600)  # виджет = кадр: _to_view тождественен
    pm = QPixmap(800, 600)
    pm.fill(QColor(theme.BG))
    ov._snapshot = pm
    ov._screen = (0, 0, 800, 600)
    ov._snapshot_origin = QPoint(0, 0)
    ov._selection = SELECTION
    ov._objects = []
    ov._selected = None
    ov._finish = lambda: None
    return ov


@pytest.fixture
def ov(app):
    widget = _blank_overlay(app)
    yield widget
    widget.close()


def _place(ov, tool, start=(40, 40), end=(200, 160)):
    """Постановка инструментом: press внутри рамки, драг, отпускание."""
    ov._set_tool(None)
    ov._set_tool(tool)
    assert ov._press_inside(start)
    ov._obj_drag_move(end)
    ov._obj_drag_release(ov._drag_mode, end)


def _place_marker(ov):
    ov._set_tool(None)
    ov._set_tool("marker")
    assert ov._press_inside((40, 40))
    for pos in ((80, 60), (120, 50), (160, 90)):
        ov._obj_drag_move(pos)
    ov._obj_drag_release(ov._drag_mode, (160, 90))


def _place_click(ov, tool, pos):
    """Клик-постановка (текст открывает поле ввода, номер ставится сразу)."""
    ov._set_tool(None)
    ov._set_tool(tool)
    assert ov._press_inside(pos)
    ov._obj_drag_release(ov._drag_mode, pos)


def _place_text(ov, pos=(60, 60)):
    _place_click(ov, "text", pos)
    editor, _, _ = ov._text_editor
    editor.setText("тест")
    ov._commit_text()


def _mouse(ov, kind, pos):
    """Настоящее событие мыши в точке (как в test_canvas_v02)."""
    event = QMouseEvent(kind, QPointF(*pos),
                        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier)
    {
        QEvent.Type.MouseButtonPress: ov.mousePressEvent,
        QEvent.Type.MouseMove: ov.mouseMoveEvent,
        QEvent.Type.MouseButtonRelease: ov.mouseReleaseEvent,
    }[kind](event)


# --- Часть 1. : свежий объект выбран сразу после постановки ---

@pytest.mark.parametrize("tool", ["arrow", "blur", "hl", "frame"])
def test_drag_placement_selects_new_object(ov, tool):
    _place(ov, tool)
    assert len(ov._objects) == 1
    assert ov._selected == 0  # ручки видны без клика


def test_marker_placement_selects_new_object(ov):
    _place_marker(ov)
    assert ov._objects[0]["type"] == "marker"
    assert ov._selected == 0


@pytest.mark.parametrize("tool", ["num", "text"])
def test_click_placement_selects_new_object(ov, tool):
    if tool == "text":
        _place_text(ov)
    else:
        _place_click(ov, tool, (100, 100))
    assert len(ov._objects) == 1
    assert ov._selected == 0


def test_press_outside_fresh_object_starts_next_placement(ov):
    """Свежий выбор не перехватывает следующий драг: press вне объекта и
    его ручек снимает выбор, начинается постановка следующего объекта,
    а предыдущий остаётся на месте."""
    _place(ov, "frame")
    first = dict(ov._objects[0])
    assert ov._selected == 0
    _mouse(ov, QEvent.Type.MouseButtonPress, (250, 200))
    assert ov._selected is None  # press в «молоко» снял выбор
    _mouse(ov, QEvent.Type.MouseMove, (380, 280))
    _mouse(ov, QEvent.Type.MouseButtonRelease, (380, 280))
    assert len(ov._objects) == 2
    assert ov._objects[0] == first  # предыдущий не сдвинулся и не изменился
    assert ov._objects[1]["type"] == "frame"
    assert ov._selected == 1  # и новый тоже выбран


def test_escape_clears_fresh_selection(ov):
    _place(ov, "arrow")
    assert ov._selected == 0
    ov._escape()
    assert ov._selected is None
    assert ov._color_chip.isHidden()  # кнопка цвета гаснет вместе с ручками


# --- Часть 2. : у hl/frame ровно 4 угловые ручки ---

@pytest.mark.parametrize("tool", ["hl", "frame"])
def test_rect_tools_have_four_corner_handles(ov, tool):
    _place(ov, tool)
    tol = ann.ANCHOR_HALF + 2
    corners = ann.rect_corners(RECT)
    assert len(corners) == 4
    for i, (cx, cy) in enumerate(corners):
        assert ann.hit_rect_corner(RECT, (cx + 1, cy - 1), tol) == i
        assert ov._press_selected_handles((cx, cy))  # ручка хватается
        ov._drag_mode = canvas_mod._DRAG_NONE


@pytest.mark.parametrize("tool", ["hl", "frame"])
def test_rect_tools_have_no_side_handles(ov, tool):
    _place(ov, tool)
    tol = ann.ANCHOR_HALF + 2
    x, y, w, h = RECT
    midpoints = ((x + w // 2, y), (x + w, y + h // 2),
                 (x + w // 2, y + h), (x, y + h // 2))
    for pos in midpoints:
        assert ann.hit_rect_corner(RECT, pos, tol) is None
        assert not ov._press_selected_handles(pos)  # press у края — не ресайз


def test_rect_corner_types():
    """4 угла — у всех прямоугольных объектов; у номера/стрелки/маркера нет."""
    for kind in ("hl", "frame", "blur", "text"):
        assert ann.has_rect_corners({"type": kind}), kind
    for kind in ("num", "marker", "arrow"):
        assert not ann.has_rect_corners({"type": kind}), kind


@pytest.mark.parametrize("tool", ["hl", "frame"])
@pytest.mark.parametrize("corner", [0, 1, 2, 3])
def test_corner_resize_keeps_opposite_corner(ov, tool, corner):
    _place(ov, tool)
    cx, cy = ann.rect_corners(RECT)[corner]
    target = (cx + (20 if corner in (1, 2) else -20),
              cy + (20 if corner in (2, 3) else -20))
    assert ov._press_selected_handles((cx, cy))
    ov._obj_drag_move(target)
    new = ov._objects[0]["rect"]
    assert ann.rect_corners(new)[corner] == target  # угол поехал за курсором
    opposite = (corner + 2) % 4
    assert ann.rect_corners(new)[opposite] == ann.rect_corners(RECT)[opposite]


@pytest.mark.parametrize("tool", ["hl", "frame"])
def test_corner_resize_respects_min_size(ov, tool):
    _place(ov, tool)
    assert ov._press_selected_handles((40, 40))  # левый верх
    ov._obj_drag_move((199, 159))  # тянем внутрь рамки, почти в угол ПН
    x, y, w, h = ov._objects[0]["rect"]
    assert (w, h) == (ann.MIN_RECT, ann.MIN_RECT)  # минимум соблюдён
    assert (x + w, y + h) == (200, 160)  # закреплённый ПН не сдвинулся


def test_num_keeps_single_bottom_right_corner(ov):
    """У номера — как было: один уголок BR, остальное не ручки."""
    _place_click(ov, "num", (100, 100))
    x, y, w, h = ann.object_rect(ov._objects[0])
    assert ov._press_selected_handles((x + w, y + h))
    ov._drag_mode = canvas_mod._DRAG_NONE
    assert not ov._press_selected_handles((x, y))
    assert not ann.has_rect_corners(ov._objects[0])


def test_selection_chrome_paints_four_corners(ov):
    """Отрисовка ручек hl/frame: 4 квадрата, без падений (кадр 400×300)."""
    _place(ov, "frame")
    pm = QPixmap(400, 300)
    pm.fill(QColor(theme.BG))
    painter = QPainter(pm)
    ov._paint_selection_chrome(painter, ov._objects[0])
    painter.end()
    assert len(ann.rect_corners(ov._objects[0]["rect"])) == 4


# --- Часть 3. : плавающая кнопка цвета ---

def test_chip_shown_outside_bbox_and_hidden_on_deselect(ov):
    _place(ov, "frame", (40, 60), (200, 160))  # 40 px плашка + 10 px зазор
    chip = ov._color_chip
    assert not chip.isHidden()
    x, y, w, _h = ov._objects[0]["rect"]
    assert chip.y() + chip.height() <= y - canvas_mod.CHIP_GAP  # снаружи, над bbox
    assert chip.x() + chip.width() <= x + w + 1  # по правому краю рамки
    ov._selected = None
    ov.update()
    assert chip.isHidden()  # снятие выбора гасит кнопку


def test_chip_flips_below_when_no_room_above(ov):
    _place(ov, "frame", (40, 20), (200, 120))
    chip = ov._color_chip
    _, y, _, h = ov._objects[0]["rect"]
    assert chip.y() >= y + h + canvas_mod.CHIP_GAP  # у верхнего края — под bbox


def test_chip_hidden_when_no_room_around(ov):
    """Объект почти во весь кадр — зазора нет ни сверху, ни снизу: кнопки нет,
    цвет остаётся на панели (условий)."""
    ov._objects = [{"type": "frame", "rect": (0, 0, 800, 600),
                    "color": theme.ANN_RED}]
    ov._selected = 0
    ov.update()
    assert ov._chip_place() is None
    assert ov._color_chip.isHidden()


def test_chip_only_for_colored_objects(ov):
    _place(ov, "blur")  # у блюра цвета нет
    assert ov._selected == 0 and ov._color_chip.isHidden()
    _place(ov, "hl")  # подсветка фиксированно жёлтая — тоже не цветная
    assert ov._selected == 1 and ov._color_chip.isHidden()
    _place(ov, "arrow")
    assert not ov._color_chip.isHidden()


def test_chip_click_opens_popup_and_recolor_updates_chip(ov):
    _place(ov, "frame")
    chip = ov._color_chip
    popup = ov._popups["color"]
    chip.click()
    assert not popup.isHidden()  # тот же попап цвета, привязанный к кнопке
    assert popup.x() <= chip.x() + chip.width()
    assert popup.x() + popup.width() >= chip.x()
    ov._on_color_chosen(theme.ANN_BLUE)
    assert ov._objects[0]["color"] == theme.ANN_BLUE  # объект перекрашен
    assert popup.isHidden()
    assert chip._color.name() == QColor(theme.ANN_BLUE).name()


def test_chip_works_in_pin_window(app):
    """Обе поверхности: в пин-окне кнопка считается через зум/смещение."""
    overlay = _blank_overlay(app)
    win = pin_mod.PinWindow(overlay)
    win.open()
    try:
        win._set_tool("frame")
        # в пин-окне драги идут в координатах виджета — переводим из кадра
        start, end = win._to_view((40, 60)), win._to_view((200, 160))
        assert win._press_inside(start)
        win._obj_drag_move(end)
        win._obj_drag_release(win._drag_mode, end)
        chip = win._color_chip
        assert win._selected == 0
        assert not chip.isHidden()
        rect = win._objects[0]["rect"]
        top = win._to_view((rect[0], rect[1]))[1]
        assert chip.y() + chip.height() <= top  # снаружи bbox, над рамкой
    finally:
        win.close()
