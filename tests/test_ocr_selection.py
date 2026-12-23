"""Выделение под OCR: рамка, бело-голубая дымка, скан-полоса.

Проверяем то, что видит человек: дымка не прячет текст под выделением, рамка
лежит снаружи выделения, а после отпускания рамка держится до результата
распознавания и гаснет. В кадр для распознавания ничего из превью не попадает.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import canvas
import theme
from overlay import CaptureOverlay


class _StubClipboard:
    """Буфер обмена тесты не трогают."""

    def __init__(self):
        self.text = None

    def setText(self, text):
        self.text = text


class _GuiProxy:
    def __init__(self, real, clipboard):
        self._real = real
        self._clipboard = clipboard

    def clipboard(self):
        return self._clipboard

    def __getattr__(self, name):
        return getattr(self._real, name)

SELECTION = (10, 10, 400, 300)
OCR_RECT = (100, 100, 200, 100)


@pytest.fixture
def overlay(monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(canvas, "QGuiApplication",
                        _GuiProxy(QGuiApplication, _StubClipboard()))
    ov = CaptureOverlay()
    pm = QPixmap(800, 600)
    pm.fill(QColor("#ffffff"))
    ov._snapshot = pm
    ov._screen = (0, 0, 800, 600)
    ov._snapshot_origin = QPoint(0, 0)
    ov._selection = SELECTION
    ov._finish = lambda: None  # без fade и закрытия окна
    ov._toasts = []
    ov._show_toast = ov._toasts.append
    yield ov
    ov._clear_ocr_hold()


def _render(ov, rect=OCR_RECT, progress=None, dark_band=False, background="#ffffff"):
    """Отрисовать выделение под OCR на кадре и вернуть картинку."""
    img = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(background))
    painter = QPainter(img)
    if dark_band:
        painter.fillRect(120, 130, 160, 30, QColor("#000000"))  # «текст» под выделением
    if progress is None:
        ov._draft = {"type": "ocr", "rect": rect}
        ov._paint_draft(painter)
        ov._draft = None
    else:
        from PySide6.QtCore import QRect
        ov._paint_ocr_frame(painter, QRect(*rect), progress)
    painter.end()
    return img


def _ocr_drag(ov, points):
    ov._set_tool(None)
    ov._set_tool("ocr")
    assert ov._press_inside(points[0])
    for pos in points[1:]:
        ov._obj_drag_move(pos)
    ov._obj_drag_release(ov._drag_mode, points[-1])


def test_haze_is_transparent_and_keeps_text_readable(overlay):
    img = _render(overlay, dark_band=True)
    text = img.pixelColor(200, 145)  # «текст» под выделением
    assert text.red() < 70 and text.green() < 70 and text.blue() < 80, text.name()
    # чистый фон под дымкой: точка вне полос свечения (по 30 px у краёв) и
    # вне «текста» — там дымка должна оставаться почти прозрачной
    center = img.pixelColor(200, 165)
    assert 240 <= center.red() <= 252
    assert 245 <= center.green() <= 254
    assert center.blue() >= 250


def test_frame_is_accent_and_lies_outside_selection(overlay):
    img = _render(overlay)
    accent = QColor(theme.ACCENT)
    outside = img.pixelColor(OCR_RECT[0] - 1, OCR_RECT[1] + 50)
    assert abs(outside.red() - accent.red()) <= 4
    assert abs(outside.green() - accent.green()) <= 4
    assert abs(outside.blue() - accent.blue()) <= 4
    inside = img.pixelColor(OCR_RECT[0], OCR_RECT[1] + 50)
    assert inside.blue() > 200 and inside.red() > 150  # дымка, а не рамка


def test_frame_thickness_is_two_physical_pixels(overlay):
    img = _render(overlay)
    accent = QColor(theme.ACCENT)
    for offset in (1, 2):
        pixel = img.pixelColor(OCR_RECT[0] - offset, OCR_RECT[1] + 50)
        assert abs(pixel.red() - accent.red()) <= 6, offset
        assert abs(pixel.green() - accent.green()) <= 6, offset
    # дальше рамки — чистый фон (синий у акцента и у белого почти одинаковый,
    # поэтому сравниваем красный и зелёный)
    beyond = img.pixelColor(OCR_RECT[0] - 3, OCR_RECT[1] + 50)
    assert beyond.red() > 200 and beyond.green() > 200
    # рамка не залезает внутрь выделения: первый пиксель внутри — дымка
    inner = img.pixelColor(OCR_RECT[0], OCR_RECT[1] + 50)
    assert abs(inner.red() - accent.red()) > 100


def test_white_ring_hugs_the_frame_on_dark(overlay):
    """Вариант A: снаружи рамки — тонкое белое кольцо в 1 физ. px. На тёмном
    фоне оно светлее рамки и светлее фона, на светлом невидимо."""
    img = _render(overlay, background="#10141F")
    accent = QColor(theme.ACCENT)
    frame = img.pixelColor(OCR_RECT[0] - 2, OCR_RECT[1] + 50)
    ring = img.pixelColor(OCR_RECT[0] - 3, OCR_RECT[1] + 50)
    beyond = img.pixelColor(OCR_RECT[0] - 4, OCR_RECT[1] + 50)
    assert abs(frame.red() - accent.red()) <= 6
    assert ring.red() > frame.red() + 10
    assert ring.red() > beyond.red() + 20


def test_scan_band_moves_down(overlay):
    """Полоса идёт сверху вниз: на 0.42 она накрывает верхнюю точку, на 0.6 —
    нижнюю. Точки взяты вне полос свечения, чтобы мерить только полосу."""
    early = _render(overlay, progress=0.42)
    late = _render(overlay, progress=0.6)
    top, bottom = (200, 140), (200, 160)
    assert early.pixelColor(*top).red() < early.pixelColor(*bottom).red() - 5
    assert late.pixelColor(*bottom).red() < late.pixelColor(*top).red() - 5


def test_hold_survives_until_the_band_finishes_its_pass(overlay, monkeypatch):
    """Рамка и плашка ждут, пока скан-полоса добежит до конца прохода."""
    calls = []
    monkeypatch.setattr(overlay, "_recognize_region", lambda rect: calls.append(rect))
    _ocr_drag(overlay, [(150, 120), (260, 180)])
    assert len(calls) == 1
    assert overlay._ocr_hold is not None
    overlay._on_ocr_finished("текст")
    # результат пришёл, но полоса ещё бежит: рамка на месте, плашки нет
    assert overlay._ocr_hold is not None
    assert not overlay._toasts
    QTest.qWait(int(theme.OCR_BAND_PERIOD * 1000) + 200)
    assert overlay._ocr_hold is None
    assert overlay._toasts  # тост пришёл вместе с гашением рамки


def test_result_after_frame_dropped_shows_toast_at_once(overlay, monkeypatch):
    """Рамку уже сняли новым выделением — ждать нечего, тост сразу."""
    monkeypatch.setattr(overlay, "_recognize_region", lambda rect: None)
    _ocr_drag(overlay, [(150, 120), (260, 180)])
    overlay._set_tool(None)
    overlay._set_tool("ocr")
    assert overlay._press_inside((160, 130))
    assert overlay._ocr_hold is None
    overlay._on_ocr_finished("текст")
    assert overlay._toasts


def test_new_drag_drops_previous_hold(overlay, monkeypatch):
    monkeypatch.setattr(overlay, "_recognize_region", lambda rect: None)
    _ocr_drag(overlay, [(150, 120), (260, 180)])
    assert overlay._ocr_hold is not None
    overlay._set_tool(None)
    overlay._set_tool("ocr")
    assert overlay._press_inside((160, 130))
    assert overlay._ocr_hold is None  # новое выделение — старая рамка снята


def test_preview_never_touches_the_snapshot(overlay):
    before = overlay._snapshot.toImage().copy()
    _render(overlay)
    assert overlay._snapshot.toImage() == before  # OCR получает чистый кадр
