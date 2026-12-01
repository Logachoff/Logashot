"""Выбор формата файла png/jpg: настройка, имя, счётчик, запись.

Один ключ настроек, три пути записи (Enter, Ctrl+S, тихий захват) и счётчик
имён, который обязан видеть файлы ОБОИХ расширений — иначе jpg затрёт png
в ту же секунду.
"""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QApplication

import canvas as canvas_mod
import quiet
import settings as s
import storage

NOW = datetime(2026, 12, 1, 16, 0, 0)
JPEG_MAGIC = b"\xff\xd8"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def portable(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "_app_dir", lambda: tmp_path)
    (tmp_path / "portable").touch()
    s.reset_store()
    yield tmp_path
    s.reset_store()


# --- настройка ---

def test_format_default_is_png(portable):
    assert s.file_format() == "png"


def test_format_roundtrip(portable):
    s.set_file_format("jpg")
    assert s.file_format() == "jpg"
    s.reset_store()  # перечитали из settings.ini рядом с exe
    assert s.file_format() == "jpg"


def test_broken_format_falls_back_to_png(portable):
    s._store().setValue("storage/format", "webp")
    assert s.file_format() == "png"


def test_unknown_format_rejected(portable):
    with pytest.raises(ValueError):
        s.set_file_format("bmp")


def test_runtime_rejects_unknown_format():
    with pytest.raises(ValueError):
        storage.file_name(NOW, 1, ext="gif")


# --- имя файла и счётчик ---

def test_name_gets_extension():
    assert storage.file_name(NOW, 1, ext="png").endswith("_001.png")
    assert storage.file_name(NOW, 1, ext="jpg").endswith("_001.jpg")
    assert storage.file_name(NOW, 2, monitor=1, ext="jpg").endswith("_002_мон1.jpg")


def test_counter_sees_both_extensions():
    """jpg №1 занимает номер: следующий png в ту же секунду получит 002."""
    names = ["LogaShot_2026-12-01_16-00-00_001.jpg"]
    assert storage.next_counter(names, NOW) == 2
    names = ["LogaShot_2026-12-01_16-00-00_001.png"]
    assert storage.next_counter(names, NOW) == 2
    # оба расширения вместе не затирают друг друга
    names = ["LogaShot_2026-12-01_16-00-00_001.png",
             "LogaShot_2026-12-01_16-00-00_002.jpg"]
    assert storage.next_counter(names, NOW) == 3


def test_format_to_qt_writer():
    assert storage.writer_for("png") == "PNG"
    assert storage.writer_for("jpg") == "JPG"
    assert storage.writer_for("webp") == "PNG"  # битое → png
    assert storage.ext_for("jpg") == "jpg"
    assert storage.ext_for("webp") == "png"


# --- реальная запись ---

def test_jpg_really_written_by_canvas(portable, tmp_path, monkeypatch):
    """Enter при формате jpg: файл .jpg, сигнатура JPEG — картинка не пустая."""
    QApplication.instance() or QApplication([])
    import theme
    from overlay import CaptureOverlay

    s.set_file_format("jpg")
    monkeypatch.setattr(canvas_mod.storage, "shot_dir", lambda home: tmp_path)
    ov = CaptureOverlay()
    pm = QPixmap(120, 80)
    pm.fill(QColor(theme.BG))
    saved = ov._save_file(pm)

    assert saved.suffix == ".jpg"
    assert saved.read_bytes()[:2] == JPEG_MAGIC
    assert saved.stat().st_size > 0


def test_png_still_default_writer(portable, tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    import theme
    from overlay import CaptureOverlay

    monkeypatch.setattr(canvas_mod.storage, "shot_dir", lambda home: tmp_path)
    ov = CaptureOverlay()
    pm = QPixmap(60, 40)
    pm.fill(QColor(theme.BG))
    saved = ov._save_file(pm)

    assert saved.suffix == ".png"
    assert saved.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_quiet_capture_uses_settings_format(portable, tmp_path, monkeypatch):
    """Тихий захват всех экранов пишет тот же формат, что и Enter."""
    s.set_file_format("jpg")
    image = QImage(40, 30, QImage.Format.Format_RGB32)
    image.fill(QColor("#102040"))
    monkeypatch.setattr(quiet, "screens", lambda: [object()])
    monkeypatch.setattr(quiet.screengrab, "grab_screen", lambda screen: image)

    saved = quiet.capture(shots_dir=tmp_path)

    assert len(saved) == 1
    assert saved[0].suffix == ".jpg"
    assert saved[0].read_bytes()[:2] == JPEG_MAGIC


def test_quiet_file_names_keep_monitor_suffix(tmp_path):
    names = quiet.file_names(NOW, 1, 2, ext="jpg")
    assert names == ["LogaShot_2026-12-01_16-00-00_001_мон1.jpg",
                     "LogaShot_2026-12-01_16-00-00_001_мон2.jpg"]


def test_counter_does_not_overwrite_other_format(tmp_path):
    """Интеграция с папкой: png и jpg одной секунды живут рядом, оба целы."""
    written = []
    for fmt in ("png", "jpg"):
        counter = storage.next_counter((p.name for p in tmp_path.iterdir()), NOW)
        name = storage.file_name(NOW, counter, ext=storage.ext_for(fmt))
        (tmp_path / name).write_bytes(b"x")
        written.append(name)
    assert len(set(written)) == 2
    assert len(list(tmp_path.iterdir())) == 2


# --- окно настроек ---

def test_settings_window_has_format_row(portable, app):
    import panel

    s.set_file_format("jpg")
    win = panel.SettingsWindow()
    try:
        items = [win._format.itemData(i) for i in range(win._format.count())]
        assert items == ["png", "jpg"]
        win.set_format(s.file_format())
        assert win._format.currentData() == "jpg"
        chosen = []
        win.format_chosen.connect(chosen.append)
        win._format.setCurrentIndex(win._format.findData("png"))
        assert chosen == ["png"]
    finally:
        win.close()


def test_settings_window_wired_to_settings(portable, app):
    """Окно из трея применяет выбор сразу: сигнал → ключ настроек."""
    import tray

    win = tray.create_settings_window()
    try:
        win._format.setCurrentIndex(win._format.findData("jpg"))
        assert s.file_format() == "jpg"
        win.set_format(s.file_format())
        assert win._format.currentData() == "jpg"
    finally:
        win.close()
