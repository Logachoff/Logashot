"""«Открыть файл» — последний сохранённый скриншот с панелей.

Кнопка открывает сохранённый в ЭТОМ захвате файл через os.startfile; до
сохранения она приглушена и отвечает тостом «Сначала сохраните — Enter».
Холст поднимаем без показа оверлея: снапшот — сгенерированный pixmap,
финал «_finish» и тосты подменены.
"""

import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication

import canvas as canvas_mod
import settings as s
import storage
import theme
from overlay import CaptureOverlay

SELECTION = (10, 10, 400, 300)


@pytest.fixture(autouse=True)
def portable_settings(tmp_path, monkeypatch):
    """Настройки в tmp (портативный режим) — как в test_updates.

    Формат файла читается из настроек: без изоляции тесты зависели бы от
    выбора формата в реестре (storage/format=jpg) и падали, ожидая .png.
    """
    monkeypatch.setattr(s, "_app_dir", lambda: tmp_path)
    (tmp_path / "portable").touch()
    s.reset_store()
    # страховка: читаем именно временный settings.ini, а не реестр машины
    ini = Path(s.get_settings().fileName())
    assert (ini.parent, ini.name) == (tmp_path, "settings.ini")
    yield tmp_path
    s.reset_store()


@pytest.fixture(scope="module")
def overlay():
    QApplication.instance() or QApplication([])
    ov = CaptureOverlay()
    pm = QPixmap(800, 600)
    pm.fill(QColor(theme.BG))
    ov._snapshot = pm
    ov._screen = (0, 0, 800, 600)
    ov._snapshot_origin = QPoint(0, 0)
    ov._selection = SELECTION
    ov._finish_calls = []
    ov._finish = lambda: ov._finish_calls.append(True)
    yield ov


@pytest.fixture
def shots_dir(tmp_path, monkeypatch, overlay):
    """Папка сохранения — tmp: в Рисунки пользователя тесты не пишут."""
    monkeypatch.setattr(canvas_mod.storage, "shot_dir", lambda home: tmp_path)
    overlay._saved_path = None
    overlay._update_open_file_button()
    overlay._finish_calls.clear()
    return tmp_path


@pytest.fixture
def toasts(monkeypatch, overlay):
    """Перехват тостов холста: запоминаем тексты, окна не создаём."""
    shown = []
    monkeypatch.setattr(overlay, "_show_toast",
                        lambda text, *a, **kw: shown.append(text))
    return shown


def _button(overlay):
    return overlay._panel.button("open_file")


# --- путь запоминается при сохранении ---

def test_saved_path_remembered_on_enter(overlay, shots_dir):
    """Enter: файл записан по маске и запомнен — кнопка перестала быть приглушённой."""
    assert _button(overlay)._dimmed is True  # до сохранения
    overlay._confirm()
    saved = overlay._saved_path
    assert saved is not None and saved.is_file()
    assert saved.parent == shots_dir
    assert saved.name.startswith("LogaShot_") and saved.suffix == ".png"
    assert _button(overlay)._dimmed is False


def test_saved_path_remembered_on_ctrl_s(overlay, shots_dir, monkeypatch):
    """Ctrl+S: путь берём из диалога — кнопка открывает именно этот файл."""
    target = shots_dir / "diag.png"
    monkeypatch.setattr(canvas_mod.QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(target), "")))
    monkeypatch.setattr(canvas_mod.storage, "open_shots_folder",
                        lambda folder: None)
    overlay._save_as()
    assert overlay._saved_path == target
    assert target.is_file()
    assert _button(overlay)._dimmed is False


# --- состояние кнопки ---

def test_button_dimmed_until_save_and_toast_explains(overlay, shots_dir, toasts):
    """До сохранения кнопка приглушена, клик объясняет выход и не закрывает захват."""
    assert overlay._saved_path is None
    assert _button(overlay)._dimmed is True
    overlay._on_panel_action("open_file")
    assert toasts == ["Сначала сохраните — Enter"]
    assert not overlay._finish_calls  # захват остался жить


# --- открытие идёт через os.startfile ---

def test_open_file_calls_startfile_with_saved_path(overlay, shots_dir, toasts,
                                                   monkeypatch):
    """Открытие — тот же механизм, что у папки: os.startfile с нашим путём."""
    opened = []
    monkeypatch.setattr(canvas_mod.storage.os, "startfile",
                        lambda path: opened.append(path), raising=False)
    overlay._confirm()
    saved = overlay._saved_path
    overlay._finish_calls.clear()  # Enter захват закрыл — это его штатный путь

    overlay._on_panel_action("open_file")

    assert opened == [str(saved)]
    assert toasts[-1] == "Открываю файл"
    assert not overlay._finish_calls  # открытие файла захват не закрывает


def test_missing_file_gives_toast_and_dimms_button(overlay, shots_dir, toasts):
    """Файл удалили, папка пуста — открывать нечего: тост и приглушение."""
    overlay._confirm()
    overlay._saved_path.unlink()

    overlay._on_panel_action("open_file")

    assert toasts[-1] == "Сначала сохраните — Enter"
    assert _button(overlay)._dimmed is True


def test_startfile_error_does_not_break_capture(overlay, shots_dir, toasts,
                                                monkeypatch):
    """Просмотрщик упал — тост с причиной, захват жив (fail fast без падения)."""
    def boom(path):
        raise OSError("нет ассоциации")

    monkeypatch.setattr(canvas_mod.storage.os, "startfile", boom, raising=False)
    overlay._confirm()
    overlay._finish_calls.clear()  # Enter закрыл захват сам — это не наш путь

    overlay._on_panel_action("open_file")

    assert toasts[-1].startswith("Не удалось открыть файл — ")
    assert not overlay._finish_calls


# --- storage: сама функция открытия ---

def test_open_shot_file_raises_for_missing_path(tmp_path):
    with pytest.raises(OSError):
        storage.open_shot_file(tmp_path / "нет.png")


def test_open_shot_file_passes_existing_file(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(storage.os, "startfile",
                        lambda path: opened.append(path), raising=False)
    shot = tmp_path / "shot.png"
    shot.write_bytes(b"png")
    storage.open_shot_file(shot)
    assert opened == [str(shot)]


def test_file_name_dated_mask_used_by_save(overlay, shots_dir):
    """Маска имени не менялась: основа — дата-время и трёхзначный счётчик."""
    overlay._confirm()
    name = overlay._saved_path.name
    stamp = datetime.strptime(name[9:28], "%Y-%m-%d_%H-%M-%S")
    assert isinstance(stamp, datetime)
    assert name.endswith("_001.png")


# --- вариант Б: открывается последний скриншот папки ---

def test_new_capture_keeps_button_alive(overlay, shots_dir, toasts, monkeypatch):
    """Новый захват: путь прошлого захвата забыт, но кнопка жива — в папке есть файл."""
    opened = []
    monkeypatch.setattr(canvas_mod.storage.os, "startfile",
                        lambda path: opened.append(path), raising=False)
    overlay._confirm()
    saved = overlay._saved_path

    overlay._forget_saved()  # это делает CaptureOverlay.start() на новом захвате

    assert overlay._saved_path is None
    assert _button(overlay)._dimmed is False  # папка не пуста — открывать есть что
    overlay._on_panel_action("open_file")
    assert opened == [str(saved)]  # открылся последний скриншот папки


def test_opens_newest_shot_of_folder(overlay, shots_dir, toasts, monkeypatch):
    """Два файла в папке: открывается самый свежий по времени записи."""
    old = shots_dir / "LogaShot_2026-12-01_10-00-00_001.png"
    new = shots_dir / "LogaShot_2026-12-01_11-00-00_001.jpg"
    for path in (old, new):
        path.write_bytes(b"x")
    os.utime(old, (1_700_000_000, 1_700_000_000))
    os.utime(new, (1_700_100_000, 1_700_100_000))
    opened = []
    monkeypatch.setattr(canvas_mod.storage.os, "startfile",
                        lambda path: opened.append(path), raising=False)
    overlay._saved_path = None

    overlay._on_panel_action("open_file")

    assert opened == [str(new)]
    assert toasts[-1] == "Открываю файл"


def test_foreign_files_are_not_screenshots(overlay, shots_dir, toasts, monkeypatch):
    """Чужой файл в папке не считается скриншотом: кнопка приглушена."""
    (shots_dir / "заметка.txt").write_text("не скриншот", encoding="utf-8")
    (shots_dir / "фото.jpg").write_bytes(b"x")  # имя не по маске
    opened = []
    monkeypatch.setattr(canvas_mod.storage.os, "startfile",
                        lambda path: opened.append(path), raising=False)
    overlay._saved_path = None

    assert _button(overlay)._dimmed is True
    overlay._on_panel_action("open_file")
    assert opened == []
    assert toasts[-1] == "Сначала сохраните — Enter"


def test_pin_window_inherits_current_capture_file(overlay, shots_dir):
    """Пин-окно — тот же захват: кнопка там видит файл, сохранённый в оверлее."""
    import pin as pin_mod

    overlay._confirm()
    saved = overlay._saved_path

    win = pin_mod.PinWindow(overlay)
    try:
        assert win._saved_path == saved
        assert win._panel.button("open_file")._dimmed is False
    finally:
        win.close()
