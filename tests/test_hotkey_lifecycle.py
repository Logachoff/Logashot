""" R10: полный lifecycle listener/processing keyboard 0.13.5."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("LOGA_DS19_SOURCE_ROOT",
                           Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dev"))

from hotkey_support import FakeGenericListener, install_thread_factory, live_pair

import hotkey
import settings


@pytest.fixture
def lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    (tmp_path / "portable").touch()
    settings.reset_store()
    log = tmp_path / "LogaShot_hotkey.log"
    monkeypatch.setattr(hotkey, "log_path", lambda: log)
    generic = FakeGenericListener()
    made = install_thread_factory(monkeypatch)
    calls = []

    def hook(callback, suppress=False):
        generic.start_if_necessary()
        calls.append((callback, suppress))
        return callback

    def unhook_all():
        generic.start_if_necessary()

    monkeypatch.setattr(hotkey.keyboard, "hook", hook)
    monkeypatch.setattr(hotkey.keyboard, "unhook_all", unhook_all)
    monkeypatch.setattr(hotkey.keyboard, "_listener", generic)
    monkeypatch.setattr(hotkey.ctypes.pythonapi, "PyThreadState_SetAsyncExc",
                        lambda *args: 0)
    listener = hotkey.HotkeyListener()

    def stop_listening(thread):
        thread.stop_calls += 1
        if thread.stop_error is not None:
            raise thread.stop_error
        thread.join(timeout=1.0)

    monkeypatch.setattr(listener, "_stop_listener_thread", stop_listening)
    yield listener, generic, made, calls, log
    settings.reset_store()


def test_reinstall_stops_both_before_new_pair(lifecycle):
    listener, generic, made, calls, _ = lifecycle
    old_listening = generic.listening_thread
    old_processing = generic.processing_thread
    listener.reinstall("component test")
    assert not old_listening.is_alive()
    assert not old_processing.is_alive()
    assert len(made) == 2
    assert live_pair(generic) == {
        "listening_alive": True, "processing_alive": True,
        "listening_id": id(generic.listening_thread),
        "processing_id": id(generic.processing_thread),
    }
    assert len(calls) == 3


def test_mixed_restart_reload_never_grows_live_threads(lifecycle):
    listener, generic, made, _, _ = lifecycle
    for index in range(6):
        if index % 2:
            listener.reload()
        else:
            listener.reinstall(f"cycle {index}")
        pair = live_pair(generic)
        assert pair["listening_alive"] and pair["processing_alive"]
        alive = [thread for thread in made if thread.is_alive()]
        assert len(alive) <= 2
        assert generic.listening_thread in alive
        assert generic.processing_thread in alive


def test_reload_with_live_pair_reuses_it(lifecycle):
    listener, generic, made, _, _ = lifecycle
    listening = generic.listening_thread
    processing = generic.processing_thread
    listener.reload()
    assert generic.listening_thread is listening
    assert generic.processing_thread is processing
    assert made == []


def test_reload_with_dead_listening_stops_old_processing(lifecycle):
    listener, generic, made, _, _ = lifecycle
    generic.listening = False
    generic.listening_thread._alive = False
    old_processing = generic.processing_thread
    listener.reload()
    assert not old_processing.is_alive()
    assert len(made) == 2
    assert live_pair(generic)["processing_alive"]


def test_stop_twice_stops_pair_without_retry(lifecycle, monkeypatch):
    listener, generic, made, _, _ = lifecycle
    retries = []
    monkeypatch.setattr(hotkey.QTimer, "singleShot",
                        staticmethod(lambda *args: retries.append(args)))
    listener.stop()
    listener.stop()
    assert not generic.listening_thread.is_alive()
    assert not generic.processing_thread.is_alive()
    assert not listener._watchdog.isActive()
    assert made == []
    assert retries == []


def test_first_hook_creates_exactly_one_pair(lifecycle):
    listener, generic, made, _, _ = lifecycle
    generic.listening = False
    generic.listening_thread = None
    generic.processing_thread = None
    listener.reload()
    assert len(made) == 2
    assert live_pair(generic)["listening_alive"]
    assert live_pair(generic)["processing_alive"]


def test_processing_timeout_blocks_new_pair_and_logs(lifecycle):
    listener, generic, made, _, log = lifecycle
    generic.processing_thread.join_action = "stay"
    assert listener._restart_listener() is False
    assert made == []
    assert generic.processing_thread.is_alive()
    assert listener._lifecycle_error
    assert "processing" in log.read_text(encoding="utf-8")


def test_listening_timeout_preserves_safe_state(lifecycle):
    listener, generic, made, _, log = lifecycle
    generic.listening_thread.join_action = "stay"
    assert listener._restart_listener() is False
    assert made == []
    assert generic.listening_thread.is_alive()
    assert generic.listening is True
    assert listener._lifecycle_error
    assert "listening" in log.read_text(encoding="utf-8")


def test_processing_exception_is_not_silently_duplicated(lifecycle):
    listener, generic, made, _, log = lifecycle
    generic.processing_thread.stop_error = OSError("processing stop failed")
    assert listener._restart_listener() is False
    assert made == []
    assert generic.processing_thread.is_alive()
    assert "processing stop failed" in log.read_text(encoding="utf-8")


def test_late_old_stop_does_not_change_current_pair(lifecycle):
    listener, generic, _, _, _ = lifecycle
    old_processing = generic.processing_thread
    listener.reinstall("late completion")
    current_listening = generic.listening_thread
    current_processing = generic.processing_thread
    old_processing.stop()
    assert generic.listening_thread is current_listening
    assert generic.processing_thread is current_processing
    assert current_processing.is_alive()


def test_successful_reinstall_recreates_each_handler_once(lifecycle):
    listener, _, _, calls, _ = lifecycle
    listener.reload()
    before = len(calls)
    listener.reinstall("handler control")
    assert len(calls) == before * 2
    assert calls[before][0] == listener.heartbeat
    assert calls[before][1] is False
