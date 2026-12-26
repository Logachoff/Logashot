""": размер пина, заданный пользователем, не должен накапливаться.

Физический журнал 11.12 (экраны 125 % и 100 %): окно на экране
125 % растёт на ×1,25 за каждое платформенное событие resize
(896×490 → 31849×17444), при этом devicePixelRatioF окна остаётся 1.0.
Поэтому защита опирается не на смену масштаба, а на собственный флаг
приложения: любой resize, который приложение не заказывало, откатывается
к размеру пользователя.
"""

import os
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QKeyEvent, QMouseEvent, QPixmap
from PySide6.QtWidgets import QApplication

ROOT = Path(os.environ.get("LOGA_DS21_2_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))

import canvas as canvas_mod
import overlay as overlay_mod
import settings
from overlay import CaptureOverlay
from pin import _DRAG_WIN_MOVE, _DRAG_WIN_RESIZE, PinWindow


class FakeScreen:
    def geometry(self):
        return QRect(0, 0, 1920, 1080)

    def availableGeometry(self):
        return QRect(0, 0, 1920, 1080)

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
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: QPoint(400, 300)))
    monkeypatch.setattr(QGuiApplication, "screenAt", lambda point: FakeScreen())
    monkeypatch.setattr(QGuiApplication, "primaryScreen", lambda: FakeScreen())
    yield tmp_path
    settings.reset_store()
    for widget in QApplication.topLevelWidgets():
        if widget.isVisible():
            widget.hide()


def make_pin():
    overlay = CaptureOverlay()
    frame = QPixmap(800, 600)
    frame.fill(QColor("#315a70"))
    overlay._snapshot = frame
    overlay._snapshot_origin = QPoint(0, 0)
    overlay._screen = (0, 0, 800, 600)
    overlay._selection = (100, 100, 400, 300)
    overlay._objects = [{"type": "frame", "rect": (120, 100, 80, 60),
                         "color": "#ff3344"}]
    pin = PinWindow(overlay)
    pin.open()
    pin._fade.stop()
    pin.setWindowOpacity(1.0)
    return pin, overlay


def platform_resize(pin, factor=1.25):
    """Платформа прислала размер: приложение его не заказывало."""
    pin.resize(round(pin.width() * factor), round(pin.height() * factor))
    QApplication.processEvents()


def press(pin, x, y):
    event = QMouseEvent(QEvent.Type.MouseButtonPress, QPoint(x, y),
                        QPoint(pin.x() + x, pin.y() + y),
                        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(pin, event)


def release(pin, x, y):
    event = QMouseEvent(QEvent.Type.MouseButtonRelease, QPoint(x, y),
                        QPoint(pin.x() + x, pin.y() + y),
                        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(pin, event)


@pytest.mark.parametrize("resizes_per_step", [1, 2, 3, 8])
def test_platform_resizes_never_accumulate(resizes_per_step):
    """Рост ×1,25 за событие не накапливается ни при каком числе событий."""
    pin, overlay = make_pin()
    try:
        stable = (pin.width(), pin.height())
        state = {"zoom": pin._zoom, "offset": pin._offset,
                 "selection": pin._selection, "objects": pin._objects,
                 "history": pin._history, "snapshot": pin._snapshot}
        trace = []
        for _ in range(4):
            for _ in range(resizes_per_step):
                platform_resize(pin)
            trace.append((pin.width(), pin.height()))

        assert trace == [stable] * 4, f"размер накапливается: {trace}"
        assert pin._zoom == state["zoom"]
        assert pin._offset == state["offset"]
        assert pin._selection == state["selection"]
        assert pin._objects is state["objects"]
        assert pin._history is state["history"]
        assert pin._snapshot is state["snapshot"]
    finally:
        pin.close()
        overlay.close()


def test_header_grab_near_edge_moves_window_instead_of_resizing():
    """Захват в шапке у края — таскание окна, ресайз только за верхние углы."""
    pin, overlay = make_pin()
    try:
        for x in (3, pin.width() - 3, pin.width() // 2):
            press(pin, x, 10)
            assert pin._win_drag is not None, f"нет drag при x={x}"
            assert pin._win_drag[0] == _DRAG_WIN_MOVE, (
                f"x={x}: ожидалось таскание, получен режим {pin._win_drag[0]}")
            release(pin, x, 10)

        press(pin, 2, 2)
        assert pin._win_drag is not None
        assert pin._win_drag[0] == _DRAG_WIN_RESIZE, "верхний угол должен ресайзить"
        release(pin, 2, 2)
    finally:
        pin.close()
        overlay.close()


def test_platform_resize_during_edge_drag_does_not_pollute_reference():
    """Платформенный resize во время ресайза за край не становится эталоном."""
    pin, overlay = make_pin()
    try:
        user_size = (pin.width(), pin.height())
        press(pin, pin.width() - 3, pin.height() - 3)
        assert pin._win_drag is not None
        assert pin._win_drag[0] == _DRAG_WIN_RESIZE

        platform_resize(pin)
        release(pin, pin.width() - 3, pin.height() - 3)

        platform_resize(pin)
        assert (pin.width(), pin.height()) == user_size, (
            "эталон загрязнён платформенным resize во время drag")
    finally:
        pin.close()
        overlay.close()


def test_titlebar_drag_keeps_size_without_accumulation():
    """Во время переноса за шапку размер не накапливается: возврат отложен."""
    pin, overlay = make_pin()
    try:
        stable = (pin.width(), pin.height())
        bar = pin._titlebar
        press_event = QMouseEvent(QEvent.Type.MouseButtonPress, QPoint(20, 10),
                                  QPoint(pin.x() + 20, pin.y() + 10),
                                  Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                  Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(bar, press_event)
        assert bar._drag_origin is not None

        # серия платформенных resize по пути: размер возвращается после каждого
        for step in range(5):
            platform_resize(pin)
            assert (pin.width(), pin.height()) == stable, (
                f"размер накопился на шаге {step}")

        # опора переноса пересчитана от текущей позиции окна и курсора
        assert bar._drag_origin == QCursor.pos()

        release_event = QMouseEvent(QEvent.Type.MouseButtonRelease, QPoint(20, 10),
                                    QPoint(pin.x() + 20, pin.y() + 10),
                                    Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                                    Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(bar, release_event)
        assert bar._drag_origin is None
        assert (pin.width(), pin.height()) == stable
    finally:
        pin.close()
        overlay.close()


def test_unmaximize_restores_user_size_reference():
    """После снятия развёрнутого состояния эталон — размер пользователя."""
    pin, overlay = make_pin()
    try:
        user_size = (pin.width(), pin.height())
        pin.toggle_maximize()
        assert pin.is_maximized()
        pin.toggle_maximize()
        assert not pin.is_maximized()
        assert (pin.width(), pin.height()) == user_size

        platform_resize(pin)
        assert (pin.width(), pin.height()) == user_size, (
            "размер после разворачивания не защищён")
    finally:
        pin.close()
        overlay.close()


def test_set_user_size_changes_reference():
    """Программный размер через set_user_size становится новым эталоном."""
    pin, overlay = make_pin()
    try:
        # ширина не может быть меньше панели — берём размер выше минимума
        target = max(1000, pin.minimumWidth() + 40)
        pin.set_user_size(target, 500)
        assert (pin.width(), pin.height()) == (target, 500)
        platform_resize(pin)
        assert (pin.width(), pin.height()) == (target, 500)
    finally:
        pin.close()
        overlay.close()


def test_escape_closes_pin_after_platform_resizes():
    """Esc после серии платформенных resize закрывает только пин."""
    pin, overlay = make_pin()
    try:
        for _ in range(6):
            platform_resize(pin)

        escape = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                           Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(pin, escape)
        pin._fade.stop()
        pin._on_fade_finished()
        assert not pin.isVisible()
    finally:
        pin.close()
        overlay.close()
