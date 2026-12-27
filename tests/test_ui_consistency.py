"""Пять регрессий синхронизации и отрисовки UI в 0.10.0."""

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QFontMetrics, QPixmap
from PySide6.QtWidgets import QApplication

import overlay
import panel
import settings
import theme
import tray
from pin import PinWindow


@pytest.fixture
def capture(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    (tmp_path / "portable").touch()
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    settings.reset_store()
    settings.mark_pin_hint_shown()
    settings.set_watermark_enabled(False)
    monkeypatch.setattr(overlay, "_virtual_geometry", lambda: QRect(0, 0, 1200, 680))
    monkeypatch.setattr(overlay, "_force_foreground", lambda w: None)
    w = overlay.CaptureOverlay()
    for method in ("show", "raise_", "activateWindow"):
        monkeypatch.setattr(w, method, lambda: None)
    monkeypatch.setattr(w, "_collect_windows", lambda vg: [])
    monkeypatch.setattr(w, "_grab_desktop", lambda vg: QPixmap(vg.size()))
    w.setGeometry(0, 0, 1200, 680)
    w._screen = (0, 0, 1200, 680)
    w._selection = (80, 120, 200, 200)
    w._snapshot_origin = QPoint()
    w._snapshot = QPixmap(1200, 680)
    w._snapshot.fill(QColor("white"))
    w._panel.fit_width(1188)
    w._panel.move(80, 540)
    w._panel.show()
    yield w
    w._fade.stop()
    w.close()
    settings.reset_store()
    app.processEvents()


@pytest.fixture
def pin(capture):
    capture._on_color_chosen(theme.ANN_BLUE)
    capture._on_scale_chosen(75)
    p = PinWindow(capture)
    p._fit_header(1188)
    p.resize(1100, 660)
    p._place_header()
    p._update_scrollbars()
    yield p
    p.close()


def check_scale(w, scale):
    assert w._scale_percent == scale
    assert w._panel.button("resize")._badge == f"{scale}%"
    w._toggle_popup("resize")
    popup = w._popups["resize"]
    assert [n for n, b in popup._options.items() if b.isChecked()] == [scale]
    assert w._render_final().width() == 200
    assert w._scaled_for_file(w._render_final()).width() == 2*scale
    popup.hide()


def test_scale_pin_from_capture(pin):
    check_scale(pin, 75)


def test_scale_from_pin(capture, pin):
    pin._on_scale_chosen(50)
    assert capture.restore_from(pin)
    check_scale(capture, 50)
    check_scale(pin, 50)


def test_new_capture_resets_badge_and_tiles(capture, pin):
    capture.start()
    capture._selection = (80, 120, 200, 200)
    check_scale(capture, 100)
    check_scale(pin, 75)


@pytest.mark.parametrize("source", ["tray", "capture", "pin"])
def test_mode_is_exclusive_before_and_after_repeat(source, capture, pin):
    if source == "tray":
        controls = tray.create_settings_window()
    else:
        w = capture if source == "capture" else pin
        w._toggle_popup("settings")
        controls = w._popups["settings"]
    for key in ("ctrl", "ctrl", "immediate", "immediate"):
        controls._modes[key].click()
        assert settings.panel_mode() == key
        assert [k for k, b in controls._modes.items() if b.isChecked()] == [key]
    controls.close()
    if source == "tray":
        controls = tray.create_settings_window()
    else:
        w._toggle_popup("settings")
    assert [k for k, b in controls._modes.items() if b.isChecked()] == ["immediate"]
    controls.close()


def check_color(w, color):
    w._toggle_popup("color")
    popup = w._popups["color"]
    assert [c for c, b in popup._swatches.items() if b.isChecked()] == [color]
    assert popup._color_name.text() == popup._swatches[color].toolTip().split(" — ")[0]
    assert w._panel.button("color")._fill_color == color
    popup.hide()


def test_color_handoff(capture, pin):
    check_color(pin, theme.ANN_BLUE)
    pin._on_color_chosen(theme.ANN_ORANGE)
    assert capture.restore_from(pin)
    check_color(capture, theme.ANN_ORANGE)


@pytest.mark.parametrize("source", ["capture", "pin"])
def test_palette_after_object_cancel_and_undo(source, capture, pin):
    w = capture if source == "capture" else pin
    w._objects = [{"type": "frame", "rect": (100, 150, 100, 60), "color": theme.ANN_GREEN}]
    w._selected = 0
    w.update()
    w._on_color_chip_clicked()
    popup = w._popups["color"]
    assert popup._swatches[theme.ANN_GREEN].isChecked()
    popup.hide()
    w._selected = None
    w.update()
    check_color(w, theme.ANN_BLUE)
    w._selected = 0
    w.update()
    check_color(w, theme.ANN_GREEN)
    w._toggle_popup("color")
    popup._swatches[theme.ANN_ORANGE].click()
    check_color(w, theme.ANN_ORANGE)
    assert w._objects[0]["color"] == theme.ANN_ORANGE
    w._undo()
    assert w._objects[0]["color"] == theme.ANN_GREEN
    w._selected = 0
    w.update()
    check_color(w, theme.ANN_GREEN)
    w._redo()
    assert w._objects[0]["color"] == theme.ANN_ORANGE
    check_color(w, theme.ANN_ORANGE)


@pytest.mark.parametrize("source", ["capture", "pin"])
def test_dark_swatch_has_contrast(source, capture, pin):
    w = capture if source == "capture" else pin
    w._on_color_chosen(theme.ANN_DARK)
    bar = w._panel
    image = bar.grab().toImage()
    center = bar.button("color").geometry().center()
    dpr = image.devicePixelRatio()
    x, y = round(center.x()*dpr), round(center.y()*dpr)
    assert image.pixelColor(x, y).name() == theme.ANN_DARK.lower()
    for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
        assert any(image.pixelColor(x+dx*i, y+dy*i).lightness() > 90
                   for i in range(1, round(11*dpr)))


@pytest.mark.parametrize("source", ["capture", "pin"])
@pytest.mark.parametrize("dpr", [1, 1.25, 1.5, 2])
@pytest.mark.parametrize("length", [200, 203])
def test_badge_uses_pixels_of_export(source, dpr, length, capture, pin):
    w = capture if source == "capture" else pin
    w._snapshot = QPixmap(round(1200*dpr), round(680*dpr))
    w._snapshot.setDevicePixelRatio(dpr)
    w._snapshot.fill(QColor("white"))
    w._selection = (80, 120, length, 200)
    if w is pin:
        w._zoom = .75
        w._offset = (10, 4)
    texts = []
    painter = SimpleNamespace(fontMetrics=lambda: QFontMetrics(w.font()),
                              setPen=lambda *a: None, setBrush=lambda *a: None,
                              drawRoundedRect=lambda *a: None,
                              drawText=lambda x, y, text: texts.append(text))
    w._paint_size_badge(painter)
    w._toggle_popup("resize", w._badge_rect)
    pm = w._render_final()
    assert pm.width() == round(length*dpr)
    assert pm.height() == round(200*dpr)
    expected = f"{pm.width()} × {pm.height()}"
    assert texts == [expected]
    assert expected in w._popups["resize"]._options[100].text()
    assert expected in w._popups["resize"]._dimensions.text()
    assert w._selection == (80, 120, length, 200)


@pytest.mark.parametrize("dpr", [1, 1.25, 1.5, 2])
@pytest.mark.parametrize("diameter,ring", [(15, None), (18, None), (22, None),
                                           (22, theme.BG), (22, theme.ACCENT)])
def test_dot_geometry(dpr, diameter, ring):
    for color, _ in panel.ColorPopup._swatches_spec():
        dot = panel._dot_image(color, diameter, ring, dpr)
        n = round((30 if ring else diameter) * dpr)
        assert dot.width() == dot.height() == n
        assert dot.pixelColor(n // 2, n // 2) == QColor(color)
        assert dot.pixelColor(0, 0).alpha() == 0
        # Сравниваем каналы с учётом альфы, чтобы прозрачный край не усиливал ошибку.
        for y in range(n // 2 + 1):
            for x in range(n // 2 + 1):
                a = QColor.fromRgba(dot.pixel(x, y)).getRgb()
                for u, v in ((n - 1 - x, y), (x, n - 1 - y), (y, x)):
                    b = QColor.fromRgba(dot.pixel(u, v)).getRgb()
                    assert max(abs(i - j) for i, j in zip(a, b)) <= 6
