""", часть 5: точное подавление финальной клавиши своего сочетания.

Свой матчер (_ComboHook) гасит только нажатие/отпускание финальной клавиши,
модификаторы проходят сквозь; библиотечный suppress keyboard не используется —
именно он блокировал модификаторы и подсовывал вставленные нажатия.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

import hotkey
import settings as s

ALT, Z, CTRL, SHIFT, V, F9, PRTSCR = 56, 44, 29, 42, 47, 67, 55


def _ev(kind, code, keypad=False):
    return hotkey.keyboard.KeyboardEvent(kind, code, "key", is_keypad=keypad)


def _down(code, keypad=False):
    return _ev(hotkey.keyboard.KEY_DOWN, code, keypad)


def _up(code, keypad=False):
    return _ev(hotkey.keyboard.KEY_UP, code, keypad)


@pytest.fixture
def fired():
    return []


def _hook(combo, fired):
    return hotkey._ComboHook(combo, lambda: fired.append(1))


# --- финальная клавиша и модификаторы ---

def test_final_key_press_is_suppressed_and_fires_once(fired):
    hook = _hook("alt+z", fired)
    assert hook(_down(ALT)) is True   # модификатор проходит
    assert hook(_down(Z)) is False    # финальная клавиша — подавлена
    assert fired == [1]


def test_final_key_release_is_suppressed_too(fired):
    """Отпускание погашенного нажатия тоже гасим: приложение не видит пары."""
    hook = _hook("alt+z", fired)
    hook(_down(ALT))
    hook(_down(Z))
    assert hook(_up(Z)) is False
    assert hook(_up(ALT)) is True     # отпускание модификатора — сквозь


def test_modifiers_always_pass_through(fired):
    """Ни один модификатор не блокируется — это и был источник залипания."""
    hook = _hook("ctrl+alt+shift+z", fired)
    for code in (CTRL, 57629, ALT, 57400, SHIFT, 54):
        assert hook(_down(code)) is True, code
        assert hook(_up(code)) is True, code
    assert fired == []  # финальной клавиши не было


def test_final_key_without_modifiers_is_typed(fired):
    """Одиночная z без модификаторов — обычный ввод, не сочетание."""
    hook = _hook("alt+z", fired)
    assert hook(_down(Z)) is True
    assert hook(_up(Z)) is True
    assert fired == []


def test_extra_modifier_breaks_match(fired):
    """Ctrl+Alt+Z — не наше сочетание: клавиша уходит приложению."""
    hook = _hook("alt+z", fired)
    hook(_down(CTRL))
    hook(_down(ALT))
    assert hook(_down(Z)) is True
    assert fired == []


def test_repeat_fires_once_and_stays_suppressed(fired):
    """Автоповтор финальной клавиши: действие один раз, события гасятся."""
    hook = _hook("alt+z", fired)
    hook(_down(ALT))
    assert hook(_down(Z)) is False
    assert hook(_down(Z)) is False  # автоповтор — тихо
    assert hook(_up(Z)) is False
    assert hook(_down(Z)) is False  # второе физическое нажатие — второе срабатывание
    assert fired == [1, 1]


def test_single_key_combo(fired):
    """Сочетание из одной клавиши (F9) работает без модификаторов."""
    hook = _hook("f9", fired)
    assert hook(_down(F9)) is False
    assert hook(_up(F9)) is False
    assert fired == [1]


def test_numpad_asterisk_not_confused_with_prtscr(fired):
    """"num *" и PrtScr делят scan 55: PrtScr проходит, NumPad-* — сочетание."""
    hook = _hook("num *", fired)
    assert hook(_down(PRTSCR, keypad=False)) is True  # PrtScr чужой
    assert fired == []
    assert hook(_down(PRTSCR, keypad=True)) is False  # NumPad-*
    assert fired == [1]


def test_combo_without_key_rejected():
    with pytest.raises(ValueError):
        hotkey._ComboHook("ctrl+alt", lambda: None)


# --- установка хуков ---

@pytest.fixture
def portable(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "_app_dir", lambda: tmp_path)
    (tmp_path / "portable").touch()
    s.reset_store()
    yield tmp_path
    s.reset_store()


@pytest.fixture
def mocked_keyboard(monkeypatch, tmp_path):
    """keyboard без настоящих хуков: запоминаем, что и как поставлено."""
    calls = {"hooks": [], "hotkeys": []}

    def hook(callback, suppress=False):
        calls["hooks"].append((callback, suppress))
        return callback

    def add_hotkey(combo, callback, suppress=False):
        calls["hotkeys"].append((combo, callback, suppress))
        return callback

    monkeypatch.setattr(hotkey.keyboard, "hook", hook)
    monkeypatch.setattr(hotkey.keyboard, "add_hotkey", add_hotkey)
    monkeypatch.setattr(hotkey.keyboard, "unhook_all", lambda: None)
    # лог хоткеев — во временную папку теста, а не в %TEMP% пользователя
    monkeypatch.setattr(hotkey, "log_path",
                        lambda: tmp_path / "LogaShot_hotkey.log")
    return calls


def _matchers(calls):
    return [cb for cb, _ in calls["hooks"] if isinstance(cb, hotkey._ComboHook)]


def test_own_combo_installed_as_blocking_matcher(portable, mocked_keyboard):
    """Своё сочетание — наш матчер (блокирующий хук), а не add_hotkey."""
    s.set_capture_hotkey("alt+z")
    s.set_quiet_hotkey("shift+v")

    hotkey.HotkeyListener().reload()

    matchers = _matchers(mocked_keyboard)
    assert [m.combo for m in matchers] == ["alt+z", "shift+v"]
    suppress_flags = {cb.combo: suppress for cb, suppress in mocked_keyboard["hooks"]
                      if isinstance(cb, hotkey._ComboHook)}
    assert set(suppress_flags.values()) == {True}  # блокирующий хук — иначе не гасит
    assert mocked_keyboard["hotkeys"] == []  # библиотечный suppress не используем


def test_prtscr_hooks_untouched(portable, mocked_keyboard):
    """PrtScr-перехват — по-прежнему собственный низкоуровневый хук."""
    s.set_capture_hotkey("alt+z")
    s.set_suppress_prtscr(True)

    hotkey.HotkeyListener().reload()

    prtscr = [cb for cb, suppress in mocked_keyboard["hooks"]
              if suppress and not isinstance(cb, hotkey._ComboHook)]
    # два PrtScr-хука: перехват системного снимка и тихий Shift+PrtScr
    assert len(prtscr) == 2


def test_heartbeat_hook_still_first_and_passthrough(portable, mocked_keyboard):
    """Heartbeat не сломан: он ставится первым и без подавления."""
    listener = hotkey.HotkeyListener()
    listener.reload()

    first, suppress = mocked_keyboard["hooks"][0]
    assert first == listener.heartbeat and suppress is False
    listener.heartbeat(None)
    assert listener.events_seen() == 1


def test_matcher_passes_events_needed_by_heartbeat(fired):
    """Всё, кроме финальной клавиши, проходит — счётчик событий не голодает."""
    hook = _hook("alt+z", fired)
    assert hook(_down(ALT)) is True
    assert hook(_down(100)) is True   # посторонняя клавиша
    assert hook(_down(Z)) is False
