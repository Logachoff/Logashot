""" R10: watchdog различает мышь и независимую клавиатурную активность."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("LOGA_DS19_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dev"))

from hotkey_support import FakeGenericListener

import hotkey
import settings


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    (tmp_path / "portable").touch()
    settings.reset_store()
    log = tmp_path / "LogaShot_hotkey.log"
    monkeypatch.setattr(hotkey, "log_path", lambda: log)
    calls = []

    def hook(callback, suppress=False):
        calls.append((callback, suppress))
        return callback

    monkeypatch.setattr(hotkey.keyboard, "hook", hook)
    monkeypatch.setattr(hotkey.keyboard, "unhook_all", lambda: None)
    monkeypatch.setattr(hotkey, "_now", lambda: 0.0)
    listener = hotkey.HotkeyListener()
    listener.reload()
    generic = FakeGenericListener()
    monkeypatch.setattr(hotkey.keyboard, "_listener", generic)
    yield listener, calls, log
    settings.reset_store()


def _tick(monkeypatch, listener, moment, idle, keyboard_active):
    monkeypatch.setattr(hotkey, "_now", lambda: moment)
    monkeypatch.setattr(hotkey, "system_idle_seconds", lambda: idle)
    monkeypatch.setattr(hotkey, "keyboard_activity_since_last_check",
                        lambda: keyboard_active, raising=False)
    listener.check_watchdog()


def test_mouse_only_does_not_reinstall_at_75_150_225(isolated, monkeypatch):
    listener, calls, log = isolated
    for moment in (75.0, 150.0, 225.0):
        _tick(monkeypatch, listener, moment, 0.0, False)
    assert listener._last_reinstall == 0.0
    assert len(calls) == 3
    assert "переустановка хуков:" not in log.read_text(encoding="utf-8")


def test_inactive_user_does_not_reinstall(isolated, monkeypatch):
    listener, _, _ = isolated
    _tick(monkeypatch, listener, 9000.0, 3600.0, False)
    assert listener._last_reinstall == 0.0


def test_fresh_heartbeat_does_not_reinstall(isolated, monkeypatch):
    listener, calls, _ = isolated
    heartbeat = next(callback for callback, suppress in calls if suppress is False)
    monkeypatch.setattr(hotkey, "_now", lambda: 55.0)
    heartbeat(None)
    _tick(monkeypatch, listener, 100.0, 0.0, True)
    assert listener._last_reinstall == 0.0


def test_silent_os_hook_reinstalls_once_after_gap(isolated, monkeypatch):
    listener, _, _ = isolated
    _tick(monkeypatch, listener, 1000.0, 0.0, True)
    _tick(monkeypatch, listener, 1061.0, 2.0, True)
    assert listener._last_reinstall == 1061.0

    monkeypatch.setattr(listener, "reinstall", lambda reason: None)
    _tick(monkeypatch, listener, 1066.0, 0.0, True)
    assert listener._last_reinstall == 1061.0


def test_dead_listening_thread_recovers_immediately(isolated, monkeypatch):
    listener, _, _ = isolated
    hotkey.keyboard._listener.listening_thread._alive = False
    reasons = []
    monkeypatch.setattr(listener, "reinstall", reasons.append)
    _tick(monkeypatch, listener, 1.0, 0.0, False)
    assert reasons == ["поток слушателя keyboard не работает"]


def test_unavailable_keyboard_sensor_has_no_reinstall_cycle(isolated, monkeypatch):
    listener, calls, log = isolated
    for moment in (75.0, 150.0, 225.0):
        _tick(monkeypatch, listener, moment, 0.0, None)
    assert listener._last_reinstall == 0.0
    assert len(calls) == 3
    text = log.read_text(encoding="utf-8")
    assert text.count("датчик клавиатуры недоступен") == 1


def test_missing_heartbeat_still_reinstalls(isolated, monkeypatch):
    listener, _, _ = isolated
    listener._heartbeat_hook = None
    reasons = []
    monkeypatch.setattr(listener, "_install_all", reasons.append)
    _tick(monkeypatch, listener, 100.0, 0.0, False)
    assert reasons == ["нет heartbeat"]


def test_async_key_state_lsb_is_keyboard_specific(monkeypatch):
    calls = []

    def get_async(vk):
        calls.append(vk)
        return 1 if vk == 0x41 else 0

    monkeypatch.setattr(hotkey.ctypes.windll, "user32", type("User32", (), {
        "GetAsyncKeyState": staticmethod(get_async)}))
    assert hotkey.keyboard_activity_since_last_check() is True
    assert 0x41 in calls
    assert not any(0x01 <= vk <= 0x06 for vk in calls)

    monkeypatch.setattr(hotkey.ctypes.windll.user32, "GetAsyncKeyState", lambda vk: 0)
    assert hotkey.keyboard_activity_since_last_check() is False


def test_async_key_state_error_is_unknown(monkeypatch):
    def fail(vk):
        raise OSError("sensor unavailable")

    monkeypatch.setattr(hotkey.ctypes.windll, "user32", type("User32", (), {
        "GetAsyncKeyState": staticmethod(fail)}))
    assert hotkey.keyboard_activity_since_last_check() is None
