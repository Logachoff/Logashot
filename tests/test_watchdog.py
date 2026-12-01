"""Heartbeat, watchdog и переустановка хуков — без реального перехвата.

Windows молча снимает WH_KEYBOARD_LL, если колбэк не уложился в
LowLevelHooksTimeout, а поток слушателя keyboard при этом жив и молчит.
Тесты дёргают таймер вручную (check_watchdog) с подменёнными часами и
heartbeat, keyboard подменён моками, лог пишется во временную папку.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

import hotkey
import settings as s
from hotkey import watchdog_reason


@pytest.fixture
def portable_settings(tmp_path, monkeypatch):
    """Настройки в tmp (портативный режим), чтобы не трогать реестр пользователя."""
    monkeypatch.setattr(s, "_app_dir", lambda: tmp_path)
    (tmp_path / "portable").touch()
    s.reset_store()
    yield tmp_path
    s.reset_store()


@pytest.fixture
def log_file(tmp_path, monkeypatch):
    """Лог хоткеев — во временный файл вместо %TEMP%."""
    path = tmp_path / "LogaShot_hotkey.log"
    monkeypatch.setattr(hotkey, "log_path", lambda: path)
    return path


@pytest.fixture
def mocked_keyboard(monkeypatch):
    """keyboard без настоящих хуков: запоминаем вызовы (hook/add_hotkey/unhook_all)."""
    calls = {"hooks": [], "hotkeys": [], "unhooks": 0}

    def hook(callback, suppress=False):
        calls["hooks"].append((callback, suppress))
        return callback

    def add_hotkey(combo, callback, suppress=False):
        calls["hotkeys"].append((combo, callback, suppress))
        return callback

    def unhook_all():
        calls["unhooks"] += 1

    monkeypatch.setattr(hotkey.keyboard, "hook", hook)
    monkeypatch.setattr(hotkey.keyboard, "add_hotkey", add_hotkey)
    monkeypatch.setattr(hotkey.keyboard, "unhook_all", unhook_all)
    return calls


def _reinstall_recorder(monkeypatch, listener):
    reasons = []
    monkeypatch.setattr(listener, "reinstall", reasons.append)
    return reasons


# --- watchdog: мёртвый хук против живого ---

def test_watchdog_reinstalls_when_hook_is_dead(portable_settings, mocked_keyboard,
                                               log_file, monkeypatch):
    """Тишина 61 с при активном пользователе → переустановка с причиной."""
    listener = hotkey.HotkeyListener()
    reasons = _reinstall_recorder(monkeypatch, listener)
    monkeypatch.setattr(hotkey, "_now", lambda: 1000.0)
    listener.reload()  # heartbeat-метка на 1000 с

    listener.check_watchdog(now=1061.0, idle_sec=2.0)  # тишина 61 с, ввод 2 с назад

    assert len(reasons) == 1
    assert "61" in reasons[0]  # в причине реальная цифра, а не «долго»


def test_watchdog_keeps_hook_alive_when_events_flow(portable_settings, mocked_keyboard,
                                                    log_file, monkeypatch):
    """Хук видел событие 45 с назад → переустановки нет, хотя тишина > 30 с."""
    listener = hotkey.HotkeyListener()
    reasons = _reinstall_recorder(monkeypatch, listener)
    monkeypatch.setattr(hotkey, "_now", lambda: 1000.0)
    listener.reload()
    heartbeat = next(cb for cb, suppress in mocked_keyboard["hooks"] if suppress is False)

    monkeypatch.setattr(hotkey, "_now", lambda: 1055.0)
    heartbeat(None)  # клавиша нажата — хук жив
    listener.check_watchdog(now=1100.0, idle_sec=1.0)  # тишина 45 с

    assert reasons == []


def test_watchdog_ignores_inactive_user(portable_settings, mocked_keyboard,
                                        log_file, monkeypatch):
    """Ночь/блокировка экрана: молчание хука законно, ложных переустановок нет."""
    listener = hotkey.HotkeyListener()
    reasons = _reinstall_recorder(monkeypatch, listener)
    monkeypatch.setattr(hotkey, "_now", lambda: 1000.0)
    listener.reload()

    listener.check_watchdog(now=9000.0, idle_sec=3600.0)  # ввод был час назад

    assert reasons == []


class _DeadThread:
    def is_alive(self):
        return False


class _DeadListener:
    """Слушатель keyboard, у которого поток-насос уже умер."""

    listening_thread = _DeadThread()


def test_watchdog_restarts_dead_listener_thread(portable_settings, mocked_keyboard,
                                                log_file, monkeypatch):
    """Поток-насос умер — переустановка сразу, без ожидания 60 с тишины."""
    listener = hotkey.HotkeyListener()
    reasons = _reinstall_recorder(monkeypatch, listener)
    monkeypatch.setattr(hotkey, "_now", lambda: 1000.0)
    listener.reload()
    monkeypatch.setattr(hotkey.keyboard, "_listener", _DeadListener())

    listener.check_watchdog(now=1000.5, idle_sec=0.0)

    assert reasons == ["поток слушателя keyboard не работает"]


def test_reinstall_not_more_than_once_per_30_seconds():
    """Порог «не чаще раза в 30 с» — на чистой функции решения."""
    # тишина 120 с, пользователь активен, но переставляли 10 с назад → ждём
    assert watchdog_reason(now=1200.0, last_event=1080.0,
                           last_reinstall=1190.0, idle_sec=1.0) is None
    # та же тишина, переставляли 40 с назад → пора
    assert watchdog_reason(now=1200.0, last_event=1080.0,
                           last_reinstall=1160.0, idle_sec=1.0) is not None
    # пользователь активен, тишина ровно на пороге 60 с → ещё не повод
    assert watchdog_reason(now=1060.0, last_event=1000.0,
                           last_reinstall=0.0, idle_sec=1.0) is None


# --- heartbeat ---

def test_heartbeat_updates_mark_and_counter(portable_settings, mocked_keyboard,
                                            log_file, monkeypatch):
    """Событие из хука обновляет метку «хук жив» и счётчик для лога."""
    listener = hotkey.HotkeyListener()
    monkeypatch.setattr(hotkey, "_now", lambda: 500.0)
    listener.reload()
    heartbeat = next(cb for cb, suppress in mocked_keyboard["hooks"] if suppress is False)
    assert listener.silence_sec(now=500.0) == 0.0  # тишина считается от установки

    monkeypatch.setattr(hotkey, "_now", lambda: 561.0)
    assert round(listener.silence_sec(now=561.0)) == 61  # без событий хук «молчит»

    heartbeat(None)  # пришло событие клавиатуры
    heartbeat(None)

    assert listener.events_seen() == 2
    assert listener.silence_sec(now=561.0) == 0.0


# --- лог переустановки ---

def test_reinstall_writes_reason_and_restarts_listener(portable_settings, mocked_keyboard,
                                                       log_file, monkeypatch):
    """Переустановка: рестарт потока слушателя + причина в логе + новые хуки."""
    listener = hotkey.HotkeyListener()
    restarted = []
    monkeypatch.setattr(listener, "_restart_listener", lambda: restarted.append(True))
    monkeypatch.setattr(hotkey, "_now", lambda: 1000.0)
    listener.reload()
    hooks_before = len(mocked_keyboard["hooks"])

    listener.reinstall("хук не видел событий 61 с, последний ввод в системе 2 с назад")

    text = log_file.read_text(encoding="utf-8")
    assert "переустановка хуков: хук не видел событий 61 с" in text
    assert restarted == [True]  # поток слушателя перезапускали
    assert len(mocked_keyboard["hooks"]) > hooks_before  # хуки поставлены заново


def test_install_log_has_real_values(portable_settings, mocked_keyboard, log_file):
    """Правило конкретики 29.11: в логе сочетания и тумблер, а не плейсхолдеры."""
    s.set_capture_hotkey("alt+z")

    hotkey.HotkeyListener().reload()

    text = log_file.read_text(encoding="utf-8")
    assert "захват=alt+z" in text
    assert "перехват PrtScr=вкл" in text
    assert "хуки установлены (смена настроек)" in text


def _tap_combo(matcher, mod_scan=56, key_scan=44):
    """Один физический нажим сочетания через матчер (модификатор + клавиша)."""
    event = hotkey.keyboard.KeyboardEvent
    kinds = hotkey.keyboard
    matcher(event(kinds.KEY_DOWN, mod_scan, "mod"))
    matcher(event(kinds.KEY_DOWN, key_scan, "key"))
    matcher(event(kinds.KEY_UP, key_scan, "key"))
    matcher(event(kinds.KEY_UP, mod_scan, "mod"))


def test_trigger_counter_visible_in_heartbeat_log(portable_settings, mocked_keyboard,
                                                  log_file, monkeypatch):
    """Счётчик срабатываний в логе: по нему пользователь проверяет, что хоткей
    срабатывает ровно один раз на нажатие (двойные срабатывания видны)."""
    monkeypatch.setattr(hotkey, "HEARTBEAT_LOG_SEC", 0.0)  # строка на каждом тике
    s.set_capture_hotkey("alt+z")
    listener = hotkey.HotkeyListener()
    fired = []
    listener.triggered.connect(lambda: fired.append(True))
    listener.reload()

    # действие дёргает свой матчер: два нажима — два срабатывания
    matcher = next(cb for cb, _ in mocked_keyboard["hooks"]
                   if isinstance(cb, hotkey._ComboHook))
    _tap_combo(matcher)
    _tap_combo(matcher)
    listener.check_watchdog(idle_sec=0.0)

    assert len(fired) == 2  # сигнал в главный поток дошёл
    text = log_file.read_text(encoding="utf-8")
    assert "сработаний: захват=2" in text


# --- подавление: точное, только финальная клавиша ---

def test_own_combo_uses_precise_matcher(portable_settings, mocked_keyboard, log_file):
    """Своё сочетание — свой матчер: гасит финальную клавишу, модификаторы
    проходят сквозь. Библиотечный suppress (add_hotkey) не используется.

    suppress на сочетании у keyboard блокирует физическое нажатие
    модификаторов и досылает вставленное нажатие на отпускании — отсюда
    залипающий Shift в чужих приложениях.
    """
    s.set_capture_hotkey("alt+z")
    s.set_quiet_hotkey("shift+v")

    hotkey.HotkeyListener().reload()

    matchers = [cb for cb, _ in mocked_keyboard["hooks"]
                if isinstance(cb, hotkey._ComboHook)]
    assert [m.combo for m in matchers] == ["alt+z", "shift+v"]
    assert mocked_keyboard["hotkeys"] == []  # add_hotkey больше не используется
    # подавление у матчеров включено (иначе хук не гасит), у heartbeat — нет
    suppress_flags = [suppress for _, suppress in mocked_keyboard["hooks"]]
    assert suppress_flags.count(True) == 3  # два матчера + перехват PrtScr
