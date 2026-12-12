""" R13: автозагрузка из настроек обеих панелей и контроль трея."""

import os
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication

ROOT = Path(os.environ.get("LOGA_DS18_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))

import autostart
import settings
import tray
from overlay import CaptureOverlay
from pin import PinWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def portable_settings(tmp_path, monkeypatch, app):
    (tmp_path / "portable").touch()
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    settings.reset_store()
    yield tmp_path
    settings.reset_store()


def _surface(kind):
    overlay = CaptureOverlay()
    overlay._snapshot = QPixmap(320, 240)
    overlay._snapshot.fill(QColor(200, 200, 200))
    overlay._snapshot_origin = QPoint(0, 0)
    overlay._screen = (0, 0, 320, 240)
    overlay._selection = (0, 0, 320, 240)
    overlay._show_toast = lambda *args, **kwargs: None
    return overlay if kind == "overlay" else PinWindow(overlay)


@pytest.mark.parametrize("kind", ["overlay", "pin"])
@pytest.mark.parametrize("enabled", [True, False])
def test_panel_autostart_roundtrip_without_sync_on_open(
        kind, enabled, portable_settings, monkeypatch):
    settings.set_autostart_enabled(enabled)
    synced = []
    monkeypatch.setattr(autostart, "sync", lambda value: synced.append(value))
    surface = _surface(kind)
    try:
        surface._toggle_popup("settings")
        popup = surface._popups["settings"]
        assert popup._autostart.isChecked() is enabled
        assert synced == []

        popup.autostart_toggled.emit(not enabled)
        assert settings.autostart_enabled() is (not enabled)
        assert synced == [not enabled]

        popup.hide()
        surface._toggle_popup("settings")
        assert popup._autostart.isChecked() is (not enabled)
        assert synced == [not enabled]
        surface._toggle_popup("settings")
        assert synced == [not enabled]
    finally:
        surface.close()


@pytest.mark.parametrize("kind", ["overlay", "pin"])
def test_panel_autostart_oserror_keeps_saved_flag(
        kind, portable_settings, monkeypatch, capsys):
    settings.set_autostart_enabled(True)

    def fail_sync(value):
        raise OSError(f"синтетический сбой для {value}")

    monkeypatch.setattr(autostart, "sync", fail_sync)
    surface = _surface(kind)
    try:
        surface._toggle_popup("settings")
        surface._popups["settings"].autostart_toggled.emit(False)
        assert settings.autostart_enabled() is False
        assert "синтетический сбой" in capsys.readouterr().err
    finally:
        surface.close()


def test_tray_autostart_control_is_unchanged(portable_settings, monkeypatch):
    settings.set_autostart_enabled(True)
    synced = []
    monkeypatch.setattr(autostart, "sync", lambda value: synced.append(value))
    window = tray.create_settings_window()
    try:
        assert window._autostart.isChecked() is True
        window.autostart_toggled.emit(False)
        assert settings.autostart_enabled() is False
        assert synced == [False]
    finally:
        window.close()
