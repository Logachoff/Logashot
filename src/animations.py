"""Анимация прозрачности окна. Ссылку на анимацию хранит вызывающий виджет."""

from PySide6.QtCore import QEasingCurve, QPropertyAnimation

_FADE_MS = 180  # внутри диапазона 150–250 мс (решение 13.10)
_EASING = QEasingCurve.Type.OutCubic


def fade_widget(widget, start, end, duration=_FADE_MS, parent=None):
    """Анимация windowOpacity виджета от start до end.

    Возвращает QPropertyAnimation; вызывающий должен удержать ссылку,
    пока анимация не закончится (обычно parent=widget).
    """
    anim = QPropertyAnimation(widget, b"windowOpacity", parent or widget)
    anim.setDuration(duration)
    anim.setEasingCurve(_EASING)
    widget.setWindowOpacity(start)
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.start()
    return anim
