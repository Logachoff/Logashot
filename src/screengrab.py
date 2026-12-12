"""Захват кадра монитора: Qt-путь + GDI-фолбэк (сессия 7, баг 15 dogfooding).

Под RDP (и на части удалённых сессий) `QScreen.grabWindow` отдаёт чёрный
кадр — тогда снимаем через GDI BitBlt по DC экрана. Оба хелпера раньше
жили в overlay.py; их использует и тихий захват всех экранов (quiet.py),
поэтому код вынесен в общий модуль — реализация одна на два пути.

Кадр монитора отдаётся QImage в физических пикселях: он же уходит и в файл
тихого захвата (Per-Monitor V2).
"""

import ctypes
import struct

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage, QPixmap


def as_image(frame):
    """QPixmap|QImage → QImage: пиксели как есть, без масштабирования."""
    return frame.toImage() if isinstance(frame, QPixmap) else frame


def mono(frame):
    """Кадр целиком одного цвета (обычно чёрного) — признак сбоя захвата
    под RDP (баг 15 dogfooding)."""
    img = as_image(frame)
    if img.isNull():
        return True
    if img.width() < 2 or img.height() < 2:
        return True
    first = img.pixelColor(0, 0)
    # пробы по углам и центру: монохромный кадр = сбой
    for x, y in ((img.width() - 1, 0), (0, img.height() - 1),
                 (img.width() - 1, img.height() - 1),
                 (img.width() // 2, img.height() // 2)):
        if img.pixelColor(x, y) != first:
            return False
    return True


def _image_data(img):
    """Адрес пиксельных данных QImage для Win32: PySide6 отдаёт memoryview.

    Раньше здесь стоял int(img.bits) — на memoryview (PySide6 6.12) это
    ValueError, то есть GDI-фолбэк падал вместо кадра (найдено в).
    """
    view = img.bits()
    if isinstance(view, memoryview):
        return ctypes.addressof(ctypes.c_char.from_buffer(view))
    return int(view)


def grab_gdi(rect):
    """Запасной захват через GDI BitBlt — под RDP Qt-путь даёт чёрный кадр,
    а BitBlt через DC экрана обычно работает. rect — физические пиксели."""
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    w, h = rect.width(), rect.height()
    screen_dc = user32.GetDC(0)
    if not screen_dc:
        raise OSError("GetDC вернул NULL")
    mem_dc = None
    bmp = None
    old_bmp = None
    try:
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        if not mem_dc:
            raise OSError("CreateCompatibleDC вернул NULL")
        bmp = gdi32.CreateCompatibleBitmap(screen_dc, w, h)
        if not bmp:
            raise OSError("CreateCompatibleBitmap вернул NULL")
        old_bmp = gdi32.SelectObject(mem_dc, bmp)
        if not old_bmp or old_bmp == -1:
            old_bmp = None
            raise OSError("SelectObject не выбрал bitmap")
        SRCCOPY = 0x00CC0020
        if not gdi32.BitBlt(
                mem_dc, 0, 0, w, h, screen_dc, rect.x(), rect.y(), SRCCOPY):
            raise OSError("BitBlt вернул 0")
        img = QImage(w, h, QImage.Format.Format_RGB32)
        bi_size = 40
        bi = struct.pack("<IiiHHIIiiII", bi_size, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        restored = gdi32.SelectObject(mem_dc, old_bmp)
        if not restored or restored == -1:
            raise OSError("SelectObject не восстановил bitmap")
        old_bmp = None
        if not gdi32.GetDIBits(
                mem_dc, bmp, 0, h, ctypes.c_void_p(_image_data(img)), bi, 0):
            raise OSError("GetDIBits вернул 0")
        return img
    finally:
        if old_bmp:
            gdi32.SelectObject(mem_dc, old_bmp)
        if bmp:
            gdi32.DeleteObject(bmp)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(0, screen_dc)


def physical_geometry(screen):
    """Прямоугольник монитора в физических пикселях (для GDI-фолбэка).

    QScreen.geometry — логические (DIP) координаты; BitBlt работает в
    физических, поэтому умножаем на devicePixelRatio этого монитора.
    """
    g = screen.geometry()
    dpr = screen.devicePixelRatio()
    return QRect(round(g.x() * dpr), round(g.y() * dpr),
                 round(g.width() * dpr), round(g.height() * dpr))


def grab_screen(screen):
    """Полный кадр монитора в физических пикселях; чёрный кадр → GDI."""
    pm = screen.grabWindow(0)
    if mono(pm):  # RDP: Qt-путь иногда даёт чёрный кадр
        return grab_gdi(physical_geometry(screen))
    return pm.toImage()
