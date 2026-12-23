"""Окна под курсором: список видимых окон и выбор верхнего по точке.

Чистое ядро (фильтры, выбор, перевод координат) отделено от Win32-обёртки:
обёртку в тестах подменяют, ядро проверяется обычными unit-тестами.

Координаты Win32 — физические пиксели (приложение per-monitor DPI aware v2),
координаты кадра — логические (DIP) относительно левого верхнего угла снимка.
"""

import sys
from typing import NamedTuple

# Оболочка Windows: панель задач и рабочий стол не снимаем
SHELL_CLASSES = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW")

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14


class Window(NamedTuple):
    """Окно из Win32: hwnd, прямоугольник в физических пикселях, класс, pid.

    visible/cloaked заполняет обёртка, а отсеивает их `is_candidate` — чтобы
    отбор окон проверялся обычными unit-тестами, без Win32.
    """

    hwnd: int
    rect: tuple  # (x, y, w, h)
    cls: str
    pid: int
    visible: bool = True  # IsWindowVisible
    cloaked: bool = False  # DWMWA_CLOAKED: окно есть, но не показано (UWP в фоне)


class Screen(NamedTuple):
    """Монитор: логическая и физическая геометрия плюс масштаб."""

    logical: tuple  # (x, y, w, h) — QScreen.geometry
    physical: tuple  # (x, y, w, h) — как в screengrab.physical_geometry
    dpr: float


def is_candidate(win, own_pid, excluded_classes=SHELL_CLASSES):
    """Окно можно снять: видимое, не cloaked, чужой процесс, непустое, не оболочка."""
    if not win.visible or win.cloaked:
        return False
    if win.pid == own_pid:
        return False
    if win.cls in excluded_classes:
        return False
    _, _, w, h = win.rect
    return w > 0 and h > 0


def to_logical(rect, screens):
    """Физический прямоугольник → логический глобальный.

    Экран берём по наибольшему пересечению; пересчёт — относительно его
    физического начала координат, как в screengrab.physical_geometry, только
    в обратную сторону. None — окно не попадает ни на один монитор.
    """
    best = None
    best_area = 0
    for screen in screens:
        px, py, pw, ph = screen.physical
        x1 = max(rect[0], px)
        y1 = max(rect[1], py)
        x2 = min(rect[0] + rect[2], px + pw)
        y2 = min(rect[1] + rect[3], py + ph)
        if x2 <= x1 or y2 <= y1:
            continue
        area = (x2 - x1) * (y2 - y1)
        if area > best_area:
            best_area = area
            best = screen
    if best is None:
        return None
    px, py = best.physical[0], best.physical[1]
    lx, ly = best.logical[0], best.logical[1]
    dpr = best.dpr or 1.0
    return (
        round(lx + (rect[0] - px) / dpr),
        round(ly + (rect[1] - py) / dpr),
        round(rect[2] / dpr),
        round(rect[3] / dpr),
    )


def to_frame(rect, origin):
    """Логический глобальный прямоугольник → координаты кадра."""
    return (rect[0] - origin[0], rect[1] - origin[1], rect[2], rect[3])


def build(windows, screens, origin, own_pid, excluded_classes=SHELL_CLASSES):
    """Окна (z-order сверху вниз) → прямоугольники кадра в том же порядке."""
    rects = []
    for win in windows:
        if not is_candidate(win, own_pid, excluded_classes):
            continue
        logical = to_logical(win.rect, screens)
        if logical is None:
            continue
        rects.append(to_frame(logical, origin))
    return rects


def pick(rects, point):
    """Верхнее окно под точкой: первое в z-order, содержащее её."""
    px, py = point
    for rect in rects:
        x, y, w, h = rect
        if x <= px < x + w and y <= py < y + h:
            return rect
    return None


def list_windows():
    """Окна верхнего уровня в порядке z-order (сверху вниз). Только чтение, без Qt.

    Границы — по DWM (без невидимой тени Windows 10/11); если DWM не ответил,
    берём GetWindowRect. Видимость и cloaked пишутся в `Window`, отсеивает их
    `is_candidate`. Сбойное окно пропускаем (причина — в stderr), весь список
    не теряем.
    """
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    try:
        dwmapi = ctypes.windll.dwmapi
    except (AttributeError, OSError):
        dwmapi = None

    def _dwm(hwnd, attribute, value):
        if dwmapi is None:
            return None
        try:
            return dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(hwnd), ctypes.c_int(attribute),
                ctypes.byref(value), ctypes.sizeof(value))
        except (AttributeError, OSError, ValueError):
            return None

    def _rect(hwnd):
        rect = wintypes.RECT()
        if _dwm(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, rect) == 0:
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w > 0 and h > 0:
                return (rect.left, rect.top, w, h)
        rect = wintypes.RECT()
        if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            return (0, 0, 0, 0)  # нулевой размер отсеет is_candidate
        return (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)

    def _cloaked(hwnd):
        value = wintypes.DWORD(0)
        return _dwm(hwnd, DWMWA_CLOAKED, value) == 0 and value.value != 0

    def _class(hwnd):
        buf = ctypes.create_unicode_buffer(256)
        length = user32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
        return buf.value if length else ""

    def _pid(hwnd):
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return pid.value

    windows = []

    def _callback(hwnd, _lparam):
        try:
            handle = int(hwnd)
            windows.append(Window(
                handle,
                _rect(handle),
                _class(handle),
                _pid(handle),
                bool(user32.IsWindowVisible(wintypes.HWND(handle))),
                _cloaked(handle),
            ))
        except Exception as exc:  # noqa: BLE001 — одно битое окно не ломает весь список
            print(f"Окно {hwnd} пропущено: {exc}", file=sys.stderr)
        return True

    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(enum_proc(_callback), 0)
    return windows
