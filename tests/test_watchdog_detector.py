""": stateful baseline и полный per-key опрос GetAsyncKeyState."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("LOGA_DS19_1_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dev"))

from hotkey_support import FakeAsyncKeyState, FakeGenericListener, install_thread_factory

import hotkey
import settings


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    (tmp_path / "portable").touch()
    settings.reset_store()
    log = tmp_path / "LogaShot_hotkey.log"
    monkeypatch.setattr(hotkey, "log_path", lambda: log)
    clock = [0.0]
    monkeypatch.setattr(hotkey, "_now", lambda: clock[0])
    monkeypatch.setattr(hotkey, "system_idle_seconds", lambda: 0.0)
    sensor = FakeAsyncKeyState()
    monkeypatch.setattr(hotkey.ctypes.windll, "user32", type("User32", (), {
        "GetAsyncKeyState": staticmethod(sensor)}))
    def hook(callback, suppress=False):
        generic.start_if_necessary()
        return callback

    monkeypatch.setattr(hotkey.keyboard, "hook", hook)
    generic = FakeGenericListener()
    install_thread_factory(monkeypatch)
    monkeypatch.setattr(hotkey.keyboard, "unhook_all", generic.start_if_necessary)
    monkeypatch.setattr(hotkey.keyboard, "_listener", generic)
    listener = hotkey.HotkeyListener()
    listener.reload()
    yield listener, sensor, clock, log, generic
    settings.reset_store()


def _tick(listener, clock, moment, idle=0.0):
    clock[0] = moment
    listener.check_watchdog(idle_sec=idle) if idle else listener.check_watchdog()


def _reinstalls(log):
    if not log.exists():
        return 0
    return log.read_text(encoding="utf-8").count("переустановка хуков:")


def test_key_at_50_does_not_reappear_at_125(isolated):
    listener, sensor, clock, log, _ = isolated
    clock[0] = 50.0
    sensor.press(0x41)
    listener.heartbeat(None)
    for moment in (75.0, 100.0, 125.0):
        _tick(listener, clock, moment)
    assert _reinstalls(log) == 0
    assert sensor.queries.count(0x41) >= 3


def test_full_query_clears_every_lsb_without_early_return(isolated):
    _, sensor, _, _, _ = isolated
    sensor.press(0x41)
    sensor.press(0x42)
    assert hotkey.keyboard_activity_since_last_check() is True
    assert len(sensor.queries) == 0xFF - 0x08
    assert hotkey.keyboard_activity_since_last_check() is False


def test_fresh_keyboard_after_baseline_recovers_silent_hook_once(isolated):
    listener, sensor, clock, log, _ = isolated
    _tick(listener, clock, 0.0)
    _tick(listener, clock, 25.0)
    sensor.press(0x41)
    _tick(listener, clock, 75.0)
    assert _reinstalls(log) == 1
    _tick(listener, clock, 80.0)
    assert _reinstalls(log) == 1


def test_first_active_query_is_baseline_only(isolated):
    listener, sensor, clock, log, _ = isolated
    sensor.press(0x41)
    _tick(listener, clock, 75.0)
    assert _reinstalls(log) == 0


def test_return_from_idle_requires_new_baseline(isolated):
    listener, sensor, clock, log, _ = isolated
    _tick(listener, clock, 100.0, idle=3600.0)
    sensor.press(0x41)
    _tick(listener, clock, 125.0)
    assert _reinstalls(log) == 0
    _tick(listener, clock, 150.0)
    assert _reinstalls(log) == 0
    sensor.press(0x42)
    _tick(listener, clock, 175.0)
    assert _reinstalls(log) == 1


def test_sensor_error_then_success_requires_baseline(isolated):
    listener, sensor, clock, log, generic = isolated
    sensor.error = OSError("sensor unavailable")
    _tick(listener, clock, 75.0)
    assert _reinstalls(log) == 0
    sensor.clear()
    _tick(listener, clock, 100.0)
    assert _reinstalls(log) == 0
    sensor.press(0x41)
    _tick(listener, clock, 125.0)
    assert _reinstalls(log) == 1
    text = log.read_text(encoding="utf-8")
    assert text.count("датчик клавиатуры недоступен") == 1

    generic.listening_thread._alive = False
    sensor.error = OSError("still unavailable")
    _tick(listener, clock, 126.0)
    assert _reinstalls(log) == 2


def test_fresh_heartbeat_and_missing_heartbeat_controls(isolated):
    listener, _sensor, clock, log, _ = isolated
    listener.heartbeat(None)
    _tick(listener, clock, 25.0)
    assert _reinstalls(log) == 0

    listener._heartbeat_hook = None
    _tick(listener, clock, 50.0)
    assert listener._heartbeat_hook is not None


def test_log_path_is_temp_not_shared_default(isolated):
    _, _, _, log, _ = isolated
    shared_default = Path(os.environ.get("TEMP", ".")) / hotkey.HOOK_LOG_NAME
    assert hotkey.log_path() == log
    assert hotkey.log_path() != shared_default
