""": палитра аннотаций — шесть пресетов и обводка белых фигур."""

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import theme
from overlay import CaptureOverlay
from panel import ColorPopup


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    application.setQuitOnLastWindowClosed(False)
    return application


@pytest.fixture(scope="module")
def overlay(app):
    ov = CaptureOverlay()
    pm = QPixmap(800, 600)
    pm.fill(QColor(theme.BG))
    ov._snapshot = pm
    ov._screen = (0, 0, 800, 600)
    ov._snapshot_origin = QPoint(0, 0)
    ov._selection = (10, 10, 400, 300)
    yield ov


def _dark_pixels(img):
    return sum(1 for y in range(img.height()) for x in range(img.width())
               if img.pixelColor(x, y).lightness() < 90)


def test_palette_has_six_presets():
    spec = ColorPopup._swatches_spec()
    assert [hexv for hexv, _ in spec] == [
        theme.ANN_RED, theme.ANN_ORANGE, theme.ANN_GREEN,
        theme.ANN_BLUE, theme.ANN_DARK, theme.ANN_WHITE,
    ]
    labels = [tip for _, tip in spec]
    assert len(labels) == 6 and all(labels) and len(set(labels)) == 6


def test_popup_builds_and_selects(app):
    popup = ColorPopup(None)
    assert len(popup._swatches) == 6
    popup.set_color(theme.ANN_WHITE)
    assert popup._swatches[theme.ANN_WHITE].isChecked()
    assert not popup._swatches[theme.ANN_RED].isChecked()


def test_is_light_only_for_white():
    assert theme.is_light(theme.ANN_WHITE)
    for hexv in (theme.ANN_RED, theme.ANN_ORANGE, theme.ANN_GREEN,
                 theme.ANN_BLUE, theme.ANN_DARK):
        assert not theme.is_light(hexv), hexv


def test_outline_pen_only_for_light_colors(overlay):
    assert overlay._outline_pen(theme.ANN_WHITE, 2) is not None
    assert overlay._outline_pen(theme.ANN_RED, 2) is None


def _render_badge(overlay, color_hex):
    img = QImage(60, 60, QImage.Format.Format_ARGB32)
    img.fill(QColor(theme.BG))
    painter = QPainter(img)
    overlay._paint_num(painter, {"type": "num", "pos": (30, 30), "radius": 14,
                                 "color": color_hex, "value": 1})
    painter.end()
    return _dark_pixels(img)


def test_white_badge_gets_dark_outline(overlay):
    assert _render_badge(overlay, theme.ANN_WHITE) > 0


def test_red_badge_has_no_dark_outline(overlay):
    assert _render_badge(overlay, theme.ANN_RED) == 0


def test_white_arrow_gets_outline(overlay):
    img = QImage(120, 60, QImage.Format.Format_ARGB32)
    img.fill(QColor(theme.BG))
    painter = QPainter(img)
    overlay._paint_arrow(painter, {"type": "arrow", "color": theme.ANN_WHITE,
                                   "width": 4,
                                   "pts": [(10, 30), (60, 20), (110, 30)]})
    painter.end()
    assert _dark_pixels(img) > 0


def test_white_text_gets_outline(overlay):
    img = QImage(200, 60, QImage.Format.Format_ARGB32)
    img.fill(QColor(theme.BG))
    painter = QPainter(img)
    overlay._paint_text(painter, {"type": "text", "color": theme.ANN_WHITE,
                                  "size": 20, "pos": (10, 10), "text": "Тест"})
    painter.end()
    assert _dark_pixels(img) > 0


def test_white_frame_gets_outline(overlay):
    img = QImage(120, 80, QImage.Format.Format_ARGB32)
    img.fill(QColor(theme.BG))
    painter = QPainter(img)
    overlay._paint_frame(painter, {"type": "frame", "color": theme.ANN_WHITE,
                                   "rect": (10, 10, 100, 60)})
    painter.end()
    assert _dark_pixels(img) > 0
