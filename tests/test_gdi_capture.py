""" R05: проверяемые Win32-результаты и детерминированная очистка."""

import ctypes
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import QApplication

import main
import quiet
import screengrab
from overlay import CaptureOverlay

SCREEN_DC = 100
MEM_DC = 200
BITMAP = 300
OLD_BITMAP = 777


class FakeWin32:
    def __init__(self, journal, fail=None, width=4, height=3):
        self.journal = journal
        self.fail = fail
        self.width = width
        self.height = height

    def __getattr__(self, name):
        def call(*args):
            self.journal.append((name, args))
            if name == "GetDC":
                return 0 if self.fail == "GetDC" else SCREEN_DC
            if name == "CreateCompatibleDC":
                return 0 if self.fail == "CreateCompatibleDC" else MEM_DC
            if name == "CreateCompatibleBitmap":
                return 0 if self.fail == "CreateCompatibleBitmap" else BITMAP
            if name == "SelectObject":
                selections = [entry for entry in self.journal if entry[0] == name]
                if self.fail == "SelectObject" and len(selections) == 1:
                    return 0
                return OLD_BITMAP if len(selections) == 1 else BITMAP
            if name == "BitBlt":
                return 0 if self.fail == "BitBlt" else 1
            if name == "GetDIBits":
                if self.fail == "GetDIBits":
                    return 0
                payload = bytearray([16, 32, 48, 255] * (self.width * self.height))
                payload[:4] = bytes((90, 10, 250, 255))
                ctypes.memmove(args[4].value, bytes(payload), len(payload))
                return self.height
            if name in ("ReleaseDC", "DeleteObject", "DeleteDC"):
                return 1
            raise AssertionError(name)

        return call


def _install_win32(monkeypatch, fail=None, width=4, height=3):
    journal = []
    user32 = FakeWin32(journal, fail, width, height)
    gdi32 = FakeWin32(journal, fail, width, height)
    monkeypatch.setattr(
        screengrab.ctypes, "windll", SimpleNamespace(user32=user32, gdi32=gdi32))
    return journal


def _calls(journal, name):
    return [args for called, args in journal if called == name]


def _names(journal):
    return [name for name, args in journal]


def _assert_common_cleanup(journal):
    assert _calls(journal, "DeleteObject") == [(BITMAP,)]
    assert _calls(journal, "DeleteDC") == [(MEM_DC,)]
    assert _calls(journal, "ReleaseDC") == [(0, SCREEN_DC)]


@pytest.mark.parametrize("failed_call", ["BitBlt", "GetDIBits"])
def test_r05_win32_failure_is_raised_and_resources_released(monkeypatch, failed_call):
    journal = _install_win32(monkeypatch, failed_call)
    with pytest.raises(OSError, match=failed_call):
        screengrab.grab_gdi(QRect(0, 0, 4, 3))
    assert _names(journal) == [
        "GetDC", "CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject",
        failed_call, "SelectObject", "DeleteObject", "DeleteDC", "ReleaseDC",
    ] if failed_call == "BitBlt" else [
        "GetDC", "CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject",
        "BitBlt", "SelectObject", "GetDIBits", "DeleteObject", "DeleteDC", "ReleaseDC",
    ]
    assert _calls(journal, "SelectObject") == [(MEM_DC, BITMAP), (MEM_DC, OLD_BITMAP)]
    _assert_common_cleanup(journal)


def test_r05_bitmap_is_deselected_before_getdibits_and_cleanup_on_success(monkeypatch):
    journal = _install_win32(monkeypatch)
    image = screengrab.grab_gdi(QRect(0, 0, 4, 3))
    assert not image.isNull()
    assert (image.width(), image.height()) == (4, 3)
    assert image.format() == QImage.Format.Format_RGB32
    assert image.pixelColor(0, 0) == QColor(250, 10, 90)
    assert image.pixelColor(3, 2) == QColor(48, 32, 16)
    assert _names(journal) == [
        "GetDC", "CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject",
        "BitBlt", "SelectObject", "GetDIBits", "DeleteObject", "DeleteDC", "ReleaseDC",
    ]
    assert _calls(journal, "SelectObject") == [(MEM_DC, BITMAP), (MEM_DC, OLD_BITMAP)]
    _assert_common_cleanup(journal)


@pytest.mark.parametrize("failed_call,expected", [
    ("GetDC", ["GetDC"]),
    ("CreateCompatibleDC", ["GetDC", "CreateCompatibleDC", "ReleaseDC"]),
    ("CreateCompatibleBitmap", [
        "GetDC", "CreateCompatibleDC", "CreateCompatibleBitmap", "DeleteDC", "ReleaseDC",
    ]),
    ("SelectObject", [
        "GetDC", "CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject",
        "DeleteObject", "DeleteDC", "ReleaseDC",
    ]),
])
def test_r05_partial_resource_failures_clean_only_acquired_handles(
        monkeypatch, failed_call, expected):
    journal = _install_win32(monkeypatch, failed_call)
    with pytest.raises(OSError, match=failed_call):
        screengrab.grab_gdi(QRect(0, 0, 4, 3))
    assert _names(journal) == expected
    if failed_call == "GetDC":
        assert _calls(journal, "ReleaseDC") == []
    else:
        assert _calls(journal, "ReleaseDC") == [(0, SCREEN_DC)]
    if failed_call in ("GetDC", "CreateCompatibleDC"):
        assert _calls(journal, "DeleteDC") == []
    else:
        assert _calls(journal, "DeleteDC") == [(MEM_DC,)]
    if failed_call == "SelectObject":
        assert _calls(journal, "DeleteObject") == [(BITMAP,)]
    else:
        assert _calls(journal, "DeleteObject") == []


def test_r05_image_data_exception_restores_bitmap_and_cleans_in_order(monkeypatch):
    journal = _install_win32(monkeypatch)

    def fail_image_data(image):
        raise RuntimeError("image buffer unavailable")

    monkeypatch.setattr(screengrab, "_image_data", fail_image_data)
    with pytest.raises(RuntimeError, match="image buffer unavailable"):
        screengrab.grab_gdi(QRect(0, 0, 4, 3))
    assert _names(journal) == [
        "GetDC", "CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject",
        "BitBlt", "SelectObject", "DeleteObject", "DeleteDC", "ReleaseDC",
    ]
    assert _calls(journal, "SelectObject") == [(MEM_DC, BITMAP), (MEM_DC, OLD_BITMAP)]
    _assert_common_cleanup(journal)


class _InvisibleOverlay:
    def isVisible(self):
        return False


def test_r05_quiet_oserror_keeps_existing_file_and_uses_error_path(
        tmp_path, monkeypatch, capsys):
    existing = tmp_path / "existing.png"
    existing.write_bytes(b"keep")
    monkeypatch.setattr(quiet, "screens", lambda: [object()])

    def fail(screen):
        raise OSError("GetDIBits failed")

    monkeypatch.setattr(quiet.screengrab, "grab_screen", fail)
    notified = []
    result = main._run_quiet_capture(
        _InvisibleOverlay(), notified.append, capture=lambda: quiet.capture(shots_dir=tmp_path))
    assert result is None
    assert notified == [quiet.fail_text()]
    assert "GetDIBits failed" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [existing]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("failed_call", ["BitBlt", "GetDIBits"])
def test_r05_normal_capture_boundary_reports_error_without_overlay(
        monkeypatch, app, capsys, failed_call):
    logical = QRect(0, 0, 1280, 720)
    mono = QPixmap(1280, 720)
    mono.fill(QColor(0, 0, 0))

    class Screen:
        def geometry(self):
            return logical

        def devicePixelRatio(self):
            return 1.5

        def grabWindow(self, handle):
            return mono

    journal = _install_win32(monkeypatch, failed_call, 1920, 1080)
    monkeypatch.setattr(QGuiApplication, "screens", lambda: [Screen()])
    overlay = CaptureOverlay()
    notified = []
    try:
        main._start_capture(overlay, notified.append)
        assert not overlay.isVisible()
        assert notified == ["Скриншот не создан — попробуйте ещё раз"]
        assert failed_call in capsys.readouterr().err
        assert _calls(journal, "DeleteObject") == [(BITMAP,)]
        assert _calls(journal, "DeleteDC") == [(MEM_DC,)]
        assert _calls(journal, "ReleaseDC") == [(0, SCREEN_DC)]
    finally:
        overlay.close()
