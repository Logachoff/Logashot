"""LogaShot 0.9: синтетические данные, локальный профиль, без реального захвата."""

from copy import deepcopy

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPixmap, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import annotations as ann
import overlay
import panel
import panel_layout
import settings
from pin import PinWindow

SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ov(app, monkeypatch, tmp_path):
    (tmp_path / "portable").touch()
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    settings.reset_store()
    settings.set_watermark_enabled(False)
    settings.mark_pin_hint_shown()
    monkeypatch.setattr(overlay, "_force_foreground", lambda w: None)
    w = overlay.CaptureOverlay()
    w.setGeometry(0, 0, 1200, 720)
    w._snapshot = QPixmap(1200, 720)
    w._snapshot.fill(QColor("white"))
    w._snapshot_origin = QPoint()
    w._screen = (0, 0, 1200, 720)
    w._selection = (30, 40, 1000, 430)
    yield w
    w.close()
    settings.reset_store()


def mouse(w, kind, pos, mod=NONE):
    e = QMouseEvent(kind, QPointF(*pos), QPointF(*pos), LEFT, LEFT, mod)
    QApplication.sendEvent(w, e)


def draw(w, name, start, end, mod=NONE):
    w._set_tool(None)
    w._set_tool(name)
    mouse(w, QEvent.Type.MouseButtonPress, start, mod)
    mouse(w, QEvent.Type.MouseMove, end, mod)
    mouse(w, QEvent.Type.MouseButtonRelease, end, mod)


def wheel(w, pos, delta=120, mods=NONE):
    point = QPointF(*pos)
    event = QWheelEvent(point, point, QPoint(), QPoint(0, delta), Qt.MouseButton.NoButton,
                        mods, Qt.ScrollPhase.ScrollUpdate, False)
    QApplication.sendEvent(w, event)


@pytest.mark.parametrize("dx,dy", [(1, 0), (1, 1), (0, 1), (-1, 1),
                                    (-1, 0), (-1, -1), (0, -1), (1, -1)])
def test_eight_directions(dx, dy):
    x, y = ann.snap_tip((100, 100), (100+dx*90+2, 100+dy*90+1), (200, 200))
    assert (x-100)*dy == (y-100)*dx
    assert (x-100)*dx + (y-100)*dy > 0


def test_threshold_and_edges():
    assert ann.snap_tip((0, 0), (100, 41), (500, 300)) == (100, 0)
    assert ann.snap_tip((0, 0), (100, 42), (500, 300)) == (71, 71)
    assert ann.snap_tip((4, 4), (4, 4), (50, 80)) == (4, 4)
    assert ann.snap_tip((4, 4), (88, 82), (50, 80)) == (50, 50)
    assert ann.square((30, 40), (99, 60), (100, 80)) == (30, 40, 40, 40)


@pytest.mark.parametrize("tool", ["frame", "blur", "hl", "spot"])
@pytest.mark.parametrize("corner", range(4))
def test_square_create_resize(ov, tool, corner):
    draw(ov, tool, (240, 180), (340, 210), SHIFT)
    obj = ov._objects[0]
    assert obj["rect"] == (240, 180, 100, 100)
    pts = ann.rect_corners(obj["rect"])
    start = pts[corner]
    end = (start[0]+15, start[1]-30)
    mouse(ov, QEvent.Type.MouseButtonPress, start)
    mouse(ov, QEvent.Type.MouseMove, end)
    QTest.keyPress(ov, Qt.Key.Key_Shift)
    mouse(ov, QEvent.Type.MouseButtonRelease, end, SHIFT)
    QTest.keyRelease(ov, Qt.Key.Key_Shift)
    assert obj["rect"][2] == obj["rect"][3]
    opposite = (corner+2) % 4
    assert ann.rect_corners(obj["rect"])[opposite] == pts[opposite]
    assert ov._selection == (30, 40, 1000, 430)


def test_curve_and_shift_release(ov):
    draw(ov, "arrow", (70, 130), (310, 120))
    obj = ov._objects[0]
    pts = obj["pts"]
    mouse(ov, QEvent.Type.MouseButtonPress, pts[1])
    mouse(ov, QEvent.Type.MouseMove, (150, 65))
    mouse(ov, QEvent.Type.MouseButtonRelease, (150, 65))
    original = pts.copy()
    assert original[1] == (150, 65)
    mouse(ov, QEvent.Type.MouseButtonPress, pts[2])
    mouse(ov, QEvent.Type.MouseMove, (315, 145))
    QTest.keyPress(ov, Qt.Key.Key_Shift)
    assert pts == [(70, 130), (192, 130), (315, 130)]
    QTest.keyRelease(ov, Qt.Key.Key_Shift)
    assert pts == [original[0], original[1], (315, 145)]
    QTest.keyPress(ov, Qt.Key.Key_Shift)
    mouse(ov, QEvent.Type.MouseButtonRelease, (315, 145), SHIFT)
    QTest.keyRelease(ov, Qt.Key.Key_Shift)
    ov._undo()
    assert ov._objects[0]["pts"] == original
    ov._redo()
    assert ov._objects[0]["pts"][2] == (315, 130)
    assert ov._press_selected_handles((192, 130)) is False
    ov._selected = 0
    assert ov._press_selected_handles((192, 130))
    ov._obj_drag_move((210, 180))
    assert ov._objects[0]["pts"][1] == (210, 180)


def test_spot_export_merge_and_blur(ov, isolated_system_clipboard):
    p = QPainter(ov._snapshot)
    p.fillRect(210, 180, 4, 90, QColor("black"))
    p.end()
    draw(ov, "spot", (160, 120), (380, 250))
    draw(ov, "spot", (470, 200), (310, 145))
    assert len(ov._objects) == 2
    ov._place_object({"type": "blur", "rect": (210, 180, 80, 60)})
    ov._blur_dirty = True
    ov._finish = lambda: None
    ov._copy_to_clipboard()
    image = isolated_system_clipboard.pixmap.toImage()

    def red(x, y):
        return image.pixelColor(x-30, y-40).red()

    assert red(320, 170) == red(450, 160) == 255
    assert 120 < red(100, 200) < red(155, 200) < 255
    assert 0 < red(211, 190) == red(217, 190) < 255
    ov._selected = 1
    ov._adjust_selected(1)
    assert all(o["dim"] == 55 for o in ov._objects[:2])
    ov._undo()
    assert ov._render_final().toImage() == image
    ov._selected = 1
    ov._delete_selected()
    ov._selected = 0
    ov._delete_selected()
    assert ov._render_final().toImage().pixelColor(20, 20).red() == 255


@pytest.mark.parametrize("kind,base,step", [
    ("arrow", 3, 1), ("frame", 3, 1), ("marker", 3.5, .5), ("text", 16, 2),
    ("num", 14, 2), ("blur", 8, 2), ("hl", 68, 5), ("spot", 50, 5)])
def test_steps(ov, kind, base, step):
    if kind == "text":
        ov._open_text_editor((240, 130))
        ov._text_editor[0].setText("тест")
        ov._commit_text()
    elif kind == "num":
        draw(ov, kind, (180, 160), (180, 160))
    elif kind == "marker":
        ov._place_object({"type": kind, "pts": [(200, 230), (290, 240)], "color": "#ff0000"})
    else:
        draw(ov, kind, (180, 160), (250, 210))
    obj = ov._objects[0]
    original = deepcopy(obj)
    assert ov._parameter(kind, obj) == base
    assert not ov._stepper.isHidden()
    ov._steps[1].click()
    assert ov._parameter(kind, obj) == base+step
    wheel(ov, (50, 60))
    assert ov._parameter(kind, obj) == base+step*2
    ov._steps[-1].click()
    ov._adjust_selected(0)
    assert ov._parameter(kind, obj) == base
    for key in ("pos", "pts", "rect"):
        assert obj.get(key) == original.get(key)


def test_alt7_and_preview(ov, isolated_system_clipboard):
    ov.show()
    ov.activateWindow()
    QApplication.processEvents()
    QTest.keyClick(ov, Qt.Key.Key_7)
    assert ov._tool == "hl"
    QTest.keyClick(ov, Qt.Key.Key_7, Qt.KeyboardModifier.AltModifier)
    assert ov._tool == "spot"
    draw(ov, "frame", (200, 150), (330, 200))
    ov._show_panel()
    state = deepcopy(ov._objects)
    QTest.keyPress(ov, Qt.Key.Key_Space)
    assert ov._preview and ov._panel.isHidden() and ov._stepper.isHidden()
    assert not ov.grab().isNull()
    assert isolated_system_clipboard.pixmap is None
    QTest.keyRelease(ov, Qt.Key.Key_Space)
    assert not ov._preview and not ov._panel.isHidden() and state == ov._objects
    assert not ov._stepper.isHidden()


def test_panel_width_boundaries():
    widths = [126, 40, 40, 34, 34]
    groups = [0, 0, 1, 1, 2]
    for reserve in (0, 100):
        normal = panel_layout.toolbar_rows(widths, groups, 2000, reserve)[0][3]+reserve
        tight = sum(widths)+12+reserve
        for space, n, gap in [(normal, 1, 2), (normal-1, 1, 0), (tight, 1, 0), (tight-1, 2, 2)]:
            rows = panel_layout.toolbar_rows(widths, groups, space, reserve)
            assert len(rows) == n and rows[0][2] == gap


def test_layout_and_copy(ov, isolated_system_clipboard):
    bar = ov._panel
    assert isinstance(bar, panel.ToolbarPanel)
    ov._finish = lambda: None
    for available in (1600, sum(b.width() for b in bar._buttons.values()) + 12, 680, 1600):
        bar.fit_width(available)
        buttons = list(bar._buttons.values())
        assert len(buttons) == 22
        assert bar.width() <= available
        assert len({b.geometry().center().y() for b in buttons}) == (2 if available == 680 else 1)
        for i, button in enumerate(buttons):
            assert not button.isHidden()
            assert bar.rect().contains(button.geometry())
            assert all(not button.geometry().intersects(b.geometry()) for b in buttons[i+1:])
    for x in (2, 19, 62, bar.button("copy").width()-3):
        isolated_system_clipboard.pixmap = None
        QTest.mouseClick(bar.button("copy"), LEFT, pos=QPoint(x, 15))
        assert not isolated_system_clipboard.pixmap.isNull()


def test_pin_wheel(ov):
    draw(ov, "frame", (200, 130), (320, 240))
    win = PinWindow(ov)
    try:
        win.open()
        win._selected = 0
        win.update()
        win._scroll_to = lambda x, y: calls.append((x, y))
        calls = []
        wheel(win, win._to_view((200, 150)))
        assert win._objects[0]["width"] == 4 and not calls
        wheel(win, win._to_view((200, 150)), mods=SHIFT)
        wheel(win, win._to_view((100, 130)))
        assert calls[0][0] and not calls[0][1]
        assert not calls[1][0] and calls[1][1]
        assert win._objects[0]["width"] == 4
        ov._sizes = {}
        assert win._sizes["frame"] == 4
    finally:
        win.close()


def test_stepper_real_buttons_and_curve(ov):
    draw(ov, "arrow", (180, 160), (410, 220))
    obj = ov._objects[0]
    obj["pts"][1] = (295, 88)
    pts = obj["pts"].copy()
    ov.update()
    assert ov._stepper.geometry().top() + ov._stepper.height() <= 88
    assert ov._color_chip.geometry().center().y() == ov._stepper.geometry().center().y()
    assert not ov._color_chip.geometry().intersects(ov._stepper.geometry())
    QTest.mouseClick(ov._steps[1], LEFT)
    QTest.mouseDClick(ov._steps[1], LEFT)
    QTest.mouseRelease(ov._steps[1], LEFT)
    assert obj["width"] == 5
    wheel(ov._steps[1], (10, 10))
    assert obj["width"] == 6
    QTest.mouseDClick(ov._panel.button("arrow"), LEFT)
    assert obj["width"] == 3 and obj["pts"] == pts
    ov._adjust("arrow", 2)
    draw(ov, "arrow", (150, 300), (400, 310))
    assert ov._objects[1]["width"] == 5
    ov._adjust_selected(1)
    assert ov._objects[0]["width"] == 5
    assert ov._objects[1]["width"] == 6
    QTest.mouseDClick(ov, LEFT, pos=QPoint(280, 305))
    assert ov._objects[1]["width"] == 3
    assert ov._objects[0]["pts"] == pts


def test_preview_does_not_consume_text(ov):
    ov._open_text_editor((200, 150))
    editor = ov._text_editor[0]
    editor.setText("abc")
    QTest.keyClick(editor, Qt.Key.Key_Space)
    assert editor.text() == "abc " and not ov._preview
    ov._commit_text()
    ov._adjust_selected(1)
    QTest.mouseDClick(ov, LEFT, pos=QPoint(205, 155))
    assert ov._text_editor[0].text() == "abc"
    assert ov._objects[0]["size"] == 18


def test_isolated_sizes_and_restore(ov, monkeypatch):
    ov._set_tool("arrow")
    wheel(ov, (50, 50), 240)
    assert ov._sizes["arrow"] == 5
    ov._set_tool("frame")
    wheel(ov._panel.button("frame"), (8, 8))
    assert ov._sizes == {"arrow": 5, "frame": 4}
    win = PinWindow(ov)
    monkeypatch.setattr(overlay, "_virtual_geometry", lambda: ov.geometry())
    monkeypatch.setattr(ov, "_grab_desktop", lambda rect: ov._snapshot)
    monkeypatch.setattr(ov, "show", lambda: None)
    try:
        ov.start()
        assert ov._sizes == {}
        assert win._sizes == {"arrow": 5, "frame": 4}
        assert ov.restore_from(win)
        assert ov._sizes == win._sizes
    finally:
        win.close()


def test_export_dpr_and_size_badge(ov, tmp_path, isolated_system_clipboard):
    pix = QPixmap(1800, 1080)
    pix.setDevicePixelRatio(1.5)
    pix.fill(QColor("white"))
    ov._snapshot = pix
    draw(ov, "spot", (160, 120), (380, 250))
    ov.grab()
    assert ov._badge_rect.isValid()
    QTest.mouseClick(ov, LEFT, pos=ov._badge_rect.center())
    popup = ov._popups["resize"]
    assert not popup.isHidden()
    assert "1500 × 645" in popup._dimensions.text()
    assert "750 × 323" in popup._options[50].text()
    popup._options[50].click()
    ov._finish = lambda: None
    ov._save_file = lambda pm: pm.save(str(tmp_path / "test.png")) and tmp_path / "test.png"
    ov._confirm()
    image = isolated_system_clipboard.pixmap.toImage()
    assert image.width() == 1500 and image.height() == 645
    assert image.pixelColor(300, 225).red() == 255
    assert image.pixelColor(12, 12).red() < 150
    saved = QPixmap(str(tmp_path / "test.png"))
    assert (saved.width(), saved.height()) == (750, 323)


def test_pin_title_drag_strip(ov):
    """Свободная полоса по всей ширине, под ней одна строка инструментов."""
    win = PinWindow(ov)
    try:
        win._fit_header(1920)
        win.resize(win.minimumWidth() + 40, 510)
        win._place_header()
        title = win._titlebar
        assert title.geometry().getRect() == (0, 0, win.width(), 28)
        assert win._panel.y() == title.height() + 2
        assert win._panel.height() == 54
        assert win._panel.button("cancel").isHidden()
        assert win._panel.geometry().bottom() < win._header_h
        assert not title.geometry().intersects(win._panel.geometry())
        title.layout().activate()
        assert title.btn_close.geometry().right() >= win.width() - 4
        for part in (0.25, 0.5, 0.75):
            start = QPoint(round(win.width() * part), title.height() // 2)
            assert title.childAt(start) is None
            before = win.pos()
            delta = QPoint(23, 16)
            for event_type, pos in ((QEvent.Type.MouseButtonPress, start),
                                    (QEvent.Type.MouseMove, start + delta),
                                    (QEvent.Type.MouseButtonRelease, start)):
                event = QMouseEvent(event_type, QPointF(pos), QPointF(title.mapToGlobal(pos)),
                                    LEFT, LEFT, NONE)
                QApplication.sendEvent(title, event)
            assert win.pos() == before + delta
            assert title._drag_origin is None
        win.resize(win.width() + 100, win.height())
        win._place_header()
        assert title.width() == win.width()
    finally:
        win.close()


def test_pin_reflow_and_no_hidden_actions(ov):
    win = PinWindow(ov)
    try:
        for available in (1920, 770, 1600):
            win._fit_header(available)
            win.resize(win.minimumWidth(), 480)
            win._place_header()
            assert win.width() <= available
            assert win._panel.height() == (108 if available == 770 else 54)
            assert win.rect().contains(win._titlebar.geometry())
            for key, btn in win._panel._buttons.items():
                if key == "cancel":
                    assert not win._titlebar.btn_close.isHidden()
                else:
                    assert not btn.isHidden()
                    assert not btn.geometry().translated(win._panel.pos()).intersects(
                        win._titlebar.geometry())
    finally:
        win.close()


def test_spotlight_does_not_intercept_arrow(ov):
    draw(ov, "spot", (180, 110), (500, 300))
    draw(ov, "arrow", (220, 180), (400, 240))
    assert [o["type"] for o in ov._objects] == ["spot", "arrow"]
    assert ann.topmost_at(ov._objects, (310, 210)) == 1
    assert ann.topmost_at(ov._objects, (220, 245)) == 0


def test_settings_fit_after_changing_hotkey(ov, monkeypatch):
    from PySide6.QtWidgets import QLabel
    monkeypatch.setattr(settings, "quiet_hotkey", lambda: "ctrl+shift+print screen")
    ov._toggle_popup("settings")
    ov.grab()
    popup = ov._popups["settings"]
    assert popup.width() >= popup.minimumSizeHint().width()
    for label in popup.findChildren(QLabel, "hint"):
        assert not label.geometry().intersects(popup._quiet_btn.geometry())


def test_click_badge_and_toolbar_scale_same(ov):
    ov.grab()
    ov._panel.button("resize").click()
    popup = ov._popups["resize"]
    assert not popup.isHidden()
    assert "1000 × 430" in popup._dimensions.text()
    assert "750 × 323" in popup._options[75].text()
    popup._options[75].click()
    assert ov._scale_percent == 75
    QTest.mouseClick(ov, LEFT, pos=ov._badge_rect.center())
    assert popup._options[75].isChecked()
