"""P1: окно первого запуска (фича v0.2) — содержимое по моку v2.12
и флаг одноразового показа (тот же, что у тоста 18.10 — тост заменён).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
from PySide6.QtWidgets import QLabel, QPushButton

import settings as s
from firstrun import (
    FirstRunWindow,
    button_text,
    headline,
    items,
    show_first_run,
    subtitle,
)


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


def test_window_contains_all_items(qapp):
    win = FirstRunWindow()
    texts = [label.text() for label in win.findChildren(QLabel)]
    assert headline() in texts
    assert subtitle() in texts
    rows = items()
    for _, text in rows:
        assert text in texts  # все 4 пункта — дословно из мока
    buttons = [b.text() for b in win.findChildren(QPushButton)]
    assert button_text() in buttons
    assert len(rows) == 4


def test_first_run_shown_once(tmp_path, monkeypatch):
    """Чистый профиль → окно есть; после закрытия флаг стоит → не показываем."""
    monkeypatch.setattr(s, "_app_dir", lambda: tmp_path)
    (tmp_path / "portable").touch()
    s.reset_store()
    try:
        assert not s.first_run_done()
        win = show_first_run()
        assert win is not None
        assert s.first_run_done()  # флаг выставлен сразу при показе
        win.close()
        assert show_first_run() is None  # второй раз — не показываем
    finally:
        s.reset_store()
