""". Согласованная стилистика и границы изменений."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt, QTranslator
from PySide6.QtGui import QEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

import about
import canvas
import firstrun
import main
import panel
import settings
import theme
import toast
import tray


@pytest.fixture
def app(tmp_path, monkeypatch):
    instance = QApplication.instance() or QApplication([])
    (tmp_path / "portable").touch()
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    settings.reset_store()
    yield instance
    settings.reset_store()


@pytest.mark.parametrize("language", ["ru", "en"])
def test_welcome_and_tools(app, language):
    translator = QTranslator()
    assert translator.load(str(Path(__file__).parents[1] / "i18n" / f"logashot_{language}.qm"))
    app.installTranslator(translator)
    try:
        settings.set_capture_hotkey("ctrl+alt+9")
        card = firstrun.FirstRunWindow(tray_icon=main._load_tray_icon())
        img = card.grab().toImage()
        assert img.pixelColor(15, 15).name() == theme.NAVY.lower()
        rows = firstrun.items()
        assert len(rows) == 3
        assert "Ctrl+Alt+9" in rows[0][1]
        assert "LogaShot" in rows[0][1]
        ru = language == "ru"
        assert card.findChild(QPushButton).text() == ("Логика понятна )" if ru else "Got it )")
        for label in card.findChildren(QLabel):
            if label.wordWrap():
                assert label.heightForWidth(label.width()) <= label.height()
            else:
                assert label.sizeHint().width() <= label.width()
        for cls in (panel.ToolbarPanel, panel.PinPanel):
            toolbar = cls(None)
            assert toolbar.button("save").toolTip() == ("Сохранить как… · Ctrl+S" if ru else "Save as… · Ctrl+S")
            hint = toolbar.button("arrow").toolTip()
            assert hint.startswith("Стрелка · 1\nНажмите" if ru else "Arrow · 1\nPress")
            assert "Shift" in hint and ("Колесо" if ru else "Scroll") in hint
        window = tray.create_settings_window()
        assert ("Визитка на снимке" if ru else "Signature on screenshot") in [
            label.text() for label in window.findChildren(QLabel)]
        window.close()
        card.close()
    finally:
        app.removeTranslator(translator)


def test_close_button_and_cancel(app):
    window = about.AboutDialog()
    button = window.close_button
    assert (button.width(), button.height()) == (30, 24)
    assert isinstance(button, panel.TitleButton)
    assert button._danger
    bar = panel.ToolbarPanel(None)
    assert bar.button("cancel").width() == 34
    assert "Esc" in bar.button("cancel").toolTip()
    window.close()


def test_link_color_and_activation(app):
    dlg = about.AboutDialog()
    message = toast.Toast("Update", "Download")
    action = message.findChildren(QLabel)[-1]
    for label in (dlg.link, dlg.license_link, action):
        assert "#99adff" in label.text().lower()
        assert "underline" not in label.text()
        app.sendEvent(label, QEnterEvent(QPointF(), QPointF(), QPointF()))
        assert "underline" in label.text()
        app.sendEvent(label, QEvent(QEvent.Type.Leave))
        assert "underline" not in label.text()
    for button in (dlg.check_button, dlg.download_button):
        assert "#99adff" in button.styleSheet().lower()
    seen = []
    message.action_clicked.connect(lambda: seen.append(True))
    message.grab()
    QTest.mouseClick(action, Qt.MouseButton.LeftButton, pos=action.rect().center())
    assert seen == [True]
    dlg.close()
    message.close()


@pytest.mark.parametrize("enabled", [True, False])
def test_successful_switch_is_quiet(app, monkeypatch, enabled):
    notices, repaints, reloads = [], [], []
    target = SimpleNamespace(_show_toast=notices.append, update=lambda: repaints.append(True))
    listener = SimpleNamespace(reload=lambda: reloads.append(True))
    monkeypatch.setattr(canvas.hotkey, "get_listener", lambda: listener)
    canvas.AnnotationCanvas._on_watermark_toggled(target, enabled)
    canvas.AnnotationCanvas._on_suppress_toggled(target, enabled)
    assert settings.watermark_enabled() == settings.suppress_prtscr() == enabled
    assert repaints == reloads == [True]
    assert notices == []
