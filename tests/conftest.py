"""Общая изоляция системного буфера обмена для synthetic/Qt-тестов."""

import sys
from pathlib import Path

import pytest
from PySide6.QtGui import QGuiApplication, QPixmap

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


class _Clipboard:
    def __init__(self):
        self.pixmap = None
        self._text = ""

    def setPixmap(self, pixmap):
        self.pixmap = QPixmap(pixmap)

    def setText(self, text):
        self._text = text

    def text(self):
        return self._text


@pytest.fixture(autouse=True)
def isolated_system_clipboard(monkeypatch):
    clipboard = _Clipboard()
    monkeypatch.setattr(QGuiApplication, "clipboard", lambda: clipboard)
    return clipboard
