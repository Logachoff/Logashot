"""Кандидат 0.10.0. Только синтетические данные и изолированные сигналы Windows."""

import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QEventLoop, QPoint, QPointF, QRect, Qt, QTimer, QTranslator
from PySide6.QtGui import QColor, QEnterEvent, QIcon, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

import autostart
import firstrun
import main
import overlay
import panel
import settings
import theme
import tray
from pin import PinWindow
from single_instance import SingleInstanceGuard

ROOT = Path(__file__).resolve().parents[1]
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def app(monkeypatch, tmp_path):
    instance = QApplication.instance() or QApplication([])
    (tmp_path / "portable").touch()
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    settings.reset_store()
    settings.mark_pin_hint_shown()
    settings.set_watermark_enabled(False)
    yield instance
    settings.reset_store()


@pytest.fixture(params=["capture", "pin"])
def surface(request, app):
    ov = overlay.CaptureOverlay()
    ov.setGeometry(0, 0, 1200, 700)
    ov._snapshot = QPixmap(1200, 700)
    ov._snapshot.fill(QColor("white"))
    ov._snapshot_origin = QPoint()
    ov._screen = (0, 0, 1200, 700)
    ov._selection = (0, 0, 900, 480)
    w = ov
    if request.param == "pin":
        w = PinWindow(ov)
        w._fit_header(1200)
        w.resize(1100, 680)
        w._place_header()
        w._update_scrollbars()
    w._objects = [{"type": "frame", "rect": (40, 100, 260, 100), "width": 3, "color": theme.ANN_RED}]
    w._selected = 0
    w.update()
    yield w
    w.close()
    ov.close()


def enter(obj):
    QApplication.sendEvent(obj, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))


def leave(obj):
    QApplication.sendEvent(obj, QEvent(QEvent.Type.Leave))


def wait_width(w, target):
    # Проверяем конечную геометрию, а не случайный кадр между тиками Qt.
    for _ in range(100):
        if w._stepper.width() == target and not w._fold_timer.isActive():
            return
        QTest.qWait(10)
    pytest.fail(f"Плашка не достигла {target} px, ширина {w._stepper.width()}")


@pytest.mark.parametrize("start", ["color", "arrow"])
def test_fold_hover_and_transfer(surface, start):
    w = surface
    chip, size = w._color_chip, w._stepper
    assert (chip.width(), size.width(), chip.height(), size.height()) == (40, 22, 40, 40)
    initial = chip.geometry()
    exported = w._render_final().toImage()
    enter(chip if start == "color" else size)
    assert w._fold.duration() == 150
    wait_width(w, 72)
    assert chip.geometry() == initial and chip.x() + 40 == size.x()
    assert size.width() == 72 and not w._value_label.isHidden()
    assert w._steps[1].y() < w._steps[-1].y()
    assert w._steps[1].x() == w._steps[-1].x()
    assert w._popups["color"].isHidden()
    assert w._render_final().toImage() == exported
    leave(chip)
    assert w._fold_timer.interval() == 350 and w._fold_timer.isActive()
    enter(size)
    assert not w._fold_timer.isActive()
    QTest.mouseClick(w._steps[1], LEFT)
    assert w._objects[0]["width"] == 4
    QTest.mouseClick(w._steps[-1], LEFT)
    assert w._objects[0]["width"] == 3
    leave(size)
    wait_width(w, 22)
    assert chip.geometry() == initial and size.width() == 22


def test_palette_and_switch(surface):
    w = surface
    chip = w._color_chip
    chip.click()
    leave(chip)
    QTest.qWait(550)
    assert w._stepper.width() == 72
    p = w._popups["color"]
    assert not p.isHidden()
    p._swatches[theme.ANN_GREEN].click()
    assert w._objects[0]["color"] == theme.ANN_GREEN
    assert p.isHidden() and w._fold_timer.isActive()
    w._objects.append(dict(w._objects[0], width=11))
    w._selected = 1
    w.update()
    assert not w._fold_timer.isActive()
    assert w._stepper.width() == 22
    assert w._value_label.text() == "11 px"
    w._selected = None
    w.update()
    assert chip.isHidden() and w._stepper.isHidden()


def test_chip_near_edge_and_preview(surface):
    w = surface
    chip, step = w._color_chip, w._stepper
    # В прежней версии над рамкой оставалось 30 px, теперь нужна высота 40.
    w._objects[0]["rect"] = (40, 40, 160, 120)
    w.update()
    assert chip.y() >= w._to_view((200, 160))[1] + 10
    assert step.height() == chip.height() == 40
    w._objects[0]["rect"] = (5, 140, 30, 50)
    w.update()
    assert QRect(*w._chip_bounds()).contains(QRect(chip.x(), chip.y(), 112, 40))
    w._preview = True
    w.update()
    assert chip.isHidden() and step.isHidden()


@pytest.mark.parametrize("kind", ["arrow", "frame", "marker", "text", "num", "hl", "blur", "spot"])
def test_same_size_controls(surface, kind):
    w = surface
    rect = (100, 150, 300, 160)
    obj = {"type": kind, "rect": rect}
    if kind in ("marker", "arrow"):
        obj["pts"] = [(100, 150), (250, 230), (400, 310)]
        obj["width"] = 3.5 if kind == "marker" else 3
    if kind == "text":
        obj.update(text="Пример", size=16, pos=(100, 150))
    if kind == "num":
        obj.update(value=1, radius=14, pos=(200, 190))
    colored = kind not in ("hl", "blur", "spot")
    if colored:
        obj["color"] = theme.ANN_BLUE
    w._objects = [obj]
    w.update()
    saved = w._render_final().toImage()
    assert w._color_chip.isHidden() != colored
    if colored:
        assert w._stepper.width() == 22
        enter(w._color_chip)
        wait_width(w, 72)
    assert w._stepper.size().toTuple() == (72, 40)
    assert not w._stepper.isHidden() and w._chevron.isHidden()
    assert w._value_label.geometry() == QRect(0, 10, 40, 20)
    assert w._steps[1].geometry() == QRect(42, 2, 28, 18)
    assert w._steps[-1].geometry() == QRect(42, 20, 28, 18)
    assert all(b.iconSize().toTuple() == (16, 16) for b in w._steps.values())
    assert w._render_final().toImage() == saved
    start = w._parameter(kind, obj)
    QTest.mouseClick(w._steps[1], LEFT)
    assert w._parameter(kind, obj) > start
    QTest.mouseClick(w._steps[-1], LEFT)
    assert w._parameter(kind, obj) == start
    if not colored:
        leave(w._stepper)
        w._collapse_stepper()
        assert w._stepper.size().toTuple() == (72, 40)
        assert not w._value_label.isHidden()


def test_long_value_fits_without_moving_arrows(surface):
    w = surface
    w._objects = [{"type": "blur", "rect": (25, 100, 160, 90)}]
    w._selected = 0
    for value in (8, 9998, 10000, 10):
        w._objects[0]["block"] = value
        w.update()
        w._stepper.grab()
        label = w._value_label
        assert label.text() == f"{value} px"
        assert label.fontMetrics().horizontalAdvance(label.text()) <= label.contentsRect().width()
        assert w._stepper.size().toTuple() == (72, 40)
        assert w._steps[1].geometry() == QRect(42, 2, 28, 18)
        if value == 10:
            assert label.font().pixelSize() == 12


def test_switch_mid_animation_and_bounds(surface):
    w = surface
    enter(w._color_chip)
    w._fold.setCurrentTime(65)
    assert 22 < w._stepper.width() < 72
    frame = w._objects[0]
    w._objects.append({"type": "spot", "rect": (16, 40, 144, 90), "dim": 95})
    w._selected = 1
    w._sizes["spot"] = 95
    w.update()
    assert w._fold.state() == w._fold.State.Stopped
    assert w._color_chip.isHidden() and w._chevron.isHidden()
    assert not w._fold_timer.isActive()
    assert w._stepper.y() >= w._to_view((160, 130))[1] + 10
    assert w._stepper.size().toTuple() == (72, 40)
    w._steps[1].click()
    assert w._value_label.text() == "100 %"
    assert not w._steps[1].isEnabled() and w._steps[-1].isEnabled()
    w._steps[-1].click()
    assert w._value_label.text() == "95 %"
    w._selected = 0
    w.update()
    assert w._fold_owner is frame and w._stepper.width() == 22
    assert not w._color_chip.isHidden() and not w._chevron.isHidden()


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_menu_widgets(app, lang):
    translator = QTranslator()
    assert translator.load(str(ROOT / "i18n" / f"logashot_{lang}.qm"))
    app.installTranslator(translator)
    try:
        scale = panel.ScalePopup(None)
        scale.set_dimensions(12000, 8952)
        scale.set_scale(75)
        scale.adjustSize()
        scale.grab()
        buttons = list(scale._options.values())
        assert len({b.y() for b in buttons}) == 1
        assert buttons[0].x() < buttons[1].x() < buttons[2].x()
        assert "9000 × 6714" in buttons[1].text() and buttons[1].isChecked()
        assert "12000 × 8952" in scale._dimensions.text()
        for b in buttons:
            assert b.size().width() >= b.sizeHint().width()
        popup = panel.ColorPopup(None)
        for color, tooltip in popup._swatches_spec():
            popup.set_color(color)
            assert popup._color_name.text() == tooltip.split(" — ")[0]
            assert popup._swatches[color].isChecked()
        settings.set_capture_hotkey("ctrl+alt+9")
        card = firstrun.FirstRunWindow(tray_icon=main._load_tray_icon())
        card.grab()
        labels = card.findChildren(QLabel)
        assert any("Ctrl+Alt+9" in item.text() for item in labels)
        assert any(not item.pixmap().isNull() for item in labels)
        button = card.findChild(QPushButton)
        assert button.height() >= 40 and button.geometry().bottom() < card.height()-10
        assert all(not label.wordWrap() or label.heightForWidth(label.width()) <= label.height()
                   for label in labels)
    finally:
        app.removeTranslator(translator)


def test_tray_action_order_and_hide(app):
    calls = []
    t = tray.TrayIcon(QIcon(), lambda: calls.append("capture"), lambda: None, lambda: None)
    menu = t.contextMenu()
    menu.ensurePolished()
    menu.resize(menu.sizeHint())
    acts = [a for a in menu.actions() if not a.isSeparator()]
    assert len(acts) == 6 and all(not a.icon().isNull() for a in acts)
    assert menu.width() >= 224
    assert all(menu.actionGeometry(a).height() >= 32 for a in acts)
    menu.aboutToHide.emit()
    acts[0].trigger()
    assert calls == []
    # Ждём доставку отложенного действия даже при занятой очереди Qt.
    for _ in range(50):
        if calls:
            break
        _dispatch(20)
    assert calls == ["capture"]
    t._handle_activation(t.ActivationReason.Trigger)
    assert calls == ["capture", "capture"]


def test_background_and_upgrade(monkeypatch):
    import win32process
    monkeypatch.setattr(autostart, "current_value", lambda: None)
    assert autostart.wants_capture([])
    assert not autostart.wants_capture(["--background"])
    assert not autostart.wants_capture(["--setup"])
    monkeypatch.setattr(autostart, "current_value", autostart._executable)
    monkeypatch.setattr(win32process, "GetStartupInfo", lambda: SimpleNamespace(dwFlags=0))
    assert not autostart.wants_capture([])
    assert autostart.wants_capture(["--capture"])
    monkeypatch.setattr(win32process, "GetStartupInfo", lambda: SimpleNamespace(dwFlags=0x800))
    assert autostart.wants_capture([])
    writes = []
    monkeypatch.setattr(autostart, "_write", writes.append)
    assert autostart.sync(True) == autostart.UPDATED
    assert writes == [autostart._executable() + " --background"]
    iss = (ROOT / "scripts/setup.iss").read_text(encoding="utf-8")
    assert iss.count('Parameters: "--capture"') == 2
    assert 'Parameters: "--setup"' in iss


def _dispatch(ms):
    """Цикл GUI отдаёт GIL потоку, ожидающему сигнал Windows."""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_capture_request_between_processes(app):
    # Отдельный мьютекс. Не запускаем LogaShot, не обращаемся к работающей программе.
    name = "Local\\LogaShot_Test_" + uuid.uuid4().hex
    with SingleInstanceGuard(name) as owner:
        assert not owner.is_another_running
        child = (
            "from single_instance import SingleInstanceGuard as G\n"
            f"with G({name!r}) as second:\n"
            " assert second.is_another_running\n"
            " assert second.request_capture()\n"
        )
        subprocess.run([sys.executable, "-c", child], cwd=ROOT / "src", check=True, timeout=15)
        received = []
        watcher = main._listen_for_capture(owner.capture_event, lambda: received.append(1))
        try:
            for _ in range(100):
                if received:
                    break
                QTest.qWait(10)
            assert received == [1]
        finally:
            watcher.stop()
        assert not watcher.isRunning()


@pytest.mark.parametrize("capture", [True, False])
def test_startup_dispatch(app, monkeypatch, capture):
    from PySide6.QtCore import QObject, Signal

    class Listener(QObject):
        triggered = Signal()
        quiet = Signal()

        def start(self):
            calls.append("listener")

    calls = []
    listener = Listener()
    ov = overlay.CaptureOverlay()
    visible = [False]

    def start():
        calls.append("capture")
        visible[0] = True

    ov.start = start
    ov.isVisible = lambda: visible[0]
    monkeypatch.setattr(main, "QApplication", lambda argv: app)
    monkeypatch.setattr(main, "_sync_autostart", lambda: None)
    monkeypatch.setattr(main.i18n, "install", lambda: "ru")
    monkeypatch.setattr(main.QSystemTrayIcon, "isSystemTrayAvailable",
                        staticmethod(lambda: True))
    monkeypatch.setattr(main.hotkey_mod, "get_listener", lambda: listener)
    monkeypatch.setattr(main, "CaptureOverlay", lambda: ov)
    monkeypatch.setattr(main, "TrayIcon", lambda *a, **k: SimpleNamespace(
        show=lambda: calls.append("tray"), geometry=QRect))
    monkeypatch.setattr(main, "_tray_status", lambda t: (1, "ok"))
    monkeypatch.setattr(main, "_log_startup", lambda *a: None)
    monkeypatch.setattr(main, "show_first_run", lambda icon: calls.append("welcome"))
    monkeypatch.setattr(main, "_announce_startup", lambda *a: None)
    monkeypatch.setattr(settings, "first_run_done", lambda: False)

    with SingleInstanceGuard("Local\\LogaShot_Test_" + uuid.uuid4().hex) as guard:
        def scenario():
            QTest.qWait(20)
            assert calls[:2] == ["listener", "tray"]
            assert calls[2:] == (["capture"] if capture else ["welcome"])
            ov._restored_from_pin = True
            ov._objects = [{"type": "spot", "rect": (5, 5, 60, 60)}]
            assert guard.request_capture()
            _dispatch(140)
            assert calls.count("capture") == 1
            assert len(ov._objects) == 1
            visible[0] = False
            ov.cancelled.emit()
            assert calls.count("welcome") == 1
            assert guard.request_capture()
            for _ in range(60):
                if calls.count("capture") == 2:
                    break
                QTest.qWait(10)
            assert calls.count("capture") == 2
            assert calls.count("tray") == calls.count("listener") == 1
            ov.cancelled.emit()
            assert calls.count("welcome") == 1
            return 0

        monkeypatch.setattr(QApplication, "exec", lambda self=None: scenario())
        assert main._run_app(capture, guard.capture_event) == 0
    ov.close()


@pytest.mark.parametrize("args,expected", [([], 1), (["--capture"], 1), (["--setup"], 0),
                                          (["--background"], 0)])
def test_second_launch_only_signals_manual(app, monkeypatch, args, expected):
    calls = []
    name = "Local\\LogaShot_Test_" + uuid.uuid4().hex
    monkeypatch.setattr(SingleInstanceGuard, "MUTEX_NAME", name)
    monkeypatch.setattr(autostart, "current_value", lambda: None)
    monkeypatch.setattr(main, "_set_dpi_awareness", lambda: None)
    monkeypatch.setattr(main, "_run_app", lambda *a: pytest.fail("second instance"))
    monkeypatch.setattr(main, "_show_already_running_toast", lambda: pytest.fail("toast"))
    monkeypatch.setattr(sys, "argv", ["LogaShot.exe", *args])
    with SingleInstanceGuard() as owner:
        watcher = main._listen_for_capture(owner.capture_event, lambda: calls.append(1))
        try:
            assert main.main() == 0
            _dispatch(120)
            assert len(calls) == expected
        finally:
            watcher.stop()
