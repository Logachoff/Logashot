"""Авто-выделение окна под курсором.

Чистое ядро — выбор верхнего окна, фильтры и перевод координат; оверлей —
подсветка, клик по окну и ручное выделение драгом. Win32 не вызываем: список
окон в тестах подменяем.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

import geometry
import settings
import theme
import winlist
from overlay import CaptureOverlay

SCREEN = winlist.Screen((0, 0, 1920, 1080), (0, 0, 1920, 1080), 1.0)
SCALED = winlist.Screen((0, 0, 1536, 864), (0, 0, 1920, 1080), 1.25)
# Второй монитор справа: логический 1536×864 при физическом 1920×1080 (125 %)
SECOND = winlist.Screen((1920, 0, 1536, 864), (1920, 0, 1920, 1080), 1.25)


def _win(hwnd, rect, cls="MainWindow", pid=4242):
    return winlist.Window(hwnd, rect, cls, pid)


# --- чистое ядро ---

def test_pick_returns_topmost_window_under_point():
    rects = [(0, 0, 500, 400), (100, 100, 200, 150)]
    assert winlist.pick(rects, (150, 150)) == (0, 0, 500, 400)


def test_pick_returns_none_outside_windows():
    assert winlist.pick([(0, 0, 100, 100)], (150, 150)) is None


def test_own_and_shell_windows_are_not_candidates():
    assert not winlist.is_candidate(_win(1, (0, 0, 10, 10), pid=777), 777)
    assert not winlist.is_candidate(_win(2, (0, 0, 10, 10), "Shell_TrayWnd"), 1)
    assert not winlist.is_candidate(_win(3, (0, 0, 0, 10)), 1)
    assert winlist.is_candidate(_win(4, (0, 0, 10, 10)), 1)


def test_build_keeps_z_order_and_drops_foreign_shell_and_offscreen():
    windows = [
        _win(1, (0, 0, 1920, 40), "Shell_TrayWnd"),
        _win(2, (100, 100, 400, 300), pid=777),  # наш процесс
        _win(3, (200, 150, 300, 200)),
        _win(4, (5000, 5000, 100, 100)),  # мимо мониторов
    ]
    assert winlist.build(windows, [SCREEN], (0, 0), 777) == [(200, 150, 300, 200)]


def test_to_logical_uses_screen_scale():
    assert winlist.to_logical((100, 50, 250, 125), [SCALED]) == (80, 40, 200, 100)


def test_to_logical_without_screen_returns_none():
    assert winlist.to_logical((5000, 5000, 10, 10), [SCREEN]) is None


def test_to_frame_subtracts_snapshot_origin():
    assert winlist.to_frame((100, 100, 50, 50), (40, 20)) == (60, 80, 50, 50)


def test_invisible_and_cloaked_windows_are_not_candidates():
    hidden = _win(1, (0, 0, 100, 100))._replace(visible=False)
    cloaked = _win(2, (0, 0, 100, 100))._replace(cloaked=True)
    assert not winlist.is_candidate(hidden, 1)
    assert not winlist.is_candidate(cloaked, 1)
    assert winlist.build([hidden, cloaked], [SCREEN], (0, 0), 1) == []


def test_to_logical_on_second_screen_with_another_scale():
    # окно целиком на втором мониторе (125 %): физические 2000,100 → логические 1984,80
    assert winlist.to_logical((2000, 100, 250, 125), [SCREEN, SECOND]) == (1984, 80, 200, 100)


def test_to_logical_prefers_screen_with_larger_overlap():
    # большая часть окна на первом мониторе (100 %), хвост — на втором (125 %)
    assert winlist.to_logical((1700, 100, 400, 200), [SCREEN, SECOND]) == (1700, 100, 400, 200)


# --- оверлей ---

SNAP_RECTS = [(100, 100, 400, 300), (600, 100, 200, 200)]


@pytest.fixture
def overlay(monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(settings, "panel_mode", lambda: settings.MODE_IMMEDIATE)
    ov = CaptureOverlay()
    pm = QPixmap(1920, 1080)
    pm.fill(QColor("#ffffff"))
    ov._snapshot = pm
    ov._screen = (0, 0, 1920, 1080)
    ov._snapshot_origin = QPoint(0, 0)
    ov._selection = None
    ov._snap_enabled = True
    ov._snap_rects = list(SNAP_RECTS)
    ov._hover_rect = None
    ov._snap_pending = None
    ov._fit_to_active_screen = lambda: None  # геометрию окна не трогаем
    ov._panel_calls = []
    ov._show_panel = lambda: ov._panel_calls.append(True)
    ov._finish = lambda: None
    yield ov


def _event(kind, pos):
    return QMouseEvent(kind, QPointF(*pos), Qt.MouseButton.LeftButton,
                       Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)


def _move(ov, pos):
    ov.mouseMoveEvent(_event(QEvent.Type.MouseMove, pos))


def _press(ov, pos):
    ov.mousePressEvent(_event(QEvent.Type.MouseButtonPress, pos))


def _release(ov, pos):
    ov.mouseReleaseEvent(_event(QEvent.Type.MouseButtonRelease, pos))


def test_hover_highlights_window_under_cursor(overlay):
    _move(overlay, (150, 150))
    assert overlay._hover_rect == SNAP_RECTS[0]


def test_hover_clears_outside_windows(overlay):
    _move(overlay, (150, 150))
    _move(overlay, (50, 50))
    assert overlay._hover_rect is None


def test_hover_ignored_when_selection_exists(overlay):
    overlay._selection = (10, 10, 100, 100)
    _move(overlay, (150, 150))
    assert overlay._hover_rect is None


def test_click_takes_window_and_shows_panel(overlay):
    _press(overlay, (150, 150))
    _release(overlay, (150, 150))
    assert overlay._selection == SNAP_RECTS[0]
    assert overlay._panel_calls


def test_click_with_micro_move_still_takes_window(overlay):
    _press(overlay, (150, 150))
    _move(overlay, (153, 152))
    assert overlay._selection is None  # выделение ещё не рисуется
    _release(overlay, (153, 152))
    assert overlay._selection == SNAP_RECTS[0]


def test_drag_selects_manually(overlay):
    _press(overlay, (150, 150))
    _move(overlay, (400, 350))
    _release(overlay, (400, 350))
    assert overlay._selection == geometry.normalize_rect((150, 150), (400, 350))
    assert overlay._snap_pending is None


def test_drag_outside_windows_selects_manually(overlay):
    _press(overlay, (50, 50))
    _move(overlay, (300, 200))
    _release(overlay, (300, 200))
    assert overlay._selection == geometry.normalize_rect((50, 50), (300, 200))


def test_snap_disabled_keeps_manual_behaviour(overlay):
    overlay._snap_enabled = False
    _press(overlay, (150, 150))
    _move(overlay, (153, 152))
    _release(overlay, (153, 152))
    assert overlay._selection == (150, 150, 24, 24)


def test_no_snap_when_selection_already_exists(overlay):
    overlay._selection = (0, 0, 50, 50)
    _press(overlay, (150, 150))
    _move(overlay, (153, 152))
    _release(overlay, (153, 152))
    assert overlay._selection == (150, 150, 24, 24)


def test_snap_frame_paints_accent_outside_and_haze_inside(overlay):
    img = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#ffffff"))
    painter = QPainter(img)
    overlay._paint_snap_frame(painter, QRect(100, 100, 200, 100))
    painter.end()
    assert img.pixelColor(99, 150) == QColor(theme.ACCENT)
    assert img.pixelColor(150, 150) != QColor("#ffffff")


def test_move_within_tolerance_still_takes_window(overlay):
    _press(overlay, (150, 150))
    _move(overlay, (162, 150))  # ровно порог 12 px — это ещё клик
    assert overlay._selection is None
    _release(overlay, (162, 150))
    assert overlay._selection == SNAP_RECTS[0]


def test_move_past_tolerance_selects_manually(overlay):
    _press(overlay, (150, 150))
    _move(overlay, (163, 150))  # 13 px — уже драг
    _release(overlay, (163, 150))
    assert overlay._selection == (150, 150, 24, 24)
    assert overlay._snap_pending is None


def test_click_clamps_window_to_screen(overlay):
    overlay._snap_rects = [(1800, 1000, 300, 200)]  # окно выходит за правый и нижний край
    _press(overlay, (1850, 1050))
    _release(overlay, (1850, 1050))
    assert overlay._selection == (1620, 880, 300, 200)


def test_empty_window_list_keeps_manual_behaviour(overlay):
    overlay._snap_rects = []
    _move(overlay, (150, 150))
    assert overlay._hover_rect is None
    _press(overlay, (150, 150))
    _release(overlay, (150, 150))
    assert overlay._selection is None  # клик без движения выделения не создаёт
    _press(overlay, (150, 150))
    _move(overlay, (400, 350))
    _release(overlay, (400, 350))
    assert overlay._selection == geometry.normalize_rect((150, 150), (400, 350))
