"""Общие панели захвата и пина. Геометрия рядов — в panel_layout."""

from functools import lru_cache

from PySide6.QtCore import QCoreApplication, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

import hotkey
import icons
import panel_layout
import settings
import storage
import theme
import toast as toast_mod

_BTN = 40  # сторона кнопки панели, px (мок:.tb)
_GHOST_DELTA = 6  # ghost меньше обычной: 34 px
_ICON = 20  # иконка обычной кнопки; ghost — на 3 px меньше
_PRESS_SCALE = 0.93  # «утопление» кнопки при нажатии
_CLICK_SLOP = 4  # сдвиг монограммы, после которого это уже не клик, px


@lru_cache(maxsize=128)
def _dot_image(color, diameter, ring, dpr):
    """Растеризуем концентрические заливки один раз в сетку пикселей экрана."""
    side = round((30 if ring else diameter) * dpr)
    factor = 8
    size = side * factor
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    center = QPointF(size / 2, size / 2)
    unit = dpr * factor
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    if ring:
        path = QPainterPath()
        path.addEllipse(center, size / 2, size / 2)
        path.addEllipse(center, size / 2 - 2 * unit, size / 2 - 2 * unit)
        painter.fillPath(path, QColor(ring))
    radius = min(size / 2, diameter * unit / 2)
    painter.setBrush(QColor(theme.LINE))
    painter.drawEllipse(center, radius, radius)
    radius -= 1.5 * unit
    painter.setBrush(QColor(color))
    painter.drawEllipse(center, radius, radius)
    painter.end()
    dot = image.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    dot.setDevicePixelRatio(dpr)
    return dot


def _draw_dot(painter, rect, color, diameter, ring=None):
    """Общая точка панели, плашки и палитры. Без дробного сдвига при 125/150 %."""
    dot = _dot_image(color, diameter, ring, painter.device().devicePixelRatioF())
    transform = painter.deviceTransform()
    center = transform.map(QRectF(rect).center())
    origin = QPointF(round(center.x() - dot.width() / 2),
                     round(center.y() - dot.height() / 2))
    painter.drawImage(transform.inverted()[0].map(origin), dot)


class TitleButton(QAbstractButton):
    """Кнопка шапки окна (− ▢ ✕): своя SVG-иконка, hover как у панели;
    у «закрыть» hover — --ann-red (разрушающее действие)."""

    def __init__(self, icon, tooltip, parent, danger=False):
        super().__init__(parent)
        self._icon = icon
        self._danger = danger
        self.setFixedSize(30, 24)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hovered = self.underMouse()
        if hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            if self._danger:
                painter.setBrush(QColor(theme.ANN_RED))
            else:
                painter.setBrush(QColor(255, 255, 255, 18))  # rgba(.07) из токенов
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 6, 6)
        color = theme.BG if hovered else theme.GRAY
        pm = icons.pixmap(self._icon, color, 14, self.devicePixelRatioF())
        painter.drawPixmap((self.width() - 14) // 2, (self.height() - 14) // 2, pm)
        painter.end()


class IconButton(QAbstractButton):
    """Кнопка панели: своя SVG-иконка, hover/нажатие (scale.93)/фокус-кольцо.

    Веса (спецификация 17.10): accent — заливка --accent и подпись (только «Копировать»); обычная — полный размер; ghost —
    меньше на _GHOST_DELTA, иконка --muted с прозрачностью, при hover
    загорается.
    """

    def __init__(self, name, tooltip, parent=None, *,
                 accent=False, ghost=False, badge="", brand=False):
        super().__init__(parent)
        self._name = name
        self._accent = accent
        self._ghost = ghost
        self._badge = badge
        self._brand = brand
        self._active = False  # активный инструмент (подсветка --navy)
        self._dimmed = False  # действие сейчас недоступно (нет файла)
        self._fill_color = theme.ANN_RED  # для кнопки «Цвет»: точка текущего цвета
        self._press_pos = None  # где нажали монограмму (клик ≠ драг)

        self._badge_font = QFont(self.font())
        self._badge_font.setPixelSize(9)
        self._badge_font.setBold(True)

        self._icon = _ICON
        if ghost:
            self.setFixedSize(_BTN - _GHOST_DELTA, _BTN - _GHOST_DELTA)
        elif brand:
            self.setFixedSize(30, _BTN)  # монограмма чуть уже обычной (мок)
        else:
            self.setFixedSize(_BTN, _BTN)
        if name == "copy":
            font = self.font()
            font.setPixelSize(13)
            font.setWeight(QFont.Weight.DemiBold)
            self.setFont(font)
            self.setText(QCoreApplication.translate("panel", "Копировать"))
            self.setFixedSize(max(126, self.fontMetrics().horizontalAdvance(self.text()) + 46), _BTN)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_badge(self, text):
        """Бейдж в углу кнопки (текущий % масштаба)."""
        self._badge = text
        self.update()

    def set_fill_color(self, hex_color):
        """Цвет заливки иконки (точка текущего цвета аннотаций)."""
        if self._fill_color != hex_color:
            self._fill_color = hex_color
            self.update()

    def set_active(self, active):
        """Подсветка активного инструмента (фон --navy)."""
        self._active = active
        self.update()

    def set_dimmed(self, dimmed):
        """Приглушить кнопку: действие сейчас недоступно («Открыть файл»).

        Кнопка остаётся нажимаемой — клик объясняет тостом, что сделать.
        """
        self._dimmed = dimmed
        self.update()

    def mousePressEvent(self, event):
        # монограмма открывает «О программе» : запоминаем точку нажатия,
        # чтобы отличить клик от таскания панели за кнопку
        if self._brand and event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._press_pos is not None:
            moved = (event.globalPosition().toPoint()
                     - self._press_pos).manhattanLength()
            self._press_pos = None
            if moved > _CLICK_SLOP:
                # утащили кнопку — это драг, а не клик: диалог не открываем
                self.setDown(False)
                self.update()
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dpr = self.devicePixelRatioF()
        # приглушённая кнопка не подсвечивается: она отвечает, но действие
        # сейчас недоступно («Открыть файл» до сохранения)
        hovered = self.underMouse() and not self._dimmed

        # фон кнопки
        painter.setPen(Qt.PenStyle.NoPen)
        if self._accent:
            bg = QColor(theme.ACCENT)
            if hovered:
                bg = bg.darker(115)  # производная акцента (как #2f4ae0 в прототипе)
            painter.setBrush(bg)
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 10, 10)
        elif self._active:
            painter.setBrush(QColor(theme.NAVY))  # активный инструмент
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 10, 10)
        elif hovered and not self._brand:
            painter.setBrush(QColor(255, 255, 255, 18))  # rgba(255,255,255,.07) из токенов
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 10, 10)

        # содержимое: иконка scale.93 вокруг центра; обходим painter.scale,
        # иначе бейдж тоже масштабируется и обрезается границами кнопки
        # (баг 4 dogfooding).
        if self._brand:
            painter.setOpacity(1.0 if hovered else 0.45)
        elif self._ghost and not hovered:
            painter.setOpacity(0.85)  # ghost приглушён, но рабочий (мок v2.11)
        if self._dimmed:
            painter.setOpacity(0.4)  # недоступное действие читается как выключенное

        icon_color = self._icon_color(hovered)
        icon_size = self._icon
        if self._brand:
            icon_size = 16
        elif self._ghost:
            icon_size -= 3
        icon_rect = QRect((self.width() - icon_size) // 2,
                          (self.height() - icon_size) // 2,
                          icon_size, icon_size)
        if self.isDown():
            cx, cy = self.width() / 2, self.height() / 2
            x = cx - (cx - icon_rect.x()) * _PRESS_SCALE
            y = cy - (cy - icon_rect.y()) * _PRESS_SCALE
            w = icon_rect.width() * _PRESS_SCALE
            h = icon_rect.height() * _PRESS_SCALE
            icon_rect = QRect(round(x), round(y), round(w), round(h))
        if self._name == "copy":
            icon_rect.moveLeft(12)
            painter.setPen(QColor(theme.BG))
            painter.drawText(self.rect().adjusted(38, 0, -6, 0),
                             Qt.AlignmentFlag.AlignCenter, self.text())
        if self._active:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.OCR_GLOW), 1))
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -2, -2), 8, 8)
            painter.drawLine(13, self.height() - 4, self.width() - 13, self.height() - 4)
        if self._name == "color":
            _draw_dot(painter, self.rect(), icon_color, round(icon_rect.width() * 7 / 12) + 3)
        else:
            painter.drawPixmap(icon_rect, icons.pixmap(self._name, icon_color, icon_size, dpr))

        # бейдж рисуем без scale — иначе уходит за края кнопки
        if self._badge:
            painter.setFont(self._badge_font)
            painter.setPen(QColor(theme.BG if hovered else theme.GRAY))
            painter.drawText(self.rect().adjusted(0, 0, -3, -2),
                             Qt.AlignmentFlag.AlignRight
                             | Qt.AlignmentFlag.AlignBottom,
                             self._badge)

        # фокус-кольцо --accent
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.ACCENT), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -2, -2), 10, 10)
        painter.end()

    def _icon_color(self, hovered):
        if self._name == "color":
            return self._fill_color  # точка — сам цвет аннотации
        if self._accent or self._active or hovered:
            return theme.BG
        if self._ghost:
            return theme.LINE
        return theme.PANEL


# Состав и порядок панели (спецификация v0.2, мок v2.13); None — разделитель.
# Веса: accent — только «Копировать»; ghost — редкие действия (папка,
# «в почту» без подписи и заливки, масштаб, настройки, закрыть);
# «Пин» и OCR — обычный вес («Пин» — заметность, решение 24.10;
# OCR — рабочий инструмент с 0.3.0); brand — монограмма.
# Строки переводятся ЗДЕСЬ, в момент сборки панели: модульная константа
# вычислилась бы на импорте — до установки переводчика (v0.5).
def panel_spec():
    """Спецификация панели: (имя, тултип, флаги) и None-разделители."""
    return (
        ("copy", QCoreApplication.translate("panel", "Скопировать в буфер — Ctrl+C"), {"accent": True}),
        None,
        ("save", QCoreApplication.translate("panel", "Сохранить как… · Ctrl+S"), {}),
        ("select", QCoreApplication.translate("panel", "Выбор · V\nПеремещайте и редактируйте объекты."), {}),
        ("arrow", QCoreApplication.translate("panel", "Стрелка · 1\nНажмите и потяните мышью."), {}),
        ("text", QCoreApplication.translate("panel", "Текст · 2\nЩёлкните и введите текст."), {}),
        ("blur", QCoreApplication.translate("panel", "Мозаика · 3\nВыделите область, которую нужно скрыть."), {}),
        ("marker", QCoreApplication.translate("panel", "Маркер · 6\nОбведите нужный фрагмент."), {}),
        ("hl", QCoreApplication.translate("panel", "Заливка · 7\nВыделите область цветом."), {}),
        ("spot", QCoreApplication.translate("panel", "Прожектор · Alt+7\nВыделите одну или несколько светлых областей."), {}),
        ("frame", QCoreApplication.translate("panel", "Рамка · 8\nОбведите область прямоугольником."), {}),
        ("ocr", QCoreApplication.translate("panel", "OCR · 5\nВыделите текст для копирования в буфер.\nРаспознавание работает локально, без облака."), {}),
        ("num", QCoreApplication.translate("panel", "Номер шага · 4\nЩёлкните, чтобы поставить номер."), {}),
        ("color", QCoreApplication.translate("panel", "Цвет аннотаций"), {}),
        ("undo", QCoreApplication.translate("panel", "Отменить — Ctrl+Z"), {}),
        None,
        ("folder", QCoreApplication.translate("panel", "Открыть папку со скриншотами — Ctrl+O"), {"ghost": True}),
        ("open_file", QCoreApplication.translate("panel", "Открыть сохранённый файл"), {"ghost": True}),
        ("mail", QCoreApplication.translate("panel", "Выслать по почте — Ctrl+M"), {"ghost": True}),
        ("resize", QCoreApplication.translate("panel", "Масштаб файла"), {"ghost": True, "badge": "100%"}),
        ("pin", QCoreApplication.translate("panel", "Закрепить поверх окон — скриншот подождёт рядом"), {}),
        None,
        ("settings", QCoreApplication.translate("panel", "Настройки"), {"ghost": True}),
        ("cancel", QCoreApplication.translate("panel", "Отменить — Esc"), {"ghost": True}),
        None,
        ("brand", QCoreApplication.translate("panel", "LogaShot · О программе"), {"brand": True}),
    )


def spec_by_name(items=None):
    """Словарь «имя кнопки → (тултип, флаги)» из спецификации панели."""
    return {item[0]: (item[1], item[2]) for item in (items or panel_spec()) if item}

class ToolbarPanel(QFrame):
    """Одна геометрия для захвата и пина. Кнопки сохраняют размер при переносе."""

    triggered = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self._buttons = {}
        self._group = []
        self._backgrounds = []
        self._fit_key = None
        group = 0
        for item in panel_spec():
            if item is None:
                continue
            name, hint, flags = item
            if name == "select":
                group = 1
            if name == "folder":
                group = 2
            if name in ("arrow", "frame", "blur", "hl", "spot"):
                if name == "arrow":
                    hint += QCoreApplication.translate("panel", "\nShift — шаг 45°")
                else:
                    hint += QCoreApplication.translate("panel", "\nShift — квадрат")
            if name in ("arrow", "frame", "blur", "hl", "spot", "text", "num", "marker"):
                hint += QCoreApplication.translate(
                    "panel", "\nКолесо — изменить · Двойной клик по кнопке — сбросить")
            if name == "copy":
                hint += QCoreApplication.translate("panel", " · Удерживайте пробел для просмотра")
            btn = IconButton(name, hint, self, **flags)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(lambda checked=False, n=name: self.triggered.emit(n))
            self._buttons[name] = btn
            self._group.append(group)
        self.fit_width(100000)

    def fit_width(self, available, *, titlebar_close=False):
        if self._fit_key == (available, titlebar_close):
            return
        self._fit_key = available, titlebar_close
        pairs = [(button, group) for (key, button), group in zip(
            self._buttons.items(), self._group) if not (titlebar_close and key == "cancel")]
        self.button("cancel").setHidden(titlebar_close)
        widths = [b.width() for b, _ in pairs]
        groups = [g for _, g in pairs]
        rows = panel_layout.toolbar_rows(widths, groups, available)
        self._backgrounds.clear()
        total = max(row[3] for row in rows)
        self.setFixedSize(total, 54 * len(rows))
        for index, (lo, hi, gap, width) in enumerate(rows):
            y = index * 54
            free = total - width
            x = free // 2 + 6
            start = x
            for i in range(lo, hi):
                button, group = pairs[i]
                if i > lo and groups[i-1] != group:
                    x += gap * 6
                    start = x
                button.move(x, y + (54 - button.height()) // 2)
                x += widths[i]
                if i + 1 == hi or groups[i+1] != group:
                    margin = 4 if gap else 0
                    rect = QRect(start - margin, y + 1, x - start + margin * 2, 52)
                    self._backgrounds.append((rect, group))
                x += gap
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for rect, group in self._backgrounds:
            painter.setBrush(QColor(theme.INK if group == 1 else theme.NAVY))
            painter.drawRoundedRect(rect, 10, 10)
        painter.end()

    def button(self, name):
        return self._buttons[name]

    def set_active_tool(self, name):
        for tool in ("select", "arrow", "text", "blur", "num",
                     "marker", "hl", "spot", "frame", "ocr"):
            self._buttons[tool].set_active(tool == name)


class PinPanel(ToolbarPanel):
    def __init__(self, parent):
        super().__init__(parent)
        pin_btn = self._buttons["pin"]
        pin_btn.setToolTip(
            QCoreApplication.translate("panel", "Снять с пина — вернуться к захвату"))
        pin_btn.set_active(True)
        self._drag_origin = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):
        if self._drag_origin is not None:
            win = self.window()
            if getattr(win, "_maximized", False):
                return  # развёрнутое окно не таскается (как у Windows)
            gp = event.globalPosition().toPoint()
            win.move(win.pos() + (gp - self._drag_origin))
            self._drag_origin = gp

    def mouseReleaseEvent(self, event):
        self._drag_origin = None


_POPUP = (
    f"#popup {{ background:{theme.NAVY};border-radius:12px;"
    f" border:1px solid {theme.INK}; }}"
    f"#popup QLabel {{color:{theme.BG};font-size:13px}}"
    f"#popup QLabel#title {{font-weight:600}}"
    f"#popup QLabel#hint {{color:{theme.LINE};font-size:12px}}"
)


class _ScaleTile(QPushButton):
    """Вся плитка — одна кнопка с доступным текстом и фокусом."""

    def __init__(self, value, label, parent):
        super().__init__(parent)
        self.percent = f"{value}%"
        self.label = label
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_dimensions("")

    def set_dimensions(self, dimensions):
        self.dimensions = dimensions
        self.setText(f"{self.percent} {self.label} {dimensions}".strip())
        self.updateGeometry()

    def sizeHint(self):
        font = QFont(self.font())
        font.setPixelSize(11)
        fm = QFontMetrics(font)
        return QSize(max(96, fm.horizontalAdvance(self.label) + 16,
                         fm.horizontalAdvance(self.dimensions) + 16), 82)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        p.setBrush(QColor(theme.ACCENT if self.isChecked() else theme.INK))
        if self.hasFocus() or self.underMouse():
            p.setPen(QPen(QColor(theme.LINE), 1))
        else:
            p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(r, 7, 7)
        font = QFont(self.font())
        for text, top, size in ((self.percent, 10, 17), (self.label, 36, 11),
                                (self.dimensions, 55, 11)):
            font.setPixelSize(size)
            font.setBold(size == 17)
            p.setFont(font)
            p.setPen(QColor(theme.LINE if top == 55 and not self.isChecked() else theme.BG))
            p.drawText(0, top, self.width(), size+6, Qt.AlignmentFlag.AlignCenter, text)
        if self.isChecked():
            p.setPen(QPen(QColor(theme.BG), 1.8))
            x = self.width()-17
            p.drawLine(x, 10, x+3, 13)
            p.drawLine(x+3, 13, x+9, 7)
        p.end()


class ScalePopup(QFrame):
    scale_chosen = Signal(int)

    @staticmethod
    def _scale_presets():
        return ((100, QCoreApplication.translate("panel", "Исходный")),
                (75, QCoreApplication.translate("panel", "Для переписки")),
                (50, QCoreApplication.translate("panel", "Для чатов")))

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("popup")
        self.setStyleSheet(_POPUP)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 10, 9, 10)
        layout.setSpacing(8)
        title = QLabel(QCoreApplication.translate("panel", "Масштаб файла"), self)
        title.setObjectName("title")
        title.setContentsMargins(5, 0, 0, 0)
        layout.addWidget(title)
        row = QHBoxLayout()
        row.setSpacing(4)
        self._options = {}
        for value, text in self._scale_presets():
            btn = _ScaleTile(value, text, self)
            btn.clicked.connect(lambda checked=False, v=value: self.scale_chosen.emit(v))
            row.addWidget(btn, 1)
            self._options[value] = btn
        layout.addLayout(row)
        line = QFrame(self)
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{theme.INK}")
        layout.addWidget(line)
        foot = QHBoxLayout()
        foot.setContentsMargins(5, 0, 5, 0)
        icon = QLabel(self)
        icon.setPixmap(icons.pixmap("clipboard", theme.LINE, 15, self.devicePixelRatioF()))
        foot.addWidget(icon)
        self._dimensions = QLabel(self)
        self._dimensions.setObjectName("hint")
        foot.addWidget(self._dimensions, 1)
        layout.addLayout(foot)
        self.set_scale(100)

    def set_dimensions(self, w, h):
        for value, tile in self._options.items():
            a, b = storage.scale_size((w, h), value)
            tile.set_dimensions(f"{a} × {b}")
        widest = max(tile.sizeHint().width() for tile in self._options.values())
        for tile in self._options.values():
            tile.setFixedWidth(widest)
        self._dimensions.setText(QCoreApplication.translate(
            "panel", "В буфере всегда {w} × {h}").format(w=w, h=h))

    def set_scale(self, value):
        for v, btn in self._options.items():
            btn.setChecked(v == value)


class _Swatch(QAbstractButton):
    """Контрастный контур у всех образцов, второе кольцо у выбранного."""

    def __init__(self, hex_color, tooltip, parent=None):
        super().__init__(parent)
        self._color = QColor(hex_color)
        self.setFixedSize(32, 34)
        self.setCheckable(True)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ring = None
        if self.isChecked() or self.hasFocus() or self.underMouse():
            ring = theme.BG if self.isChecked() else theme.ACCENT
        _draw_dot(painter, self.rect(), self._color.name(), 22, ring)
        painter.end()


class ColorPopup(QFrame):
    """Попап «Цвет аннотаций»: пресеты из токенов --ann-*."""

    color_chosen = Signal(str)

    @staticmethod
    def _swatches_spec():
        """Пресеты цвета: перевод — в момент создания попапа."""
        return ((theme.ANN_RED, QCoreApplication.translate("panel", "Красный — ошибка")),
                (theme.ANN_ORANGE, QCoreApplication.translate("panel", "Оранжевый — обрати внимание")),
                (theme.ANN_GREEN, QCoreApplication.translate("panel", "Зелёный — всё в порядке")),
                (theme.ANN_BLUE, QCoreApplication.translate("panel", "Синий — нейтрально")),
                (theme.ANN_DARK, QCoreApplication.translate("panel", "Тёмный — контрастный")),
                (theme.ANN_WHITE, QCoreApplication.translate("panel", "Белый — для тёмного фона")))

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("popup")
        self.setStyleSheet(_POPUP)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 10, 11, 8)
        layout.setSpacing(6)
        header = QHBoxLayout()
        title = QLabel(QCoreApplication.translate("panel", "Цвет аннотаций"), self)
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        self._color_name = QLabel(self)
        self._color_name.setObjectName("hint")
        header.addWidget(self._color_name)
        layout.addLayout(header)
        row = QHBoxLayout()
        row.setSpacing(6)
        layout.addLayout(row)
        self._swatches = {}
        for hex_color, tooltip in self._swatches_spec():
            sw = _Swatch(hex_color, tooltip, self)
            sw.clicked.connect(lambda checked=False, c=hex_color: self.color_chosen.emit(c))
            row.addWidget(sw)
            self._swatches[hex_color] = sw
        self._current_color = None
        self.set_color(theme.ANN_RED)

    def set_color(self, hex_color):
        current = self._swatches.get(hex_color)
        if current and current.isChecked() and self._current_color == hex_color:
            return
        self._current_color = hex_color
        for c, sw in self._swatches.items():
            sw.setChecked(c == hex_color)
            if sw.isChecked():
                self._color_name.setText(sw.toolTip().split(" — ", 1)[0])


class ObjectColorButton(QAbstractButton):
    """Цветная точка в левой части плашки свойств объекта."""

    SIZE = 40  # сторона кнопки в координатах виджета, px (не масштабируется зумом)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._color = QColor(theme.ANN_RED)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setToolTip(QCoreApplication.translate("panel", "Цвет объекта"))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # не отбирает клавиши холста

    def set_color(self, hex_color):
        """Цвет объекта (после смены цвета в попапе — новый)."""
        self._color = QColor(hex_color)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.NAVY))
        painter.drawRoundedRect(self.rect(), 9, 9)
        painter.fillRect(self.width() - 9, 0, 9, self.height(), QColor(theme.NAVY))
        _draw_dot(painter, self.rect(), self._color.name(), 18)
        painter.end()


class _Toggle(QAbstractButton):
    """Тумблер-«пилюля» 36×20: выкл — --line, вкл — --accent, ручка --bg."""

    def __init__(self, tooltip, parent=None):
        super().__init__(parent)
        self.setFixedSize(36, 20)
        self.setCheckable(True)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ACCENT if self.isChecked() else theme.MUTED))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        knob = rect.height() - 6
        kx = rect.right() - knob - 3 if self.isChecked() else rect.left() + 3
        painter.setBrush(QColor(theme.BG))
        painter.drawEllipse(kx, rect.top() + 3, knob, knob)
        painter.end()


class HotkeyButton(QPushButton):
    """Кнопка записи горячей клавиши (мок v2.13): показывает сочетание,
    по клику — «Жду нажатия…», следующее нажатие записывается.

    Правила записи: принимаем клавишу с модификаторами или одиночную
    (включая PrtScr и F-клавиши); одиночный модификатор — не клавиша,
    ждём дальше; чистый Esc — отмена записи, прежнее значение остаётся.
    """

    hotkey_chosen = Signal(str)  # сочетание в формате keyboard («ctrl+alt+x»)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._label = ""
        self._listening = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(QCoreApplication.translate(
            "panel", "Нажмите и введите новое сочетание"))
        self.setStyleSheet(
            f"QPushButton {{ border:1px solid {theme.INK};"
            f" background:{theme.INK};border-radius:6px;"
            f" padding:4px 8px;font-size:12px;font-weight:600;color:{theme.BG}; }}"
            f"QPushButton:hover, QPushButton:focus {{border-color:{theme.ACCENT};}}"
            f"QPushButton[listening=true] {{ background:{theme.ACCENT}; }}")
        self.clicked.connect(self._begin_listen)

    def set_hotkey_label(self, label):
        self._label = label
        if not self._listening:
            self.setText(label)

    def _begin_listen(self):
        self._listening = True
        self.setProperty("listening", True)
        self.style().unpolish(self)
        self.style().polish(self)
        self.setText(QCoreApplication.translate("panel", "Жду нажатия…"))
        self.setFocus()

    def _cancel_listen(self):
        self._listening = False
        self.setProperty("listening", False)
        self.style().unpolish(self)
        self.style().polish(self)
        self.setText(self._label)

    def keyPressEvent(self, event):
        if not self._listening:
            super().keyPressEvent(event)
            return
        import hotkey as hk
        if event.key() == Qt.Key.Key_Escape and not event.modifiers():
            self._cancel_listen()  # отмена записи: прежнее значение остаётся
            return
        modifiers = [Qt.Key.Key_Control, Qt.Key.Key_Alt,
                     Qt.Key.Key_Shift, Qt.Key.Key_Meta]
        if event.key() in modifiers:
            return  # одиночный модификатор — не клавиша, ждём дальше
        keypad = bool(event.modifiers() & Qt.KeyboardModifier.KeypadModifier)
        combo, label = hk.normalize_combo(event.key(), modifiers_active(event),
                                          event.text(), keypad)
        if combo is None:
            return  # неизвестная клавиша — ждём
        self._listening = False
        self.setProperty("listening", False)
        self.style().unpolish(self)
        self.style().polish(self)
        self._label = label
        self.setText(label)
        self.clearFocus()
        self.hotkey_chosen.emit(combo)


def modifiers_active(event):
    """Зажатые модификаторы из QKeyEvent как список Qt.Key."""
    keys = []
    mods = event.modifiers()
    if mods & Qt.KeyboardModifier.ControlModifier:
        keys.append(Qt.Key.Key_Control)
    if mods & Qt.KeyboardModifier.AltModifier:
        keys.append(Qt.Key.Key_Alt)
    if mods & Qt.KeyboardModifier.ShiftModifier:
        keys.append(Qt.Key.Key_Shift)
    if mods & Qt.KeyboardModifier.MetaModifier:
        keys.append(Qt.Key.Key_Meta)
    return keys


def hotkey_taken(combo):
    """Кем занято сочетание сейчас: «capture» | «quiet» | None.

    Дубли запрещены в обе стороны: и основной хоткей, и тихий не могут
    записать сочетание, занятое вторым.
    """
    return hotkey.taken_by(combo, settings.capture_hotkey(), settings.quiet_hotkey())


class SettingsPopup(QFrame):
    """Попап «Настройки» (шестерёнка): режим панели, визитка, горячая
    клавиша захвата + перехват PrtScr (фича v0.2), тихий скриншот всех
    экранов.

    Значения применяются сразу и хранятся в QSettings (settings.py).
    Дубли сочетаний запрещены: записанное сочетание сверяется с занятым
    второй ролью и отклоняется тостом у окна (taken_by).
    """

    mode_chosen = Signal(str)  # settings.MODE_IMMEDIATE / MODE_CTRL
    watermark_toggled = Signal(bool)
    hotkey_chosen = Signal(str)  # сочетание в формате keyboard
    quiet_hotkey_chosen = Signal(str)  # тихий скриншот всех экранов
    suppress_toggled = Signal(bool)
    autostart_toggled = Signal(bool)  # автозагрузка с Windows (список доработок)
    window_snap_toggled = Signal(bool)  # авто-выделение окна под курсором

    @staticmethod
    def _modes_spec():
        """Режимы панели: перевод — в момент создания попапа."""
        return (("immediate", QCoreApplication.translate("panel", "Сразу")),
                ("ctrl", QCoreApplication.translate("panel", "По Ctrl")))

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("popup")
        self.setStyleSheet(
            _POPUP +
            f"#popup QLabel#hint {{color:{theme.BG}}}"
            f"QPushButton#mode {{background:{theme.INK};border:1px solid {theme.INK};"
            f" border-radius:6px;padding:5px 10px;color:{theme.LINE};font-size:12px}}"
            f"QPushButton#mode:hover, QPushButton#mode:focus {{border-color:{theme.LINE}}}"
            f"QPushButton#mode:checked {{background:{theme.ACCENT};color:{theme.BG}}}"
            f"QComboBox {{color:{theme.BG};background:{theme.INK};border-radius:6px;"
            f" padding:4px 9px;border:1px solid {theme.MUTED}}}"
            f"QComboBox QAbstractItemView {{background:{theme.INK};color:{theme.BG};"
            f" selection-background-color:{theme.ACCENT};selection-color:{theme.BG}}}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 9, 6, 9)
        layout.setSpacing(5)
        title = QLabel(QCoreApplication.translate("panel", "Настройки"), self)
        title.setObjectName("title")
        title.setContentsMargins(10, 0, 0, 4)
        layout.addWidget(title)
        modes = QHBoxLayout()
        modes.setContentsMargins(10, 0, 10, 0)
        modes.addWidget(QLabel(QCoreApplication.translate("panel", "Панель"), self))
        modes.addStretch()
        self._modes = {}
        self._mode_group = QButtonGroup(self)
        for value, text in self._modes_spec():
            btn = QPushButton(text, self)
            btn.setObjectName("mode")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, v=value: self.mode_chosen.emit(v))
            self._mode_group.addButton(btn)
            modes.addWidget(btn)
            self._modes[value] = btn
        layout.addLayout(modes)

        row = QHBoxLayout()
        row.setContentsMargins(10, 2, 10, 0)
        hint = QLabel(QCoreApplication.translate("panel", "Горячая клавиша"), self)
        hint.setObjectName("hint")
        row.addWidget(hint)
        row.addStretch(1)
        self._hotkey_btn = HotkeyButton(self)
        self._hotkey_btn.hotkey_chosen.connect(self._on_capture_hotkey)
        row.addWidget(self._hotkey_btn)
        layout.addLayout(row)

        row = QHBoxLayout()
        row.setContentsMargins(10, 2, 10, 0)
        hint = QLabel(
            QCoreApplication.translate("panel", "Тихий скриншот всех экранов"), self)
        hint.setObjectName("hint")
        row.addWidget(hint)
        row.addStretch(1)
        row.addSpacing(8)  # подпись длинная — не липнет к кнопке
        self._quiet_btn = HotkeyButton(self)
        self._quiet_btn.hotkey_chosen.connect(self._on_quiet_hotkey)
        row.addWidget(self._quiet_btn)
        layout.addLayout(row)

        row = QHBoxLayout()
        row.setContentsMargins(10, 6, 10, 6)
        hint = QLabel(
            QCoreApplication.translate("panel", "Перехватывать PrtScr у Windows"), self)
        hint.setObjectName("hint")
        row.addWidget(hint)
        row.addStretch(1)
        self._suppress = _Toggle(QCoreApplication.translate(
            "panel", "Когда включено, стандартный снимок Windows не откроется"), self)
        self._suppress.clicked.connect(self.suppress_toggled)
        row.addWidget(self._suppress)
        layout.addLayout(row)

        row = QHBoxLayout()
        row.setContentsMargins(10, 0, 10, 6)
        hint = QLabel(
            QCoreApplication.translate("panel", "Выделять окна под курсором"), self)
        hint.setObjectName("hint")
        row.addWidget(hint)
        row.addStretch(1)
        self._window_snap = _Toggle(QCoreApplication.translate(
            "panel", "Клик по окну берёт его целиком, перетаскивание — "
                     "ручное выделение"), self)
        self._window_snap.clicked.connect(self.window_snap_toggled)
        row.addWidget(self._window_snap)
        layout.addLayout(row)

        row = QHBoxLayout()
        row.setContentsMargins(10, 8, 10, 6)
        hint = QLabel(QCoreApplication.translate("panel", "Визитка на снимке"), self)
        hint.setObjectName("hint")
        row.addWidget(hint)
        row.addStretch(1)
        self._toggle = _Toggle(QCoreApplication.translate(
            "panel", "«Снято в LogaShot» в углу кадра — свободно отключается"), self)
        self._toggle.clicked.connect(self._on_toggle)
        row.addWidget(self._toggle)
        layout.addLayout(row)

        self._format_index = layout.count()
        row = QHBoxLayout()
        row.setContentsMargins(10, 0, 10, 6)
        hint = QLabel(
            QCoreApplication.translate("panel", "Запускать вместе с Windows"), self)
        hint.setObjectName("hint")
        row.addWidget(hint)
        row.addStretch(1)
        self._autostart = _Toggle(QCoreApplication.translate(
            "panel", "LogaShot будет в трее сразу после входа в Windows"), self)
        self._autostart.clicked.connect(self.autostart_toggled)
        row.addWidget(self._autostart)
        layout.addLayout(row)

        for label in self.findChildren(QLabel, "hint"):
            label.setMinimumWidth(label.sizeHint().width() + 6)
        self._reject_toast = None  # тост-отказ записи сочетания (держим ссылку)

    def _on_toggle(self, checked):
        self.watermark_toggled.emit(checked)

    def _on_capture_hotkey(self, combo):
        """Запись основного сочетания: занятое тихим — отказ."""
        if hotkey_taken(combo) == "quiet":
            self._reject_hotkey(self._hotkey_btn, settings.capture_hotkey(),
                                QCoreApplication.translate(
                                    "panel", "Занято тихим скриншотом — "
                                             "выберите другое"))
            return
        self.hotkey_chosen.emit(combo)

    def _on_quiet_hotkey(self, combo):
        """Запись сочетания тихого захвата: занятое основным — отказ."""
        if hotkey_taken(combo) == "capture":
            self._reject_hotkey(self._quiet_btn, settings.quiet_hotkey(),
                                QCoreApplication.translate(
                                    "panel", "Занято захватом — выберите "
                                             "другое сочетание"))
            return
        self.quiet_hotkey_chosen.emit(combo)

    def _reject_hotkey(self, button, current_combo, message):
        """Отказ в записи: вернуть прежнюю подпись и сказать факт + выход.

        Тост топ-левелом у окна настроек: подпись кнопки не разъезжается, а
        сообщение видно в обоих местах, где открывается попап. Привязка —
        глобальная геометрия попапа (внутри оверлея он в его координатах).
        """
        button.set_hotkey_label(hotkey.combo_label(current_combo))
        if self._reject_toast is not None:
            self._reject_toast.close()  # прежний отказ не копится вторым окном
        self._reject_toast = toast_mod.show_launch(
            message, QRect(self.mapToGlobal(QPoint(0, 0)), self.size()))

    def set_mode(self, mode):
        for value, btn in self._modes.items():
            btn.setChecked(value == mode)

    def set_watermark(self, enabled):
        self._toggle.setChecked(enabled)

    def set_hotkey_label(self, label):
        self._hotkey_btn.set_hotkey_label(label)

    def set_quiet_hotkey_label(self, label):
        self._quiet_btn.set_hotkey_label(label)

    def set_suppress_prtscr(self, enabled):
        self._suppress.setChecked(enabled)

    def set_autostart(self, enabled):
        self._autostart.setChecked(enabled)

    def set_window_snap(self, enabled):
        self._window_snap.setChecked(enabled)


class SettingsWindow(SettingsPopup):
    """Окно настроек из меню трея : тот же попап, но самостоятельное окно.

    Открывается без запуска захвата. Сигналы те же, что у попапа панели —
    изменения применяются сразу. Закрывается по Esc или клику мимо (Qt.Popup);
    экземпляр переиспользуется (создаёт его tray.open_settings_window).
    """

    _RADIUS = 12  # как у попапа панели (border-radius в stylesheet #popup)

    language_chosen = Signal(str)  # settings.LANGUAGES (список доработок)
    format_chosen = Signal(str)  # формат файла png/jpg (список доработок)

    # Подписи выбора языка — ДВУЯЗЫЧНЫЕ постоянно и намеренно не переводятся:
    # вернуться к своему языку можно, не зная текущего (решение
    # 29.11). Ключи — значения ключа settings.language.
    _LANGUAGES = (
        (settings.LANGUAGE_SYSTEM, "Как в системе / As in system"),
        ("ru", "Русский"),
        ("en", "English"),
    )

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.Popup
                            | Qt.WindowType.FramelessWindowHint)
        # скруглённые углы: вокруг контура — прозрачно (рабочий стол виден)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # тултип кнопки записи сочетания: попап-окно активно не всегда
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        self._add_format_row()
        self._add_language_row()

    def _add_format_row(self):
        """Формат файла png/jpg (список доработок): применяется сразу.

        Читается в момент записи (Enter, Ctrl+S, тихий захват), поэтому
        действует и на уже открытые панели. Имена форматов не переводятся.
        """
        row = QHBoxLayout()
        row.setContentsMargins(10, 2, 10, 0)
        hint = QLabel(QCoreApplication.translate("panel", "Формат файла"), self)
        hint.setObjectName("hint")
        row.addWidget(hint)
        row.addStretch(1)
        self._format = QComboBox(self)
        for value in settings.FILE_FORMATS:
            self._format.addItem(value.upper(), value)
        self._format.currentIndexChanged.connect(self._on_format)
        row.addWidget(self._format)
        self.layout().insertLayout(self._format_index, row)

    def _on_format(self, index):
        self.format_chosen.emit(self._format.itemData(index))

    def set_format(self, value):
        """Отметить сохранённый формат (без лишнего сигнала)."""
        index = self._format.findData(value)
        if index < 0:
            index = self._format.findData(settings.DEFAULT_FILE_FORMAT)
        self._format.blockSignals(True)
        self._format.setCurrentIndex(index)
        self._format.blockSignals(False)

    def _add_language_row(self):
        """Выбор языка интерфейса: применяется после перезапуска (решение 29.11)."""
        row = QHBoxLayout()
        row.setContentsMargins(10, 2, 10, 0)
        hint = QLabel("Язык интерфейса / Interface language", self)
        hint.setObjectName("hint")
        row.addWidget(hint)
        row.addStretch(1)
        self._language = QComboBox(self)
        for value, label in self._LANGUAGES:
            self._language.addItem(label, value)
        self._language.currentIndexChanged.connect(self._on_language)
        row.addWidget(self._language)
        self.layout().addLayout(row)
        note = QLabel("Применится после перезапуска / Applied after restart", self)
        note.setObjectName("hint")
        note.setContentsMargins(10, 2, 10, 8)
        self.layout().addWidget(note)

    def _on_language(self, index):
        self.language_chosen.emit(self._language.itemData(index))

    def set_language(self, value):
        """Отметить сохранённый выбор (без лишнего сигнала)."""
        index = self._language.findData(value)
        if index < 0:
            index = self._language.findData(settings.LANGUAGE_SYSTEM)
        self._language.blockSignals(True)
        self._language.setCurrentIndex(index)
        self._language.blockSignals(False)

    def paintEvent(self, event):
        """Фон и рамка окна.

        У самостоятельного окна с WA_TranslucentBackground stylesheet-фон
        #popup не рисуется (нет системного фона) — окно просвечивало.
        Рисуем те же цвета, что в QSS попапа.
        """
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(theme.INK), 1))
        painter.setBrush(QColor(theme.NAVY))
        painter.drawRoundedRect(rect, self._RADIUS, self._RADIUS)
        painter.end()

    def show_at_cursor(self):
        """Показать рядом с курсором (иконка трея) с клампом в пределы экрана."""
        self.adjustSize()
        pos = QCursor.pos()
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        sg = screen.availableGeometry()
        self.move(*panel_layout.popup_place(
            (pos.x(), pos.y(), 0, 0), (self.width(), self.height()),
            (sg.x(), sg.y(), sg.width(), sg.height())))
        self.show()
        self.raise_()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)
