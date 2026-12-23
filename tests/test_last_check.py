""", часть 2: последняя проверка обновлений на карточке (список доработок).

Результат каждой завершённой проверки ложится в настройки (одна строка
«состояние|версия|метка»), карточка «О программе» показывает его при
открытии, новая проверка перезаписывает прежний.
"""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
from PySide6.QtWidgets import QApplication

import about
import settings as s
import updates
import version

MOMENT = datetime(2026, 12, 1, 16, 0, 0)


def _server_tag_above_app():
    """Тег сервера заведомо выше версии приложения.

    Иначе ответ будет «актуальная», а не «доступна новее»: тест ломался на
    каждом бампе версии (0.6.0 → 0.7.0), теперь от версии не зависит.
    """
    major, minor, _patch = (int(part) for part in version.VERSION.split(".")[:3])
    return f"v{major}.{minor + 1}.0"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def portable(tmp_path, monkeypatch):
    """Настройки в tmp: реестр тесты не трогают."""
    monkeypatch.setattr(s, "_app_dir", lambda: tmp_path)
    (tmp_path / "portable").touch()
    s.reset_store()
    yield tmp_path
    s.reset_store()


@pytest.fixture
def fixed_now(monkeypatch):
    """Фиксированное «сейчас» для карточки и записи в настройки."""
    class _FixedDatetime:
        @staticmethod
        def now():
            return MOMENT

        fromisoformat = staticmethod(datetime.fromisoformat)

    monkeypatch.setattr(about, "datetime", _FixedDatetime)
    monkeypatch.setattr(s, "datetime", _FixedDatetime)
    return MOMENT


# --- хранение ---

@pytest.mark.parametrize("state, found", [
    (updates.ACTUAL, "0.5.1"),
    (updates.NEWER, "0.6.0"),
    (updates.ERROR, ""),
])
def test_last_check_roundtrip_all_states(portable, state, found):
    s.set_last_update_check(state, found, MOMENT)
    assert s.last_update_check() == (state, found, MOMENT)


def test_last_check_absent_and_broken(portable):
    assert s.last_update_check() is None  # до первой проверки строки нет
    # битые записи: чужое состояние, мусор вместо метки, обрезанная строка
    for raw in ("неизвестно|0.5.1|2026-12-01T16:00:00",
                "actual|0.5.1|не дата",
                "actual|0.5.1"):
        s._store().setValue(s.UPDATE_CHECK_KEY, raw)
        assert s.last_update_check() is None, raw


def test_last_check_rejects_unknown_state(portable):
    with pytest.raises(ValueError):
        s.set_last_update_check("klingon", "0.5.1", MOMENT)


def test_last_check_states_match_updates_constants(portable):
    """Строковые состояния в настройках — те же, что отдаёт updates."""
    for state in (updates.ACTUAL, updates.NEWER, updates.ERROR):
        s.set_last_update_check(state, "", MOMENT)
        assert s.last_update_check()[0] == state


def test_checker_records_result(portable, monkeypatch):
    """Результат пишется в настройки на общем выходе проверки (оба входа)."""
    monkeypatch.setattr(updates, "_fetch_json",
                        lambda url, done: done({"tag_name": "v9.9.9"}, None))
    checker = updates.UpdateChecker()
    checker.start()
    state, found, when = s.last_update_check()
    assert (state, found) == (updates.NEWER, "9.9.9")
    assert isinstance(when, datetime)


def test_checker_records_error(portable, monkeypatch):
    """Сеть не ответила — тоже результат: «проверка не удалась» с временем."""
    monkeypatch.setattr(updates, "_fetch_json",
                        lambda url, done: done(None, "нет связи"))
    updates.UpdateChecker().start()
    state, found, _ = s.last_update_check()
    assert (state, found) == (updates.ERROR, "")


# --- карточка ---

def test_card_shows_last_check_on_open(portable, app):
    s.set_last_update_check(updates.ACTUAL, "0.5.1", MOMENT)
    dlg = about.AboutDialog()
    try:
        assert dlg.result_row.isHidden() is False
        assert dlg.result_label.text() == (
            "Проверено 01.12.2026 16:00 · на GitHub: v0.5.1 · у вас актуальная")
        assert dlg.download_button.isHidden() is True
    finally:
        dlg.close()


def test_card_without_last_check_has_no_line(portable, app):
    dlg = about.AboutDialog()
    try:
        assert dlg.result_row.isHidden() is True
        assert dlg.result_label.text() == ""
    finally:
        dlg.close()


def test_card_shows_newer_with_download(portable, app):
    s.set_last_update_check(updates.NEWER, "0.6.0", MOMENT)
    dlg = about.AboutDialog()
    try:
        assert dlg.result_label.text() == (
            "Доступна v0.6.0 · проверено 01.12.2026 16:00")
        assert dlg.download_button.isHidden() is False
    finally:
        dlg.close()


def test_card_shows_failed_check(portable, app):
    s.set_last_update_check(updates.ERROR, "", MOMENT)
    dlg = about.AboutDialog()
    try:
        assert dlg.result_label.text() == "Проверка не удалась · 01.12.2026 16:00"
        assert dlg.download_button.isHidden() is True
    finally:
        dlg.close()


def test_new_check_overwrites_card_and_settings(portable, app, fixed_now,
                                                monkeypatch):
    """Новая проверка перезаписывает и строку на карточке, и настройки."""
    s.set_last_update_check(updates.ACTUAL, "0.5.1", datetime(2026, 11, 1, 9, 30))
    dlg = about.AboutDialog()
    try:
        assert "0.5.1" in dlg.result_label.text()
        tag = _server_tag_above_app()
        found = tag[1:]
        monkeypatch.setattr(updates, "_fetch_json",
                            lambda url, done: done({"tag_name": tag}, None))
        dlg.check_button.click()
        assert dlg.result_label.text() == (
            f"Доступна {tag} · проверено 01.12.2026 16:00")
        assert s.last_update_check() == (updates.NEWER, found, MOMENT)
    finally:
        dlg.close()

    # карточка переоткрыта (новый экземпляр читает настройки) — строка новая
    fresh = about.AboutDialog()
    try:
        assert found in fresh.result_label.text()
    finally:
        fresh.close()
