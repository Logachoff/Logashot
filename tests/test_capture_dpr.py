""" R04: physical capture и явные logical → physical преобразования."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import QApplication

import canvas as canvas_mod
import mailer
import quiet
import screengrab
import settings
from overlay import CaptureOverlay
from pin import PinWindow


class FakeClipboard:
    def __init__(self):
        self.pixmap = QPixmap()
        self.writes = 0

    def setPixmap(self, pixmap):
        self.pixmap = QPixmap(pixmap)
        self.writes += 1

    def setText(self, text):
        pass


class FakeScreen:
    def __init__(self, logical, dpr, pixmap):
        self._geometry = QRect(*logical)
        self._dpr = dpr
        self._pixmap = pixmap
        self.grab_calls = 0

    def geometry(self):
        return self._geometry

    def devicePixelRatio(self):
        return self._dpr

    def grabWindow(self, handle):
        self.grab_calls += 1
        assert handle == 0
        return self._pixmap


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated_owner_state(tmp_path, monkeypatch, app):
    (tmp_path / "portable").touch()
    monkeypatch.setattr(settings, "_app_dir", lambda: tmp_path)
    settings.reset_store()
    settings.set_watermark_enabled(False)
    clipboard = FakeClipboard()
    monkeypatch.setattr(QGuiApplication, "clipboard", lambda: clipboard)
    yield clipboard
    settings.reset_store()


def _markers(width, height):
    return {
        (0, 0): QColor(250, 10, 90),
        (width - 1, 0): QColor(10, 240, 80),
        (0, height - 1): QColor(20, 90, 250),
        (width - 1, height - 1): QColor(240, 180, 20),
        (width // 2, 0): QColor(180, 30, 220),
        (60, 45): QColor(1, 220, 190),
    }


def _physical_pixmap(width, height, dpr):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(20, 40, 60))
    for point, color in _markers(width, height).items():
        image.setPixelColor(*point, color)
    result = QPixmap.fromImage(image)
    result.setDevicePixelRatio(dpr)
    return result


def _assert_markers(frame, width, height):
    image = frame.toImage()
    assert all(image.pixelColor(*point) == color
               for point, color in _markers(width, height).items())


def _overlay_with(frame, logical, selection=(40, 30, 200, 100)):
    overlay = CaptureOverlay()
    overlay._snapshot = frame
    overlay._snapshot_origin = QPoint(logical[0], logical[1])
    overlay._screen = logical
    overlay._selection = selection
    overlay.setGeometry(QRect(*logical))
    overlay._finish_calls = []
    overlay._finish = lambda: overlay._finish_calls.append(True)
    overlay._show_toast = lambda *args, **kwargs: None
    return overlay


@pytest.mark.parametrize("physical,logical", [
    ((1920, 1080), (0, 0, 1280, 720)),
    ((2560, 1600), (0, 0, 1707, 1067)),
])
def test_r04_normal_capture_preserves_physical_pixels_and_export_scale(
        physical, logical, monkeypatch, isolated_owner_state):
    width, height = physical
    dpr = 1.5
    source = _physical_pixmap(width, height, dpr)
    screen = FakeScreen(logical, dpr, source)
    monkeypatch.setattr(QGuiApplication, "screens", lambda: [screen])
    overlay = _overlay_with(source, logical)
    try:
        grabbed = overlay._grab_desktop(QRect(*logical))
        assert screen.grab_calls == 1
        quiet_frame = screengrab.grab_screen(screen)

        overlay._snapshot = grabbed
        exported = overlay._render_final()
        overlay._copy_to_clipboard()
        ocr_inputs = []
        monkeypatch.setattr(overlay._ocr, "start", lambda image: ocr_inputs.append(image))
        overlay._recognize_region(overlay._selection)
        image = grabbed.toImage()
        quiet_image = quiet_frame
        actual = {
            "grab_dpr": grabbed.devicePixelRatio(),
            "grab_size": [grabbed.width(), grabbed.height()],
            "quiet_size": [quiet_frame.width(), quiet_frame.height()],
            "export_size": [exported.width(), exported.height()],
            "clipboard_size": [isolated_owner_state.pixmap.width(),
                               isolated_owner_state.pixmap.height()],
            "ocr_size": [ocr_inputs[0].width(), ocr_inputs[0].height()],
            "markers": all(image.pixelColor(*point) == color
                           for point, color in _markers(width, height).items()),
            "quiet_markers": all(quiet_image.pixelColor(*point) == color
                                 for point, color in _markers(width, height).items()),
            "export_origin_marker": exported.toImage().pixelColor(0, 0) == QColor(1, 220, 190),
        }
        assert actual == {
            "grab_dpr": dpr,
            "grab_size": list(physical),
            "quiet_size": list(physical),
            "export_size": [300, 150],
            "clipboard_size": [300, 150],
            "ocr_size": [300, 150],
            "markers": True,
            "quiet_markers": True,
            "export_origin_marker": True,
        }
    finally:
        overlay.close()


def test_r04_gdi_fallback_receives_physical_geometry(monkeypatch):
    logical = (0, 0, 1280, 720)
    source = QPixmap(1280, 720)
    source.fill(QColor(0, 0, 0))
    screen = FakeScreen(logical, 1.5, source)
    monkeypatch.setattr(QGuiApplication, "screens", lambda: [screen])
    calls = []
    fallback = QImage(1920, 1080, QImage.Format.Format_RGB32)
    fallback.fill(QColor(20, 40, 60))

    def fake_gdi(rect):
        calls.append(rect)
        return fallback

    monkeypatch.setattr(screengrab, "grab_gdi", fake_gdi)
    overlay = CaptureOverlay()
    try:
        grabbed = overlay._grab_desktop(QRect(*logical))
        assert calls == [QRect(0, 0, 1920, 1080)]
        assert screen.grab_calls == 1
        assert (grabbed.width(), grabbed.height()) == (1920, 1080)
        assert grabbed.devicePixelRatio() == 1.5
    finally:
        overlay.close()


@pytest.mark.parametrize("path", ["enter", "save_as", "mail"])
@pytest.mark.parametrize("scale,expected", [(100, (300, 150)), (50, (150, 75))])
def test_r04_file_and_mail_apply_user_scale_once(
        path, scale, expected, tmp_path, monkeypatch, isolated_owner_state):
    logical = (0, 0, 1280, 720)
    overlay = _overlay_with(_physical_pixmap(1920, 1080, 1.5), logical)
    overlay._scale_percent = scale
    monkeypatch.setattr(canvas_mod.storage, "shot_dir", lambda home: tmp_path)
    monkeypatch.setattr(canvas_mod.storage, "open_shots_folder", lambda folder: None)
    monkeypatch.setattr(canvas_mod.QFileDialog, "getSaveFileName", staticmethod(
        lambda *args, **kwargs: (str(tmp_path / "chosen.png"), "PNG (*.png)")))
    monkeypatch.setattr(canvas_mod.tempfile, "gettempdir", lambda: str(tmp_path))
    mailed = []

    def capture_mail(attachment):
        mailed.append(QImage(str(attachment)))

    monkeypatch.setattr(mailer, "send_mail", capture_mail)
    try:
        if path == "enter":
            overlay._confirm()
            result = QImage(str(overlay._saved_path))
            assert isolated_owner_state.pixmap.size().width() == 300
            assert isolated_owner_state.pixmap.size().height() == 150
        elif path == "save_as":
            overlay._save_as()
            result = QImage(str(tmp_path / "chosen.png"))
        else:
            overlay._send_mail()
            assert len(mailed) == 1
            result = mailed[0]
        assert not result.isNull()
        assert (result.width(), result.height()) == expected
        assert overlay._finish_calls == [True]
    finally:
        overlay.close()


def test_r04_dpr_1_preserves_previous_pixels_and_sizes(
        monkeypatch, isolated_owner_state):
    logical = (0, 0, 640, 480)
    source = _physical_pixmap(640, 480, 1.0)
    screen = FakeScreen(logical, 1.0, source)
    monkeypatch.setattr(QGuiApplication, "screens", lambda: [screen])
    overlay = _overlay_with(source, logical)
    try:
        grabbed = overlay._grab_desktop(QRect(*logical))
        assert grabbed.toImage().bits().tobytes() == source.toImage().bits().tobytes()
        assert grabbed.devicePixelRatio() == 1.0
        overlay._snapshot = grabbed
        expected = source.toImage().copy(QRect(40, 30, 200, 100))
        actual = overlay._render_final()
        assert actual.devicePixelRatio() == 1.0
        assert (actual.width(), actual.height()) == (200, 100)
        assert actual.toImage().bits().tobytes() == expected.bits().tobytes()
        overlay._copy_to_clipboard()
        assert isolated_owner_state.pixmap.toImage().bits().tobytes() == expected.bits().tobytes()
    finally:
        overlay.close()


def test_r04_fractional_dpr_125_uses_explicit_source_and_output_sizes(monkeypatch):
    physical = (2000, 1500)
    logical = (0, 0, 1600, 1200)
    source = _physical_pixmap(*physical, 1.25)
    screen = FakeScreen(logical, 1.25, source)
    monkeypatch.setattr(QGuiApplication, "screens", lambda: [screen])
    overlay = _overlay_with(source, logical)
    try:
        grabbed = overlay._grab_desktop(QRect(*logical))
        overlay._snapshot = grabbed
        exported = overlay._render_final()
        assert (grabbed.width(), grabbed.height()) == physical
        assert grabbed.devicePixelRatio() == 1.25
        assert (exported.width(), exported.height()) == (250, 125)
        _assert_markers(grabbed, *physical)
    finally:
        overlay.close()


def _overlay_with_completed_mosaic():
    logical = (0, 0, 1280, 720)
    source = _physical_pixmap(1920, 1080, 1.5)
    image = source.toImage()
    secrets = (QColor(255, 0, 255), QColor(0, 255, 255))
    for y in range(75, 105):
        for x in range(90, 150):
            image.setPixelColor(x, y, secrets[0] if (x + y) % 2 else secrets[1])
    source = QPixmap.fromImage(image)
    source.setDevicePixelRatio(1.5)
    overlay = _overlay_with(source, logical)
    overlay._place_object({"type": "blur", "rect": (60, 50, 40, 20)})
    overlay._drag_blur_idx = None
    return overlay, secrets


def test_r04_completed_mosaic_and_annotation_keep_physical_coordinates():
    overlay, secrets = _overlay_with_completed_mosaic()
    overlay._place_object({
        "type": "frame", "rect": (120, 50, 40, 30), "color": "#12ab34",
    })
    try:
        result = overlay._render_final().toImage()
        assert (result.width(), result.height()) == (300, 150)
        for y in range(30, 60):
            for x in range(30, 90):
                assert result.pixelColor(x, y) not in secrets
        assert result.pixelColor(150, 30) == QColor("#12ab34")
    finally:
        overlay.close()


def test_r04_pin_preview_uses_physical_mosaic_source():
    overlay, secrets = _overlay_with_completed_mosaic()
    pin = PinWindow(overlay)
    pin.setGeometry(0, 0, 1280, 720)
    pin._header_h = 0
    pin._zoom = 1.0
    pin._offset = (0.0, 0.0)
    target = QPixmap(1920, 1080)
    target.setDevicePixelRatio(1.5)
    control = QPixmap(1920, 1080)
    control.setDevicePixelRatio(1.5)
    try:
        objects = pin._objects
        pin._objects = []
        pin.render(control)
        assert control.toImage().pixelColor(90, 75) in secrets
        pin._objects = objects
        pin._blur_dirty = True
        pin.render(target)
        result = target.toImage()
        for y in range(75, 105):
            for x in range(90, 150):
                assert result.pixelColor(x, y) not in secrets
    finally:
        pin.close()
        overlay.close()


def test_r04_pin_exports_same_physical_frame_and_scale():
    logical = (0, 0, 1280, 720)
    overlay = _overlay_with(_physical_pixmap(1920, 1080, 1.5), logical)
    pin = PinWindow(overlay)
    try:
        assert pin._frame_size() == (1280, 720)
        exported = pin._render_final()
        assert (exported.width(), exported.height()) == (300, 150)
        assert exported.toImage().pixelColor(0, 0) == QColor(1, 220, 190)
        pin._scale_percent = 50
        scaled = pin._scaled_for_file(exported)
        assert (scaled.width(), scaled.height()) == (150, 75)
    finally:
        pin.close()
        overlay.close()


def test_r04_single_negative_origin_keeps_logical_mapping(monkeypatch):
    logical = (-1280, 0, 1280, 720)
    source = _physical_pixmap(1920, 1080, 1.5)
    screen = FakeScreen(logical, 1.5, source)
    monkeypatch.setattr(QGuiApplication, "screens", lambda: [screen])
    overlay = _overlay_with(source, logical)
    try:
        grabbed = overlay._grab_desktop(QRect(*logical))
        overlay._snapshot = grabbed
        assert overlay._to_frame((40, 30)) == (40, 30)
        assert overlay._to_view((40, 30)) == (40, 30)
        assert (overlay._render_final().width(), overlay._render_final().height()) == (300, 150)
        _assert_markers(grabbed, 1920, 1080)
    finally:
        overlay.close()


def test_r04_quiet_failure_does_not_create_file_or_success(tmp_path, monkeypatch):
    shots = tmp_path / "shots"
    shots.mkdir()
    existing = shots / "existing.png"
    existing.write_bytes(b"keep")
    monkeypatch.setattr(quiet, "screens", lambda: [object()])

    def fail(screen):
        raise OSError("BitBlt failed")

    monkeypatch.setattr(quiet.screengrab, "grab_screen", fail)
    with pytest.raises(OSError, match="BitBlt"):
        quiet.capture(shots_dir=shots)
    assert list(shots.iterdir()) == [existing]
