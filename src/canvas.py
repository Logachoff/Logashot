"""Базовый холст аннотаций: общая логика оверлея захвата и пин-окна (
«Редактируемость действует и в закреплённом окне: пин = приложение, ничего
не замораживается»).

Координаты объектов и выделения — в пикселях КАДРА. В оверлее они совпадают
с координатами виджета (зум 1:1); в пин-окне есть зум и прокрутка —
пересчёт через хуки _to_frame/_to_view/_tol.

Подкласс обязан:
- заполнить self._snapshot (QPixmap полного кадра) и self._selection;
- создать self._panel и вызвать self._wire_popups;
- переопределить хуки: _finish, _pin_action, _toast_anchor, _to_frame,
  _to_view, _tol, _view_font_size, _press_chrome, _press_inside_idle,
  _press_outer, _chrome_drag_move, _chrome_drag_release, _hover_chrome,
  _inside_cursor, _idle_cursor.

Мышь разбирается шаблоном: ручки выбранного объекта → объект под курсором
(drag двигает ВСЕГДА, решение 15.10) → «хром» подкласса (рамка/края окна)
→ инструмент внутри рамки → пустое место снаружи.
"""

import math
import tempfile
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

import animations
import annotations as ann
import blur
import geometry
import hotkey
import icons
import mailer
import ocr
import panel_layout
import perf
import settings
import storage
import theme
import watermark
from about import show_about
from history import History
from panel import ColorPopup, ObjectColorButton, ScalePopup, SettingsPopup
from toast import Toast

_CLICK_TOL = 12  # сдвиг мыши, до которого драг считается кликом, px.
# Было 4 px: у части мышей клик превращается в микродраг на 5–10 px,
# и клик инструментом «текст/номер» молча гас (баг 25.10: «кружок
# не ставится внутри рамки» — курсор-перекрестье есть, объекта нет).
DASH = 4  # длина штриха рамки, px (чередование акцент/белый)
HANDLE_HALF = 4  # половина стороны ручки рамки выделения, px
OCR_MIN = 8  # регион меньше — мусорный drag, OCR не запускаем
CHIP_GAP = 10  # зазор между плавающей кнопкой цвета и рамкой объекта, px
# : больше половины стороны ручки — кнопка не липнет к угловой ручке

_FADE_MS = animations._FADE_MS  # единый тайминг (animations.py)
# Режимы драга объектов аннотаций (общие). Подклассы добавляют свои
# режимы с 10: у оверлея — рамка выделения, у пин-окна — окно.
(
    _DRAG_NONE,
    _DRAG_OBJ,       # двигаем объект аннотации
    _DRAG_CORNER,    # ресайз объекта за уголок
    _DRAG_ANCHOR,    # тянем опорную точку стрелки
    _DRAG_ARROW,     # рисуем новую стрелку (от хвоста к острию)
    _DRAG_BLUR,      # выделяем область блюра
    _DRAG_CLICK,     # клик инструментом (текст/номер) — ждём отпускания
    _DRAG_MARKER,    # рисуем росчерк маркера (цепочка точек)
    _DRAG_RECT,      # рисуем прямоугольник инструментом (выделение/рамка)
    _DRAG_OCR,       # выделяем регион для распознавания (объект не создаётся)
) = range(10)

# Инструменты разметки панели (подсветка активного на панели, клавиши)
TOOLS = ("select", "arrow", "text", "blur", "num", "marker", "hl", "spot", "frame", "ocr")

# Курсор-стрелка над каждой ручкой (нумерация geometry: 0=TL.. 7=L);
# используется и рамкой выделения, и краями пин-окна
HANDLE_CURSORS = (
    Qt.CursorShape.SizeFDiagCursor,  # 0 TL ↘
    Qt.CursorShape.SizeVerCursor,    # 1 T ↕
    Qt.CursorShape.SizeBDiagCursor,  # 2 TR ↗
    Qt.CursorShape.SizeHorCursor,    # 3 R ↔
    Qt.CursorShape.SizeFDiagCursor,  # 4 BR ↘
    Qt.CursorShape.SizeVerCursor,    # 5 B ↕
    Qt.CursorShape.SizeBDiagCursor,  # 6 BL ↗
    Qt.CursorShape.SizeHorCursor,    # 7 L ↔
)

# Курсор над угловыми ручками прямоугольных инструментов :
# 0=ЛВ ↘, 1=ПВ ↗, 2=ПН ↘, 3=ЛН ↗ — индексы HANDLE_CURSORS
CORNER_CURSORS = (
    HANDLE_CURSORS[0], HANDLE_CURSORS[2], HANDLE_CURSORS[4], HANDLE_CURSORS[6],
)


def _virtual_geometry():
    """Общий прямоугольник всех мониторов (в Qt6 нет QDesktopWidget.virtualGeometry)."""
    screens = QGuiApplication.screens()
    rect = screens[0].geometry()
    for screen in screens[1:]:
        rect = rect.united(screen.geometry())
    return rect


def _virtual_geometry_tuple():
    vg = _virtual_geometry()
    return vg.x(), vg.y(), vg.width(), vg.height()


class AnnotationCanvas(QWidget):
    """Холст с кадром, рамкой выделения и редактируемыми аннотациями."""

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)  # курсоры над ручками без зажатой кнопки

        self._snapshot = QPixmap()  # полный кадр экрана
        self._snapshot_origin = QPoint(0, 0)  # глоб. координаты верхнего левого угла снимка
        self._screen = (0, 0, 1, 1)  # глобальный прямоугольник активной области (монитор/виртуальный стол)
        self._selection = None  # (x, y, w, h) в пикселях кадра или None
        self._drag_mode = _DRAG_NONE
        self._drag_anchor = None
        self._last_drag = None
        self._shift_drag = False
        self._original_arrow = None
        self._preview = False
        self._badge_rect = QRect()
        self._sizes = {}
        self._wheel_remainder = 0
        self._wheel_target = None  # точка нажатия / снапшоты для режима

        # Аннотации
        self._objects = []  # размещённые аннотации (модель — annotations.py)
        self._history = History()  # undo/redo, стек 10
        self._tool = None  # активный инструмент: arrow/text/blur/num или None
        self._selected = None  # индекс выбранного объекта
        self._ann_color = theme.ANN_RED  # цвет новых аннотаций (попап цвета)
        self._draft = None  # предпросмотр рисуемого объекта (стрелка/блюр)
        self._text_editor = None  # (QLineEdit, позиция в кадре, индекс | None)
        self._mosaicked = None  # кэш QImage с применёнными блюрами
        self._blur_dirty = True  # кэш мозаики надо пересчитать
        self._drag_blur_idx = None  # индекс блюра, который сейчас тащат (превью, не пересчёт)

        # Панель и попапы создаёт подкласс, затем вызывает _wire_popups
        self._panel = None
        self._popups = {}
        # Плавающая кнопка цвета у выбранного объекта : квадрат текущего
        # цвета снаружи рамки; клик открывает тот же попап цвета
        self._color_chip = ObjectColorButton(self)
        self._color_chip.clicked.connect(self._on_color_chip_clicked)
        self._color_chip.hide()
        self._init_stepper()
        self._scale_percent = 100  # пресет масштаба сохраняемого файла
        # файл текущего захвата : путь помним с момента записи,
        # по нему работает кнопка «Открыть файл»; живёт до конца захвата
        self._saved_path = None
        self._toast = None  # живой тост (окно отдельное, переживает холст)
        self._toast_gen = 0  # поколение тоста: destroyed старого не гасит новый
        # OCR — действие, а не разметка: распознаёт регион в фоне, объект
        # аннотации не создаётся (в файл, буфер-кадр и undo не попадает)
        self._ocr = ocr.OcrWorker()
        self._ocr.finished.connect(self._on_ocr_finished)
        self._ocr.failed.connect(self._on_ocr_failed)
        # Рамка выделения под OCR остаётся на время распознавания :
        # по ней идёт скан-полоса, после результата гаснет
        self._ocr_hold = None  # (x, y, w, h) в координатах кадра
        self._ocr_hold_started = 0.0
        self._ocr_hold_gen = 0
        self._ocr_pending = None  # тост по результату: ждёт конца прохода полосы
        self._ocr_band_timer = QTimer(self)
        self._ocr_band_timer.setInterval(30)
        self._ocr_band_timer.timeout.connect(self._on_ocr_band_tick)

        # Клавиши : QShortcut — работают и при фокусе на кнопках
        # панели/попапов (тот же топ-левел). Пока редактируется текстовая
        # аннотация, все они отключены — буквы и Enter уходят в поле ввода
        # (принцип из Горячие_клавиши_проект.md).
        self._shortcuts = []

        def sc(key, handler):
            self._shortcuts.append(QShortcut(QKeySequence(key), self, activated=handler))

        sc(Qt.Key.Key_Return, self._confirm)
        sc(Qt.Key.Key_Enter, self._confirm)
        sc(QKeySequence.StandardKey.Copy, self._copy_to_clipboard)
        sc("Ctrl+S", self._save_as)
        sc("Ctrl+O", self._open_folder)
        sc("Ctrl+M", self._send_mail)
        sc("Ctrl+Z", self._undo)
        sc("Ctrl+Shift+Z", self._redo)
        sc("Ctrl+Y", self._redo)
        sc(Qt.Key.Key_Delete, self._delete_selected)
        sc(Qt.Key.Key_V, lambda: self._set_tool("select"))
        sc("1", lambda: self._set_tool("arrow"))
        sc("2", lambda: self._set_tool("text"))
        sc("3", lambda: self._set_tool("blur"))
        sc("4", lambda: self._set_tool("num"))
        sc("6", lambda: self._set_tool("marker"))
        sc("7", lambda: self._set_tool("hl"))
        sc("Alt+7", lambda: self._set_tool("spot"))
        sc("8", lambda: self._set_tool("frame"))
        sc("5", lambda: self._set_tool("ocr"))

    def _wire_popups(self):
        """Попапы масштаба/цвета/настроек — общие у обеих панелей."""
        self._popups = {
            "resize": ScalePopup(self),
            "color": ColorPopup(self),
            "settings": SettingsPopup(self),
        }
        self._popups["resize"].scale_chosen.connect(self._on_scale_chosen)
        self._popups["color"].color_chosen.connect(self._on_color_chosen)
        self._popups["settings"].mode_chosen.connect(self._on_mode_chosen)
        self._popups["settings"].watermark_toggled.connect(self._on_watermark_toggled)
        self._popups["settings"].hotkey_chosen.connect(self._on_hotkey_chosen)
        self._popups["settings"].quiet_hotkey_chosen.connect(self._on_quiet_hotkey_chosen)
        self._popups["settings"].suppress_toggled.connect(self._on_suppress_toggled)
        self._popups["settings"].window_snap_toggled.connect(
            self._on_window_snap_toggled)
        from tray import _apply_autostart
        self._popups["settings"].autostart_toggled.connect(_apply_autostart)
        for popup in self._popups.values():
            popup.hide()
        for name in ann.PARAMS:
            self._panel.button(name).installEventFilter(self)
        for widget in (self._panel, *self._popups.values()):
            widget.installEventFilter(self)  # Esc по уровням при фокусе на кнопке
        self._update_open_file_button()  # до первого сохранения — приглушена

    # --- хуки подкласса (заполняются в оверлее и пин-окне по-разному) ---

    def _to_frame(self, pos_view):
        """Координаты виджета → координаты кадра (в оверлее тождественны)."""
        return pos_view

    def _to_view(self, pos_frame):
        """Координаты кадра → координаты виджета."""
        return pos_frame

    def _tol(self, tol):
        """Допуск хит-теста (px кадра) с учётом зума подкласса."""
        return tol

    def _view_font_size(self, size):
        """Кегль поля ввода в координатах виджета (в пин-окне — с зумом)."""
        return size

    def _inside_cursor(self):
        """Курсор внутри рамки без активного инструмента."""
        return Qt.CursorShape.SizeAllCursor

    def _idle_cursor(self):
        """Курсор в покое (прицел в оверлее, обычная стрелка в окне)."""
        return Qt.CursorShape.CrossCursor

    def _frame_size(self):
        dpr = self._snapshot.devicePixelRatio()
        return round(self._snapshot.width() / dpr), round(self._snapshot.height() / dpr)

    def _physical_rect(self, rect):
        """Logical/device-independent rect кадра → физические пиксели snapshot."""
        if not isinstance(rect, QRect):
            rect = QRect(*rect)
        dpr = self._snapshot.devicePixelRatio()
        return QRect(round(rect.x() * dpr), round(rect.y() * dpr),
                     round(rect.width() * dpr), round(rect.height() * dpr))

    def _selection_pixel_size(self):
        return self._physical_rect(self._selection).size()

    def _size_badge_text(self):
        size = self._selection_pixel_size()
        return f"{size.width()} × {size.height()}"

    # Хуки, которые подкласс обязан наполнить поведением
    def _press_chrome(self, pos_view):
        return False

    def _press_inside_idle(self, pos_view):
        return False

    def _press_outer(self, pos_view):
        pass

    def _chrome_drag_move(self, pos_view):
        pass

    def _chrome_drag_release(self, mode, pos_view):
        pass

    def _hover_chrome(self, pos_view):
        return False

    def _exit_before_folder(self):
        """Хук: закрыть своё окно, если оно перекрывает проводник."""

    def _finish(self):
        """Выход из холста: оверлей — cancel, пин-окно — close."""
        raise NotImplementedError

    def _pin_action(self):
        """Кнопка «Пин» — переключатель."""
        raise NotImplementedError

    def _toast_anchor(self):
        """Глобальный rect панели для привязки тоста; None — панели нет."""
        raise NotImplementedError

    # --- плавающая кнопка цвета у выбранного объекта ---

    def update(self, *args):
        """Перерисовать холст и заодно пересчитать плавающую кнопку цвета.

        Выбор, геометрия и цвет объекта меняются в десятке мест; кнопка —
        дочерний виджет, поэтому синхронизируем её на каждом обновлении
        холста, а не в каждом месте правки состояния.
        """
        super().update(*args)
        self._sync_color_chip()

    def _sync_color_chip(self):
        """Синхронно размещаем точку и выдвижную часть, включая прокрутку пина."""
        if not hasattr(self, "_fold"):
            return
        obj = self._chosen()
        if "color" in self._popups:
            self._sync_color()
        chip = self._color_chip
        place = self._chip_place()
        owner = obj if place else None
        if self._fold_owner is not owner:
            if self._fold_owner is not None and "color" in self._popups:
                self._popups["color"].hide()
            self._fold_timer.stop()
            self._fold.stop()
            self._fold_owner = owner
            self._size_hint.hide()
            self._layout_stepper(joined=owner is not None)
        if place:
            chip.set_color(obj["color"])
            chip.move(*place)
            chip.show()
            if not any(not p.isHidden() for p in self._popups.values()):
                chip.raise_()
        else:
            chip.hide()
        self._sync_stepper()

    def _chip_place(self):
        """Резервируем раскрытую ширину сразу. Точка при наведении неподвижна."""
        obj = self._chosen()
        if self._preview or not obj or not ann.has_color(obj):
            return None
        return self._property_place(obj, ObjectColorButton.SIZE + self._expanded_width)

    def _property_place(self, obj, width):
        """Общие отступы и порядок сторон для всех восьми инструментов."""
        x, y, w, h = ann.object_rect(obj)
        x0, y0 = self._to_view((x, y))
        x1, y1 = self._to_view((x + w, y + h))
        bx, by, bw, bh = self._chip_bounds()
        height = ObjectColorButton.SIZE
        cx = min(max(x1 - width, bx), bx + bw - width)
        cy = min(max(y0, by), by + bh - height)
        for px, py in ((cx, y0 - CHIP_GAP - height), (cx, y1 + CHIP_GAP),
                       (x1 + CHIP_GAP, cy), (x0 - CHIP_GAP - width, cy)):
            area = QRect(px, py, width, height)
            if not QRect(bx, by, bw, bh).contains(area):
                continue
            if self._panel and not self._panel.isHidden() and self._panel.geometry().intersects(area):
                continue
            return px, py
        return None

    def _chip_bounds(self):
        """Область виджета, где живут плавающие контролы (x, y, w, h)."""
        return 0, 0, self.width(), self.height()

    def _init_stepper(self):
        self._stepper = QFrame(self)
        self._stepper.setObjectName("stepper")
        self._stepper.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        self._value_label = QLabel(self._stepper)
        self._value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._value_label.setGeometry(0, 10, 40, 20)
        font = self._value_label.font()
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        self._value_label.setFont(font)
        self._chevron = QLabel(self._stepper)
        self._chevron.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._chevron.setGeometry(0, 0, 22, 40)
        self._chevron.setPixmap(icons.pixmap("chevron", theme.LINE, 16, self.devicePixelRatioF()))
        self._chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._expanded_width = 72
        self._fold_owner = None
        self._fold_timer = QTimer(self)
        self._fold_timer.setSingleShot(True)
        self._fold_timer.setInterval(350)
        self._fold_timer.timeout.connect(self._collapse_stepper)
        self._fold = QVariantAnimation(self)
        self._fold.setDuration(150)
        self._fold.valueChanged.connect(self._set_fold_width)
        self._color_chip.installEventFilter(self)
        self._steps = {}
        for step, symbol, hint in (
                (-1, "step_down", QCoreApplication.translate("canvas", "Уменьшить · колесо вниз")),
                (1, "step_up", QCoreApplication.translate("canvas", "Увеличить · колесо вверх"))):
            button = QPushButton(self._stepper)
            button.setIcon(QIcon(icons.pixmap(symbol, theme.PANEL, 20, self.devicePixelRatioF())))
            button.setIconSize(QSize(16, 16))
            button.setGeometry(42, 2 if step == 1 else 20, 28, 18)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(hint)
            button.setToolTip(hint)
            button.clicked.connect(lambda checked=False, s=step: self._adjust_selected(s))
            self._steps[step] = button
            button.installEventFilter(self)
        self._stepper.installEventFilter(self)
        self._value_label.installEventFilter(self)
        self._stepper.hide()
        self._size_hint = QLabel(self)
        self._size_hint.setStyleSheet(
            f"background:{theme.NAVY};color:{theme.BG};border-radius:6px;padding:5px 9px;")
        self._size_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._size_hint.hide()
        self._hint_timer = QTimer(self)
        self._hint_timer.setSingleShot(True)
        self._hint_timer.timeout.connect(self._size_hint.hide)
        self._layout_stepper(joined=False)

    def _layout_stepper(self, *, joined):
        """Меняется только стык с кнопкой цвета и возможность свернуть блок."""
        left = "border-top-left-radius:0; border-bottom-left-radius:0;" if joined else ""
        self._stepper.setStyleSheet(
            f"#stepper {{ background:{theme.NAVY};border-radius:9px;{left} }}"
            f"QPushButton {{ color:{theme.BG}; background:{theme.INK};"
            f" border:none; border-radius:4px; }}"
            f"QPushButton:hover {{ background:{theme.ACCENT}; }}"
            f"QPushButton:disabled {{ color:{theme.MUTED}; }}"
            f"QLabel {{ color:{theme.BG}; }}")
        self._value_label.setStyleSheet(f"border-left:1px solid {theme.MUTED}" if joined else "")
        self._set_fold_width(22 if joined else self._expanded_width)

    def _set_fold_width(self, width):
        self._stepper.setFixedSize(width, ObjectColorButton.SIZE)
        self._chevron.setVisible(width == 22)
        self._value_label.setVisible(width >= 40)
        if width >= 40:
            self._size_hint.hide()

    def _animate_stepper(self, width):
        self._fold.stop()
        if self._stepper.width() != width:
            self._fold.setStartValue(self._stepper.width())
            self._fold.setEndValue(width)
            self._fold.start()

    def _expand_stepper(self):
        if self._fold_owner is not None:
            self._fold_timer.stop()
            self._animate_stepper(self._expanded_width)

    def _collapse_stepper(self):
        if (self._fold_owner is not None and not self._color_chip.underMouse()
                and not self._stepper.underMouse() and self._popups["color"].isHidden()):
            self._animate_stepper(22)

    def _chosen(self):
        if self._selected is not None and 0 <= self._selected < len(self._objects):
            return self._objects[self._selected]
        return None

    def _parameter(self, kind, obj=None):
        key, default, *_ = ann.PARAMS[kind]
        if obj is None:
            return self._sizes.get(kind, default)
        if kind == "blur" and key not in obj:
            return blur.block_for(*obj["rect"][2:])
        return obj.get(key, default)

    def _apply_size(self, obj):
        kind = obj["type"]
        if kind not in self._sizes:
            return
        key = ann.PARAMS[kind][0]
        obj[key] = self._sizes[kind]

    def _restore_dim(self):
        for obj in self._objects:
            if obj["type"] == "spot":
                self._sizes["spot"] = self._parameter("spot", obj)
                return

    @staticmethod
    def _value_text(kind, value):
        if value is None:
            return QCoreApplication.translate("canvas", "Авто")
        return f"{value:g}" + (" %" if kind in ("hl", "spot") else " px")

    def _step_place(self, obj):
        if ann.has_color(obj):
            chip = self._color_chip
            return None if chip.isHidden() else (chip.x() + chip.width(), chip.y())
        return self._property_place(obj, self._expanded_width)

    def _sync_stepper(self):
        if not hasattr(self, "_stepper"):
            return
        obj = self._chosen()
        place = self._step_place(obj) if obj and not self._preview else None
        if place is None or obj["type"] not in ann.PARAMS:
            self._stepper.hide()
            return
        kind = obj["type"]
        value = self._parameter(kind, obj)
        text = self._value_text(kind, value)
        if self._value_label.text() != text:
            # До 10000 px у мозаики. Кегль, геометрия и кнопки не меняются.
            font = self._value_label.font()
            font.setStretch(100)
            width = QFontMetrics(font).horizontalAdvance(text)
            available = self._value_label.width() - 2
            if width > available:
                font.setStretch(max(1, available * 100 // width))
            self._value_label.setFont(font)
            self._value_label.setText(text)
        _, _, step_size, _, _ = ann.PARAMS[kind]
        for btn in self._steps.values():
            btn.setToolTip(btn.accessibleName() + " · " + self._value_text(kind, step_size))
        for step, button in self._steps.items():
            button.setEnabled(ann.step_value(kind, value, step) != value)
        self._stepper.move(*place)
        self._stepper.show()
        if not any(not popup.isHidden() for popup in self._popups.values()):
            self._stepper.raise_()

    def _adjust_selected(self, steps):
        obj = self._chosen()
        if obj is not None:
            self._adjust(obj["type"], steps)

    def _adjust(self, kind, steps):
        if (kind not in ann.PARAMS or self._text_editor is not None or self._preview
                or self._drag_mode != _DRAG_NONE or not self._selection):
            return
        obj = self._chosen()
        if obj is not None and obj["type"] != kind:
            obj = None
        targets = [obj] if obj else []
        if kind == "spot":
            targets = [o for o in self._objects if o["type"] == kind]
        key, default, *_ = ann.PARAMS[kind]
        old = self._parameter(kind, obj)
        value = ann.step_value(kind, old, steps)
        if value == old and steps:
            return
        if value == default:
            self._sizes.pop(kind, None)
        else:
            self._sizes[kind] = value
        if targets and (old != value or not steps):
            self._push_history()
            for item in targets:
                if value is None:
                    item.pop(key, None)
                else:
                    item[key] = value
                if kind == "text":
                    self._measure_text(item)
                if kind == "blur":
                    self._blur_dirty = True
        self.update()
        if obj is not None and not self._stepper.isHidden() and not self._value_label.isHidden():
            self._size_hint.hide()
            return
        self._size_hint.setText(self._value_text(kind, value))
        self._size_hint.adjustSize()
        px, py = self._to_view(self._selection[:2])
        self._size_hint.move(max(0, min(px + 10, self.width() - self._size_hint.width())),
                             max(0, min(py + 10, self.height() - self._size_hint.height())))
        self._size_hint.show()
        self._size_hint.raise_()
        self._hint_timer.start(1000)

    def _wheel(self, event, kind):
        if (kind not in ann.PARAMS or event.modifiers() or self._preview
                or self._text_editor is not None or self._drag_mode != _DRAG_NONE):
            return False
        delta = event.angleDelta().y()
        if not delta:
            return False
        target = (kind, self._selected)
        if self._wheel_target != target or self._wheel_remainder * delta < 0:
            self._wheel_remainder = 0
        self._wheel_target = target
        self._wheel_remainder += delta
        steps = int(self._wheel_remainder / 120)
        if steps:
            self._wheel_remainder -= steps * 120
            self._adjust(kind, steps)
        event.accept()
        return True

    def wheelEvent(self, event):
        obj = self._chosen()
        if not self._wheel(event, obj["type"] if obj else self._tool):
            super().wheelEvent(event)

    def _on_color_chip_clicked(self):
        """Клик по плавающей кнопке: тот же попап цвета, привязанный к ней."""
        if self._selected is None or self._selected >= len(self._objects):
            return
        popup = self._popups.get("color")
        if popup is None:
            return
        if popup.isVisible():
            popup.hide()
            return
        for key, other in self._popups.items():
            if key != "color":
                other.hide()
        self._expand_stepper()
        self._sync_color()
        popup.adjustSize()
        chip = self._color_chip
        pos = panel_layout.popup_place(
            (chip.x(), chip.y(), chip.width(), chip.height()),
            (popup.width(), popup.height()),
            (0, 0, self.width(), self.height()),
        )
        popup.move(*pos)
        popup.show()
        popup.raise_()

    # --- мышь: шаблон разбора ---

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._preview:
            return
        self._last_drag = None
        self._shift_drag = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self._selection and self._badge_rect.contains(event.position().toPoint()):
            self._toggle_popup("resize", self._badge_rect)
            return
        self._commit_text()  # клик по полотну фиксирует вводимый текст
        self._close_popups()  # клик по полотну — попапы закрываются
        pos = (int(event.position().x()), int(event.position().y()))

        # 1. ручки выбранного объекта — точнее всего, проверяем первыми
        if self._press_selected_handles(pos):
            return
        # 2. объект под курсором: drag двигает его ВСЕГДА, даже при активном
        # инструменте (решение 15.10); новый объект — по пустому месту
        if self._press_object(pos):
            return
        # клик мимо объектов снимает выбор
        if self._selected is not None:
            self._selected = None
            self.update()
        # 3. «хром» подкласса: ручки рамки выделения / края и шапка окна
        if self._press_chrome(pos):
            return
        # 4. внутри рамки: инструмент ставит объект (без инструмента — подкласс)
        if self._press_inside(pos):
            return
        # 5. пустое место снаружи (оверлей: новое выделение)
        self._press_outer(pos)

    def _press_selected_handles(self, pos_view):
        """Ручки выбранного объекта: опорные точки стрелки, 4 угла
        прямоугольных объектов (hl/frame/блюр/текст, и) или
        уголок BR у номера."""
        pos = self._to_frame(pos_view)
        if self._selected is None or self._selected >= len(self._objects):
            return False
        obj = self._objects[self._selected]
        tol = self._tol(ann.ANCHOR_HALF + 2)
        if obj["type"] == "arrow":
            anchor = ann.hit_arrow_anchor(obj, pos, tol)
            if anchor is None:
                return False
            self._push_history()
            self._drag_mode = _DRAG_ANCHOR
            self._drag_anchor = (self._selected, anchor)
            self._original_arrow = obj["pts"].copy()
            return True
        if ann.has_rect_corners(obj):
            corner = ann.hit_rect_corner(obj["rect"], pos, tol)
            if corner is None:
                return False
        elif ann.hit_corner(obj, pos, tol):
            corner = None
        else:
            return False
        self._push_history()
        self._drag_mode = _DRAG_CORNER
        self._drag_anchor = (self._selected, deepcopy(obj), corner)
        if obj["type"] == "blur":
            self._drag_blur_idx = self._selected
            self._blur_dirty = True  # пересчитаем без этого блюра
        return True

    def _press_object(self, pos_view):
        """Объект под курсором — начать его drag (выбор + перемещение)."""
        if self._selection is None:
            return False
        pos = self._to_frame(pos_view)
        idx = ann.topmost_at(self._objects, pos, self._tol(ann.ARROW_HIT_TOL))
        if idx is None:
            return False
        if self._objects[idx]["type"] == "spot" and self._tool not in (None, "select", "spot"):
            return False
        self._selected = idx
        self._drag_mode = _DRAG_OBJ
        # снапшот в историю — на первом реальном сдвиге, не на клике
        self._drag_anchor = (idx, pos, False)
        if self._objects[idx]["type"] == "blur":
            self._drag_blur_idx = idx
            self._blur_dirty = True  # пересчитаем без этого блюра
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.update()
        return True

    def _press_inside(self, pos_view):
        """Клик внутри рамки: активный инструмент ставит объект."""
        if self._selection is None:
            return False
        pos = self._to_frame(pos_view)
        if not geometry.inside(self._selection, pos):
            return False
        if self._tool == "select":
            return True  # «Выбор» ничего не ставит: клик по объекту — выше
        if self._tool == "arrow":
            self._drag_mode = _DRAG_ARROW
            self._drag_anchor = pos
        elif self._tool == "blur":
            self._drag_mode = _DRAG_BLUR
            self._drag_anchor = pos
        elif self._tool == "marker":
            self._drag_mode = _DRAG_MARKER
            self._drag_anchor = [pos]  # цепочка точек росчерка
        elif self._tool in ("hl", "spot", "frame"):
            self._drag_mode = _DRAG_RECT
            self._drag_anchor = pos
        elif self._tool == "ocr":
            self._clear_ocr_hold()  # новый выбор — старая рамка больше не нужна
            self._drag_mode = _DRAG_OCR
            self._drag_anchor = pos
        elif self._tool in ("text", "num"):
            self._drag_mode = _DRAG_CLICK
            self._drag_anchor = pos
        else:
            return self._press_inside_idle(pos_view)
        self.update()
        return True

    def mouseMoveEvent(self, event):
        pos = (int(event.position().x()), int(event.position().y()))
        if self._drag_mode == _DRAG_NONE:
            self._update_hover_cursor(pos)
            return
        self._last_drag = pos
        self._shift_drag = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self._obj_drag_move(pos):
            return
        self._chrome_drag_move(pos)

    def _shift_changed(self, pressed):
        if self._last_drag is None or pressed == self._shift_drag:
            return
        if self._drag_mode in (_DRAG_ARROW, _DRAG_ANCHOR, _DRAG_RECT, _DRAG_BLUR, _DRAG_CORNER):
            self._shift_drag = pressed
            self._obj_drag_move(self._last_drag)

    def _draw_rect(self, pos):
        fw, fh = self._frame_size()
        if self._shift_drag:
            minimum = ann.MIN_RECT if self._drag_mode == _DRAG_BLUR else 0
            return ann.square(self._drag_anchor, pos, (fw, fh), minimum=minimum)
        rect = geometry.normalize_rect(self._drag_anchor, pos)
        return geometry.clamp_to_screen(rect, (0, 0, fw, fh))

    def _obj_drag_move(self, pos_view):
        """Драги объектов аннотаций (общие); True — режим был объектный."""
        pos = self._to_frame(pos_view)
        if self._drag_mode == _DRAG_OBJ:
            idx, start, pushed = self._drag_anchor
            if not pushed:  # первый реальный сдвиг — снапшот для undo
                self._push_history()
                pushed = True
            obj = self._objects[idx]
            dx, dy = pos[0] - start[0], pos[1] - start[1]
            self._move_object(obj, dx, dy)
            self._drag_anchor = (idx, pos, pushed)
            self.update()
        elif self._drag_mode == _DRAG_CORNER:
            idx, original, corner = self._drag_anchor
            self._resize_object(self._objects[idx], original, pos, corner)
            self.update()
        elif self._drag_mode == _DRAG_ANCHOR:
            idx, anchor = self._drag_anchor
            # точки стрелки клампим в кадр — не уводить за край
            fw, fh = self._frame_size()
            cx = min(max(pos[0], 0), fw)
            cy = min(max(pos[1], 0), fh)
            points = self._objects[idx]["pts"]
            if anchor == 2 and self._shift_drag:
                tip = ann.snap_tip(points[0], pos, (fw, fh))
                points[1:] = [self._mid(points[0], tip), tip]
            else:
                if anchor == 2 and self._original_arrow is not None:
                    points[1] = self._original_arrow[1]
                points[anchor] = (cx, cy)
            self.update()
        elif self._drag_mode == _DRAG_ARROW:
            if self._shift_drag:
                pos = ann.snap_tip(self._drag_anchor, pos, self._frame_size())
            self._draft = {
                "type": "arrow",
                "pts": [self._drag_anchor, self._mid(self._drag_anchor, pos), pos],
                "color": self._ann_color,
                "width": self._sizes.get("arrow", 3),
            }
            self.update()
        elif self._drag_mode == _DRAG_BLUR:
            self._draft = {
                "type": "blur",
                "rect": self._draw_rect(pos),
            }
            self.update()
        elif self._drag_mode == _DRAG_MARKER:
            pts = self._drag_anchor
            lx, ly = pts[-1]
            # точки чаще шага не собираем — иначе список раздувается,
            # а визуально линия от этого не плотнее (круги накладываются)
            if math.hypot(pos[0] - lx, pos[1] - ly) >= ann.MARKER_POINT_STEP:
                pts.append(pos)
                self.update()
        elif self._drag_mode == _DRAG_RECT:
            self._draft = {
                "type": self._tool,
                "rect": self._draw_rect(pos),
                "color": self._ann_color,  # читает рамка; подсветка игнорит
            }
            self.update()
        elif self._drag_mode == _DRAG_OCR:
            rect = geometry.normalize_rect(self._drag_anchor, pos)
            fw, fh = self._frame_size()
            self._draft = {
                "type": "ocr",
                "rect": geometry.clamp_to_screen(rect, (0, 0, fw, fh)),
            }
            self.update()
        else:
            return False
        return True

    def mouseReleaseEvent(self, event):
        perf.mark("release")  # : начало интервала «отпустил → панель»
        if event.button() != Qt.MouseButton.LeftButton:
            return
        mode = self._drag_mode
        self._last_drag = None
        self._shift_drag = False
        self._drag_mode = _DRAG_NONE
        pos = (int(event.position().x()), int(event.position().y()))
        self._update_hover_cursor(pos)
        if self._obj_drag_release(mode, pos):
            self._end_blur_drag()
            return
        self._chrome_drag_release(mode, pos)
        self._end_blur_drag()

    def _end_blur_drag(self):
        """Пересчитать мозаику после окончания drag блюра."""
        if self._drag_blur_idx is not None:
            self._drag_blur_idx = None
            self._blur_dirty = True
            self.update()

    def _obj_drag_release(self, mode, pos_view):
        """Отпускание при объектных драгах: фиксация стрелки/блюра/клика.

        Поставленный объект сразу становится выбранным : ручки и
        кнопка цвета видны без клика — аннотацию почти всегда правят сразу.
        """
        pos = self._to_frame(pos_view)
        if mode == _DRAG_ARROW:
            draft, self._draft = self._draft, None
            if draft is not None:
                tail, _, tip = draft["pts"]
                if math.hypot(tip[0] - tail[0], tip[1] - tail[1]) >= ann.MIN_ARROW:
                    self._place_object(draft)
            self.update()
        elif mode == _DRAG_BLUR:
            draft, self._draft = self._draft, None
            if draft is not None:
                rect = geometry.apply_min_size(draft["rect"], ann.MIN_RECT)
                if rect[2] >= ann.MIN_RECT and rect[3] >= ann.MIN_RECT:
                    self._place_object({"type": "blur", "rect": rect})
                    self._blur_dirty = True
            self.update()
        elif mode == _DRAG_MARKER:
            pts, self._drag_anchor = self._drag_anchor, None
            if len(pts) >= ann.MARKER_MIN_POINTS:
                self._place_object({"type": "marker", "pts": pts,
                                    "color": self._ann_color})
            self.update()
        elif mode == _DRAG_RECT:
            draft, self._draft = self._draft, None
            if draft is not None:
                # минимум — фильтр «меньше — отмена», а не подъём размера:
                # клик с лёгким сдвигом объект не ставит (спека v0.2)
                min_size = ann.HL_MIN if self._tool == "hl" else ann.FRAME_MIN
                rect = draft["rect"]
                if rect[2] >= min_size and rect[3] >= min_size:
                    obj = {"type": self._tool, "rect": rect}
                    if self._tool == "frame":  # подсветка — фиксированно жёлтая
                        obj["color"] = self._ann_color
                    self._place_object(obj)
            self.update()
        elif mode == _DRAG_OCR:
            draft, self._draft = self._draft, None
            self.update()
            # меньше OCR_MIN — мусорный drag: тихая отмена, без тоста
            if draft is not None:
                rect = draft["rect"]
                if rect[2] >= OCR_MIN and rect[3] >= OCR_MIN:
                    self._recognize_region(rect)
                    self._hold_ocr_frame(rect)
        elif mode == _DRAG_CLICK:
            dist = math.hypot(pos[0] - self._drag_anchor[0],
                              pos[1] - self._drag_anchor[1])
            if dist <= self._tol(_CLICK_TOL):
                if self._tool == "text":
                    self._open_text_editor(self._drag_anchor)
                elif self._tool == "num":
                    self._place_object({
                        "type": "num",
                        "pos": self._drag_anchor,
                        "value": ann.next_number(self._objects),
                        "color": self._ann_color,
                        "radius": ann.NUM_RADIUS,
                    })
        else:
            return False
        return True

    def _mid(self, a, b):
        return ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2)

    def mouseDoubleClickEvent(self, event):
        """Двойной клик по текстовой аннотации — правка её текста
        (решение 16.10: опечатка не должна начинаться сначала)."""
        if event.button() != Qt.MouseButton.LeftButton or self._selection is None:
            return
        pos = self._to_frame((int(event.position().x()), int(event.position().y())))
        idx = ann.topmost_at(self._objects, pos, self._tol(ann.ARROW_HIT_TOL))
        if idx is None:
            return
        if self._objects[idx]["type"] != "text":
            self._cancel_object_drag()
            self._selected = idx
            self._adjust(self._objects[idx]["type"], 0)
            return
        # даблклик пришёл после двух mousePress — гасим возможный драг
        self._drag_mode = _DRAG_NONE
        self._draft = None
        self._selected = idx
        self._open_text_editor(self._objects[idx]["pos"], edit_index=idx)
        self.update()

    def _update_hover_cursor(self, pos_view):
        """Курсор под позицией мыши: ручки объектов, объекты, хром, инструмент."""
        pos = self._to_frame(pos_view)
        tol = self._tol(ann.ANCHOR_HALF + 2)
        if self._selected is not None and self._selected < len(self._objects):
            obj = self._objects[self._selected]
            if obj["type"] == "arrow" and ann.hit_arrow_anchor(obj, pos, tol) is not None:
                self.setCursor(Qt.CursorShape.SizeAllCursor)
                return
            if ann.has_rect_corners(obj):
                corner = ann.hit_rect_corner(obj["rect"], pos, tol)
                if corner is not None:
                    self.setCursor(CORNER_CURSORS[corner])  # стрелка по диагонали
                    return
            elif ann.hit_corner(obj, pos, tol):
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                return
        if self._selection is not None:
            if self._tool == "select":
                # «Выбор» — обычный курсор-стрелка, не прицел (фича v0.2)
                self.setCursor(Qt.CursorShape.ArrowCursor)
                return
            if ann.topmost_at(self._objects, pos, self._tol(ann.ARROW_HIT_TOL)) is not None:
                self.setCursor(Qt.CursorShape.SizeAllCursor)
                return
            if self._hover_chrome(pos_view):
                return
            if geometry.inside(self._selection, pos):
                if self._tool == "text":
                    self.setCursor(Qt.CursorShape.IBeamCursor)
                elif self._tool is not None:
                    self.setCursor(Qt.CursorShape.CrossCursor)
                else:
                    self.setCursor(self._inside_cursor())
                return
        elif self._hover_chrome(pos_view):
            return
        self.setCursor(self._idle_cursor())

    # --- объекты аннотаций ---

    def _push_history(self):
        """Снапшот списка объектов перед правкой (мементо для undo)."""
        self._history.push(deepcopy(self._objects))

    def _place_object(self, obj):
        """Добавить новый объект и сразу выбрать его.

        Единственная точка постановки: правка undoable, а свежий объект
        получает ручки и плавающую кнопку цвета без клика. Следующий press
        вне объекта и его ручек снимает выбор и начинает новую постановку
        (разводка mousePressEvent: ручки → объект → хром → инструмент).
        """
        self._push_history()
        self._apply_size(obj)
        self._objects.append(obj)
        self._selected = len(self._objects) - 1
        self.update()

    def _move_object(self, obj, dx, dy):
        """Сдвиг объекта любого типа на дельту."""
        if obj["type"] in ("arrow", "marker"):
            obj["pts"] = [(px + dx, py + dy) for px, py in obj["pts"]]
        elif obj["type"] == "num":
            obj["pos"] = (obj["pos"][0] + dx, obj["pos"][1] + dy)
        else:  # text/blur/hl/frame — у них есть rect; у текста ещё и pos
            x, y, w, h = obj["rect"]
            obj["rect"] = (x + dx, y + dy, w, h)
            if obj["type"] == "text":
                obj["pos"] = (obj["pos"][0] + dx, obj["pos"][1] + dy)
        if obj["type"] == "blur" and self._drag_blur_idx is None:
            self._blur_dirty = True

    def _resize_object(self, obj, original, pos, corner=None):
        """Ресайз за ручку: прямоугольные объекты (hl/frame/блюр/текст) —
        любой из 4 углов, противоположный закреплён ; номер —
        уголок BR (радиус бейджа); маркер не ресайзится вовсе."""
        if obj["type"] in ("blur", "hl", "spot", "frame"):
            if self._shift_drag:
                origin = ann.rect_corners(original["rect"])[(corner + 2) % 4]
                obj["rect"] = ann.square(origin, pos, self._frame_size(), corner, ann.MIN_RECT)
            else:
                obj["rect"] = ann.resize_rect_corner(original["rect"], corner, pos)
            if obj["type"] == "blur" and self._drag_blur_idx is None:
                self._blur_dirty = True
        elif obj["type"] == "text":
            self._resize_text(obj, original, pos, corner)
        elif obj["type"] == "num":
            cx, cy = original["pos"]
            obj["radius"] = max(10, min(60, round(math.hypot(pos[0] - cx, pos[1] - cy))))

    def _resize_text(self, obj, original, pos, corner):
        """Ресайз текста за угол: кегль следует за перетаскиваемой стороной,
        противоположный угол закреплён. Ширина отдельно не тянется — она
        следует за текстом и кеглем (переноса строк нет).

        Минимум — больший из двух: MIN_RECT (24 px, как у остальных
        прямоугольных объектов) и высота строки при минимальном кегле
        (TEXT_MIN_SIZE) — ниже текст нечитаем.
        """
        x, y, w, h = original["rect"]
        min_h = max(ann.MIN_RECT, self._text_height(ann.TEXT_MIN_SIZE))
        if corner in (0, 1):  # тянем верхнюю сторону — нижняя закреплена
            new_h = max(min_h, y + h - pos[1])
        else:
            new_h = max(min_h, pos[1] - y)
        size = round(original["size"] * new_h / max(1, h))
        obj["size"] = max(ann.TEXT_MIN_SIZE, min(ann.TEXT_MAX_SIZE, size))
        # ширина и высота рамки не зависят от pos: считаем метрики при
        # исходной позиции, затем сдвигаем объект под закреплённый угол
        self._measure_text(obj)
        tw, th = obj["rect"][2], obj["rect"][3]
        obj["pos"] = (
            x + w - tw if corner in (0, 3) else x,
            y + h - th if corner in (0, 1) else y,
        )
        self._measure_text(obj)

    def _text_height(self, size):
        """Высота строки текста при кегле size, px (метрики шрифта холста)."""
        font = QFont(self.font())
        font.setPixelSize(size)
        return QFontMetrics(font).height()

    def _measure_text(self, obj):
        """Обновить кэш рамки текста по метрикам шрифта (для хит-теста)."""
        font = QFont(self.font())
        font.setPixelSize(obj["size"])
        metrics = QFontMetrics(font)
        obj["rect"] = (
            obj["pos"][0], obj["pos"][1],
            metrics.horizontalAdvance(obj["text"]), metrics.height(),
        )

    def _set_tool(self, name):
        """Активировать инструмент; повторный выбор снимает активность.

        Снимаем выделение объекта при смене инструмента — иначе ручки
        выделенного объекта и рамка начинают конфликтовать (баг 8 dogfooding).
        """
        if name is not None and self._tool == name:
            name = None
        self._tool = name
        self._selected = None
        if self._panel is not None:
            self._panel.set_active_tool(name)
        self.setCursor(self._idle_cursor())
        self.update()

    def _cancel_object_drag(self):
        """Дискретная команда больше не должна продолжать старый объектный drag."""
        if self._drag_mode not in (_DRAG_OBJ, _DRAG_CORNER, _DRAG_ANCHOR):
            return
        self._drag_mode = _DRAG_NONE
        self._drag_anchor = None
        self._drag_blur_idx = None
        self._blur_dirty = True
        self.setCursor(self._idle_cursor())
        self.update()

    def _undo(self):
        self._cancel_object_drag()
        state = self._history.undo(deepcopy(self._objects))
        if state is None:
            return  # пустой стек — клик по ↩ бездействует, как Ctrl+Z
        self._objects = state
        self._restore_dim()
        self._selected = None
        self._blur_dirty = True
        self.update()

    def _redo(self):
        self._cancel_object_drag()
        state = self._history.redo(deepcopy(self._objects))
        if state is None:
            return
        self._objects = state
        self._restore_dim()
        self._selected = None
        self._blur_dirty = True
        self.update()

    def _delete_selected(self):
        """Del — удалить выбранную аннотацию."""
        self._cancel_object_drag()
        if self._selected is None or self._selected >= len(self._objects):
            return
        self._push_history()
        self._objects.pop(self._selected)
        self._selected = None
        self._blur_dirty = True
        self.update()

    # --- ввод текста ---

    def _open_text_editor(self, pos, edit_index=None):
        """Поле ввода текста: новая аннотация в точке клика (инструмент
        «Текст») или правка существующей (двойной клик по ней, edit_index).

        pos — позиция в координатах кадра; поле позиционируется через
        _to_view (в пин-окне — с зумом и прокруткой).
        """
        self._commit_text()
        if edit_index is not None:
            obj = self._objects[edit_index]
            size, color, text = obj["size"], obj["color"], obj["text"]
        else:
            size, color, text = self._sizes.get("text", ann.TEXT_SIZE), self._ann_color, ""
        editor = QLineEdit(self)
        editor.setPlaceholderText(
            QCoreApplication.translate("canvas", "Текст аннотации"))
        font = QFont(self.font())
        font.setPixelSize(self._view_font_size(size))
        editor.setFont(font)
        editor.setStyleSheet(
            f"QLineEdit {{ background: {theme.BG}; color: {color};"
            f" border: 1px solid {theme.ACCENT}; border-radius: 4px; padding: 2px 6px; }}"
        )
        editor.setText(text)
        editor.selectAll()  # правка: весь текст выделен — легко перепечатать
        # высота поля — по кеглю объекта (после ресайза поле не «уменьшается»),
        # ширина — по содержимому; кламп в пределы виджета
        view_size = self._view_font_size(size)
        height = max(30, view_size + 14)
        width = min(max(120, editor.fontMetrics().horizontalAdvance(text) + 40),
                    self.width() - 8)
        vx, vy = self._to_view(pos)
        ex = min(max(0, vx), max(0, self.width() - width - 4))
        ey = min(max(0, vy), max(0, self.height() - height - 4))
        editor.setGeometry(ex, ey, width, height)
        editor.returnPressed.connect(self._commit_text)
        editor.textChanged.connect(lambda: self._fit_editor(editor))
        editor.installEventFilter(self)
        editor.show()
        editor.setFocus()
        # позиция объекта — в координатах кадра (от клампнутого поля)
        self._text_editor = (editor, self._to_frame((ex, ey)), edit_index)
        self._set_shortcuts_enabled(False)

    def _fit_editor(self, editor):
        """Автораздвижка поля по мере ввода (правка 16.10):
        ширина следует за текстом, у правого края поле сдвигается влево."""
        width = min(max(120, editor.fontMetrics().horizontalAdvance(editor.text()) + 40),
                    self.width() - 8)
        if width == editor.width():
            return
        ex = min(editor.x(), max(0, self.width() - width - 4))
        editor.setGeometry(max(0, ex), editor.y(), width, editor.height())

    def _commit_text(self):
        """Enter в поле / клик по полотну — текст становится аннотацией
        (или правка существующей сохраняется; всё undoable)."""
        if self._text_editor is None:
            return
        editor, pos, edit_index = self._text_editor
        text = editor.text().strip()
        self._close_editor()
        if edit_index is not None:
            if edit_index >= len(self._objects):
                return  # объект уже удалён (теоретический случай) — не падаем
            obj = self._objects[edit_index]
            self._push_history()
            if not text:
                # очистил текст = удалил аннотацию (отменяемо через Ctrl+Z)
                self._objects.pop(edit_index)
                if self._selected is not None and self._selected >= edit_index:
                    self._selected = None if self._selected == edit_index else self._selected - 1
            elif text != obj["text"]:
                obj["text"] = text
                self._measure_text(obj)
            self.update()
            return
        if not text:
            return  # пустая подпись не ставится
        obj = {
            "type": "text", "pos": pos, "text": text,
            "color": self._ann_color, "size": self._sizes.get("text", ann.TEXT_SIZE),
            "rect": (pos[0], pos[1], 1, 1),
        }
        self._measure_text(obj)
        self._place_object(obj)  # свежий текст выбран: ручки и кнопка цвета

    def _discard_text(self):
        """Esc в поле / новый захват — ввод отменяется без объекта."""
        if self._text_editor is None:
            return
        self._close_editor()

    def _close_editor(self):
        editor, _, _ = self._text_editor
        self._text_editor = None
        editor.removeEventFilter(self)
        editor.hide()
        editor.deleteLater()
        self._set_shortcuts_enabled(True)

    def _set_shortcuts_enabled(self, enabled):
        for shortcut in self._shortcuts:
            shortcut.setEnabled(enabled)

    # --- клавиатура ---

    def keyPressEvent(self, event):
        if self._preview:
            return
        if (event.key() == Qt.Key.Key_Space and not event.isAutoRepeat()
                and self._selection and self._text_editor is None
                and self._drag_mode == _DRAG_NONE and not self._preview
                and not any(p.isVisible() for p in self._popups.values())):
            self._preview = True
            self._set_shortcuts_enabled(False)
            self._preview_widgets = [w for w in self.findChildren(
                QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly) if not w.isHidden()]
            for widget in self._preview_widgets:
                widget.hide()
            self.update()
        elif event.key() == Qt.Key.Key_Shift:
            self._shift_changed(True)
        elif event.key() == Qt.Key.Key_Escape:
            self._escape()

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Shift:
            self._shift_changed(False)
        elif event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._end_preview()
        else:
            super().keyReleaseEvent(event)

    def _end_preview(self):
        if not self._preview:
            return
        self._preview = False
        self._set_shortcuts_enabled(True)
        for widget in self._preview_widgets:
            if widget not in (self._size_hint, getattr(self, "_pin_bubble", None)):
                widget.show()
        self._preview_widgets = []
        self.update()

    def event(self, event):
        if (event.type() in (QEvent.Type.WindowDeactivate, QEvent.Type.Hide)
                and getattr(self, "_preview", False)):
            self._end_preview()
        return super().event(event)

    def _paint_preview(self, painter):
        # Тот же экспорт, без записи в файл или буфер.
        pm = self._render_final()
        size = pm.deviceIndependentSize()
        area = self.rect().adjusted(6, 6, -6, -6)
        ratio = min(1.0, area.width() / size.width(), area.height() / size.height())
        painter.fillRect(self.rect(), QColor(theme.NAVY))
        target = QRectF(0, 0, size.width() * ratio, size.height() * ratio)
        target.moveCenter(QRectF(area).center())
        painter.drawPixmap(target, pm, QRectF(pm.rect()))

    def eventFilter(self, obj, event):
        if hasattr(self, "_fold") and self._fold_owner is not None:
            if obj in (self._stepper, self._color_chip):
                if event.type() == QEvent.Type.Enter:
                    self._expand_stepper()
                elif event.type() == QEvent.Type.Leave:
                    self._fold_timer.start()
            elif obj is self._popups.get("color") and event.type() == QEvent.Type.Hide:
                self._fold_timer.start()
        if event.type() in (QEvent.Type.Wheel, QEvent.Type.MouseButtonDblClick):
            kind = getattr(obj, "_name", None)
            if obj in (self._stepper, self._color_chip, self._value_label, *self._steps.values()):
                selected = self._chosen()
                kind = selected["type"] if selected else None
                if event.type() == QEvent.Type.MouseButtonDblClick:
                    if obj is self._value_label and kind and kind != "text":
                        self._adjust(kind, 0)
                        return True
                    return False
            if kind in ann.PARAMS:
                if event.type() == QEvent.Type.Wheel:
                    return self._wheel(event, kind)
                if event.button() == Qt.MouseButton.LeftButton:
                    self._selected = getattr(self, "_before_tool_click", self._selected)
                    if self._chosen() is None or self._chosen()["type"] != kind:
                        self._selected = None
                    self._adjust(kind, 0)
                    return True
        elif event.type() == QEvent.Type.MouseButtonPress:
            if getattr(obj, "_name", None) in ann.PARAMS:
                self._before_tool_click = self._selected
        # Esc по уровням, даже когда фокус на кнопке панели/попапа/поле ввода
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self._escape()
            return True
        return super().eventFilter(obj, event)

    def _escape(self):
        """Esc по уровням : попап → ввод текста → выбор/инструмент →
        выход из холста."""
        if self._close_popups():
            return
        if self._text_editor is not None:
            self._discard_text()
            return
        if self._selected is not None or self._tool is not None:
            self._selected = None
            self._set_tool(None)
            self.update()
            return
        self._finish()

    # --- панель инструментов и попапы ---

    def _toggle_popup(self, name, anchor=None):
        """Открыть/закрыть попап у кнопки; другие попапы закрываются."""
        target = self._popups[name]
        for key, popup in self._popups.items():
            if key != name:
                popup.hide()
        if target.isVisible():
            target.hide()
            return
        if name == "settings":
            # синхронизируем тумблеры с сохранёнными значениями
            target.set_mode(settings.panel_mode())
            target.set_watermark(settings.watermark_enabled())
            target.set_hotkey_label(hotkey.combo_label(settings.capture_hotkey()))
            target.set_quiet_hotkey_label(hotkey.combo_label(settings.quiet_hotkey()))
            target.set_suppress_prtscr(settings.suppress_prtscr())
            target.set_autostart(settings.autostart_enabled())
            target.set_window_snap(settings.window_snap_enabled())
        btn = self._panel.button(name)
        if name == "resize" and self._selection:
            size = self._selection_pixel_size()
            target.set_dimensions(size.width(), size.height())
        elif name == "color":
            self._sync_color()
        if anchor is None:
            anchor = QRect(btn.mapTo(self, QPoint(0, 0)), btn.size())
        # Текст сочетаний и размеров обновляется уже после создания попапа.
        # Пересчитать вложенные строки до привязки окна к краю экрана.
        target.ensurePolished()
        layout = target.layout()
        for index in range(layout.count()):
            child = layout.itemAt(index).layout()
            if child is not None:
                child.invalidate()
        layout.invalidate()
        layout.activate()
        target.adjustSize()
        bounds = (0, 0, self.width(), self.height())
        pos = panel_layout.popup_place(
            anchor.getRect(),
            (target.width(), target.height()),
            bounds,
        )
        target.move(*pos)
        target.show()
        target.raise_()

    def _close_popups(self):
        """Закрыть открытые попапы; True — если что-то закрыли (для Esc по уровням)."""
        closed = False
        for popup in self._popups.values():
            if popup.isVisible():
                popup.hide()
                closed = True
        return closed

    def _on_panel_action(self, name):
        """Кнопки панели: попапы, инструменты, действия золотого пути."""
        if self._text_editor is not None:
            self._commit_text()  # действие по кнопке фиксирует вводимый текст
        if name in ("resize", "color", "settings"):
            # кнопки-меню: своё меню переключают, чужие закрывают
            self._toggle_popup(name)
            return
        # любое другое действие панели скрывает открытые меню (баг-репорт
        # 16.10: попап масштаба оставался поверх диалога сохранения)
        self._close_popups()
        if name in TOOLS:
            self._set_tool(name)
        elif name == "undo":
            self._undo()
        elif name == "copy":
            self._copy_to_clipboard()
        elif name == "save":
            self._save_as()
        elif name == "folder":
            self._open_folder()
        elif name == "open_file":
            self._open_saved_file()
        elif name == "mail":
            self._send_mail()
        elif name == "pin":
            self._pin_action()
        elif name == "brand":
            # монограмма в конце панели — «О программе», как в меню трея
            # (обе панели, панель захвата и панель пин-окна)
            show_about()
        elif name == "cancel":
            self._finish()

    # --- OCR: действие, а не разметка (часть 1) ---

    def _recognize_region(self, rect):
        """Распознать регион кадра: текст → в буфер, тост с числом символов.

        Берётся чистый снапшот (аннотации не мешают), распознавание — в фоне
        (ocr.OcrWorker). Объект-аннотация не создаётся: в файл, буфер-кадр
        и undo-стек OCR не попадает, инструмент остаётся активным.
        """
        self._ocr.start(self._snapshot.toImage().copy(self._physical_rect(rect)))

    def _on_ocr_finished(self, text):
        """Результат распознавания (GUI-поток): буфер сразу, тост — когда
        скан-полоса добежит до конца, чтобы сканирование не выглядело
        оборванным на полпути."""
        if text:
            QGuiApplication.clipboard().setText(text)
        self._finish_ocr_hold(lambda: self._show_toast(ocr.toast_text(text)))

    def _on_ocr_failed(self, reason):
        """Движок недоступен: понятный тост, приложение продолжает работу."""
        message = QCoreApplication.translate(
            "canvas", "OCR недоступен: {reason}").format(reason=reason)
        self._finish_ocr_hold(lambda: self._show_toast(message))

    def _sync_scale(self):
        self._popups["resize"].set_scale(self._scale_percent)
        self._panel.button("resize").set_badge(f"{self._scale_percent}%")

    def _on_scale_chosen(self, value):
        self._scale_percent = value
        self._sync_scale()
        self._popups["resize"].hide()

    def _sync_color(self):
        obj = self._chosen()
        color = obj["color"] if obj and ann.has_color(obj) else self._ann_color
        self._panel.button("color").set_fill_color(color)
        self._popups["color"].set_color(color)

    def _on_color_chosen(self, hex_color):
        self._ann_color = hex_color  # новые объекты — этим цветом
        self._popups["color"].hide()
        # выбранному объекту цвет меняем тоже (правка undoable)
        if self._selected is not None and self._selected < len(self._objects):
            obj = self._objects[self._selected]
            if ann.has_color(obj) and obj["color"] != hex_color:
                self._push_history()
                obj["color"] = hex_color
                self.update()
        self._sync_color()

    def _on_mode_chosen(self, mode):
        settings.set_panel_mode(mode)
        self._popups["settings"].set_mode(mode)

    def _on_watermark_toggled(self, enabled):
        settings.set_watermark_enabled(enabled)
        self.update()

    def _on_window_snap_toggled(self, enabled):
        """Тумблер авто-выделения окна.

        Список окон снимается при открытии захвата, поэтому настройка
        действует со следующего захвата — текущий не трогаем.
        """
        settings.set_window_snap_enabled(enabled)

    def _on_hotkey_chosen(self, combo):
        """Новое сочетание захвата: сохраняем и пересоздаём хук сразу,
        без перезапуска (фича v0.2). Конфликт с чужим перехватчиком
        надёжно не проверяется — предупреждаем в тосте (решение 24.10)."""
        settings.set_capture_hotkey(combo)
        hotkey.get_listener().reload()
        label = hotkey.combo_label(combo)
        self._show_toast(QCoreApplication.translate(
            "canvas", "Горячая клавиша: {label}. Если не срабатывает — проверьте "
                      "конфликт с другими программами").format(label=label))

    def _on_quiet_hotkey_chosen(self, combo):
        """Новое сочетание тихого захвата: сохраняем и пересоздаём хуки
        сразу. Тост не показываем — как в окне из трея."""
        settings.set_quiet_hotkey(combo)
        hotkey.get_listener().reload()

    def _on_suppress_toggled(self, enabled):
        """Тумблер перехвата PrtScr: применяется сразу, без перезапуска."""
        settings.set_suppress_prtscr(enabled)
        hotkey.get_listener().reload()

    # --- золотой путь: кадр, файл, буфер, папка, почта ---

    def _selection_pixmap(self):
        """Чистый physical crop по logical/device-independent выделению."""
        return self._snapshot.copy(self._physical_rect(self._selection))

    def _render_final(self):
        """Итоговый кадр: выделение + блюр + аннотации + полоска-визитка.

        Именно он уходит в файл и буфер (спецификация визитки);
        в пин-окне правило то же: пин — просмотр, в файл уходит рамка.
        """
        pm = self._selection_pixmap()
        sx, sy, sw, sh = self._selection
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        mosaicked = self._mosaic_source()
        if mosaicked is not None:
            sel = QRect(sx, sy, sw, sh)
            for obj in self._objects:
                if obj["type"] == "blur":
                    source = QRect(*obj["rect"]).intersected(sel)
                    painter.drawImage(source.translated(-sx, -sy), mosaicked,
                                      self._physical_rect(source))
        self._paint_objects(painter, offset=(-sx, -sy), export=True)
        if settings.watermark_enabled() and watermark.fits(sw, sh):
            watermark.draw(painter, (0, 0, sw, sh))
        painter.end()
        return pm

    def _scaled_for_file(self, pm):
        """Кадр с применённым пресетом масштаба (100/75/50) — для файла."""
        w, h = storage.scale_size((pm.width(), pm.height()), self._scale_percent)
        if (w, h) == (pm.width(), pm.height()):
            return pm
        return pm.scaled(
            w, h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    def _save_file(self, pm):
        """Записать кадр по маске в Рисунки/LogaShot; папку создать при надобности.

        Формат файла — из настроек : png по умолчанию, jpg по выбору.
        """
        folder = storage.shot_dir(Path.home())
        folder.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        fmt = settings.file_format()
        counter = storage.next_counter((p.name for p in folder.iterdir()), now)
        path = folder / storage.file_name(now, counter, ext=storage.ext_for(fmt))
        if not pm.save(str(path), storage.writer_for(fmt)):
            raise OSError(f"QPixmap.save вернул False: {path}")
        return path

    def _confirm(self):
        """Enter: файл по маске + кадр в буфер + тост «готово» → выход."""
        if self._selection is None or self._text_editor is not None:
            return
        self._close_popups()  # действие с клавиатуры тоже скрывает меню
        pm = self._render_final()
        QGuiApplication.clipboard().setPixmap(pm)
        try:
            self._remember_saved(self._save_file(self._scaled_for_file(pm)))
            text = QCoreApplication.translate(
                "canvas", "Сохранено в Рисунки · Скопировано")
        except OSError:
            # ошибка = факт + выход (гайд тона); кадр уже в буфере, не теряется
            text = QCoreApplication.translate(
                "canvas", "Файл не сохранился, но кадр в буфере")
        self._show_toast(text)
        self._finish()

    def _copy_to_clipboard(self):
        """Ctrl+C / кнопка «копировать»: кадр в буфер → выход из режима захвата.

        Решение 16.10: после копирования оверлей закрывается,
        как и при Enter (сценарий «снял → отправил» без лишних шагов).
        """
        if self._selection is None or self._text_editor is not None:
            return
        self._close_popups()  # действие с клавиатуры тоже скрывает меню
        QGuiApplication.clipboard().setPixmap(self._render_final())
        self._show_toast(
            QCoreApplication.translate("canvas", "Скопировано в буфер"))
        self._finish()

    def _save_as(self):
        """Ctrl+S / кнопка «сохранить»: диалог сохранения, после записи —
        выход из захвата и открытие папки со скрином (решение
        23.10/24.10; Enter — автосохранение — остаётся «тихим», без папки)."""
        if self._selection is None or self._text_editor is not None:
            return
        self._close_popups()  # меню не висит поверх диалога сохранения
        folder = storage.shot_dir(Path.home())
        folder.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        fmt = settings.file_format()
        ext = storage.ext_for(fmt)
        counter = storage.next_counter((p.name for p in folder.iterdir()), now)
        default = folder / storage.file_name(now, counter, ext=ext)
        path, _ = QFileDialog.getSaveFileName(
            self, QCoreApplication.translate("canvas", "Сохранить скриншот"),
            str(default), f"{ext.upper()} (*.{ext})"
        )
        if not path:
            return  # отменили — остаёмся в режиме захвата
        saved = Path(path)
        if not self._scaled_for_file(self._render_final()).save(
                str(saved), storage.writer_for(fmt)):
            self._show_toast(QCoreApplication.translate(
                "canvas", "Файл не сохранился — проверьте доступ к папке"))
            return
        self._remember_saved(saved)
        try:
            storage.open_shots_folder(saved.parent)
            self._show_toast(QCoreApplication.translate(
                "canvas", "Скриншот сохранён — открываю папку"))
        except OSError:
            self._show_toast(QCoreApplication.translate(
                "canvas", "Сохранён в {folder}, но папку не открыл"
            ).format(folder=saved.parent))
        self._finish()

    def _remember_saved(self, path):
        """Запомнить файл, сохранённый в этом захвате (Enter или Ctrl+S).

          кнопка «Открыть файл» по варианту Б открывает последний
        скриншот папки, а этот путь нужен, когда Ctrl+S ушёл в другую папку —
        и чтобы панель сразу обновила состояние кнопки.
        """
        self._saved_path = Path(path)
        self._update_open_file_button()

    def _forget_saved(self):
        """Новый захват — новый файл: путь прошлого захвата больше не наш.

        Кнопка «Открыть файл» при этом не гаснет, если в папке есть скриншоты:
        по варианту Б она открывает последний из папки.
        """
        self._saved_path = None
        self._update_open_file_button()

    def _update_open_file_button(self):
        """Кнопка «Открыть файл» приглушена, только когда открывать нечего.

        Вариант Б : цель — последний скриншот папки, поэтому
        кнопка жива и в новом захвате; приглушена, если в папке нет ни одного
        нашего скриншота и в этом захвате ещё ничего не сохраняли.
        """
        if self._panel is None:
            return
        button = self._panel.button("open_file")
        if button is not None:
            button.set_dimmed(self._open_file_target() is None)

    def _open_file_target(self):
        """Что откроет кнопка: последний скриншот папки или файл этого захвата.

        Папка — источник «последнего» (вариант Б); файл захвата нужен, когда
        Ctrl+S сохранил в выбранное место вне папки скриншотов.
        """
        target = storage.latest_shot(storage.shot_dir(Path.home()))
        if target is not None:
            return target
        if self._saved_path is not None and self._saved_path.is_file():
            return self._saved_path
        return None

    def _open_saved_file(self):
        """Кнопка «Открыть файл»: открыть последний сохранённый скриншот.

        Вариант Б : берём самый свежий файл папки скриншотов —
        включая снятый в прошлом захвате. Открывать нечего — тост-подсказка
        (ошибка = факт + выход), захват живёт.
        """
        self._close_popups()
        target = self._open_file_target()
        self._update_open_file_button()  # состояние кнопки — по факту на диске
        if target is None:
            self._show_toast(QCoreApplication.translate(
                "canvas", "Сначала сохраните — Enter"))
            return
        try:
            storage.open_shot_file(target)
        except OSError as exc:
            self._show_toast(QCoreApplication.translate(
                "canvas", "Не удалось открыть файл — {reason}"
            ).format(reason=exc))
            return
        self._show_toast(QCoreApplication.translate(
            "canvas", "Открываю файл"))

    def _open_folder(self):
        """Ctrl+O / кнопка «папка»: открыть папку сохранения в проводнике."""
        self._close_popups()  # действие с клавиатуры тоже скрывает меню
        folder = storage.shot_dir(Path.home())
        try:
            storage.open_shots_folder(folder)
        except OSError as exc:
            # ошибка = факт + выход; захват не трогаем — он ещё нужен
            self._show_toast(QCoreApplication.translate(
                "canvas", "Не удалось открыть папку — {reason}"
            ).format(reason=exc))
            return
        self._show_toast(QCoreApplication.translate(
            "canvas", "Открываю папку со скриншотами"))
        # перекрывающее окно закрывается: иначе папка окажется под ним
        self._exit_before_folder()

    def _send_mail(self):
        """Ctrl+M / кнопка «В почту»: письмо с вложением кадра.

        Кадр пишется во временную папку по той же маске имён. Почтового
        клиента нет — кадр уходит в буфер, тост объясняет (гайд тона).
        """
        if self._selection is None or self._text_editor is not None:
            return
        self._close_popups()  # действие с клавиатуры тоже скрывает меню
        pm = self._scaled_for_file(self._render_final())
        temp_dir = Path(tempfile.gettempdir()) / "LogaShot"
        try:
            temp_dir.mkdir(parents=True, exist_ok=True)
            now = datetime.now()
            counter = storage.next_counter((p.name for p in temp_dir.iterdir()), now)
            path = temp_dir / storage.file_name(now, counter)
            if not pm.save(str(path), "PNG"):
                raise OSError(f"QPixmap.save вернул False: {path}")
        except OSError:
            self._show_toast(QCoreApplication.translate(
                "canvas", "Файл не сохранился — проверьте доступ к диску"))
            return
        try:
            mailer.send_mail(path)
        except mailer.MailUnavailableError:
            # выход из ситуации — кадр в буфере (гайд тона, строка про Outlook)
            QGuiApplication.clipboard().setPixmap(self._render_final())
            self._show_toast(QCoreApplication.translate(
                "canvas", "Не нашли почтовый клиент — кадр уже в буфере"))
            return
        self._show_toast(QCoreApplication.translate(
            "canvas", "Письмо открыто в почте"))
        self._finish()

    def _show_toast(self, text, action_text=None, on_action=None):
        """Показать тост у панели; прежний (если висит) заменяется новым."""
        if self._toast is not None:
            self._toast.close()  # destroyed старого придёт позже — ген ниже его отсечёт
            self._toast = None
        toast = Toast(text, action_text)
        if on_action is not None:
            toast.action_clicked.connect(on_action)
        toast.adjustSize()
        self._toast_gen += 1
        gen = self._toast_gen
        toast.destroyed.connect(lambda: self._forget_toast(gen))
        self._toast = toast
        self._place_toast()
        toast.show()
        toast.raise_()

    def _forget_toast(self, gen):
        # тост удалился: забываем его, только если он ещё текущий
        if self._toast_gen == gen:
            self._toast = None

    def _place_toast(self):
        """Тост следует за панелью и не перекрывает её.

        Тост — отдельное окно, поэтому позиция считается в глобальных
        координатах (холст может начинаться не в (0,0) при двух мониторах).
        """
        if self._toast is None:
            return
        anchor = self._toast_anchor()
        if anchor is None:
            return
        pos = panel_layout.toast_place(
            anchor, (self._toast.width(), self._toast.height()),
            _virtual_geometry_tuple(),
        )
        self._toast.move(*pos)

    # --- мозаика блюра ---

    def _mosaic_source(self):
        """QImage снимка с применёнными блюрами; None, если блюров нет.

        Кэш пересчитывается только когда блюры менялись (_blur_dirty) —
        перетаскивание стрелок и текста мозаику не пересчитывает.
        Блюр, который сейчас тащат, исключается из кэша и рисуется
        отдельным превью — так drag не фризит UI (баг 5 dogfooding).
        """
        rects = [
            o for i, o in enumerate(self._objects)
            if o["type"] == "blur" and i != self._drag_blur_idx
        ]
        if not rects:
            return None
        if self._blur_dirty or self._mosaicked is None:
            img = self._snapshot.toImage().convertToFormat(QImage.Format.Format_RGB32)
            img.setDevicePixelRatio(self._snapshot.devicePixelRatio())
            for obj in rects:
                rect = obj["rect"]
                physical = self._physical_rect(rect)
                physical_tuple = (physical.x(), physical.y(), physical.width(), physical.height())
                blur.mosaic_image(img, physical_tuple, self._parameter("blur", obj))
            self._mosaicked = img
            self._blur_dirty = False
        return self._mosaicked

    # --- отрисовка аннотаций (вызывается из paintEvent подкласса) ---

    def _paint_spots(self, painter, ox, oy, export):
        regions = [o["rect"] for o in self._objects if o["type"] == "spot"]
        if not export and self._draft and self._draft["type"] == "spot":
            regions.append(self._draft["rect"])
        if not regions or not self._selection:
            return
        x, y, w, h = self._selection
        dim = self._sizes.get("spot", 50)
        if not dim or w < 1 or h < 1:
            return
        # Единая маска. Сначала все внешние контуры, затем все внутренние.
        # Замена альфы вместо её сложения сохраняет свет на пересечениях.
        mask = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        tint = QColor(theme.NAVY)
        tint.setAlpha(round(255 * dim / 100))
        mask.fill(tint)
        mp = QPainter(mask)
        mp.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        mp.setPen(Qt.PenStyle.NoPen)
        for radius in range(12, -1, -1):
            t = radius / 13
            tint.setAlpha(round(255 * dim / 100 * t * t * (3 - 2 * t)))
            mp.setBrush(tint)
            for left, top, width, height in regions:
                rect = QRectF(left - x, top - y, width, height)
                if not rect.isEmpty():
                    mp.drawRoundedRect(rect.adjusted(-radius, -radius, radius, radius),
                                       radius, radius)
        mp.end()
        painter.drawImage(QPoint(x + ox, y + oy), mask)

    def _paint_objects(self, painter, offset=(0, 0), export=False):
        """Аннотации поверх кадра; блюр рисуется отдельно (кэш мозаики).

        Рисует в КООРДИНАТАХ КАДРА — зум/сдвиг задаёт подкласс трансформом
        painter'а до вызова. offset — сдвиг для экспорта в кропнутый кадр.
        export=True — без подсветки выбранного (в файл не уходит).
        """
        ox, oy = offset
        self._paint_spots(painter, ox, oy, export)
        for i, obj in enumerate(self._objects):
            kind = obj["type"]
            if kind == "arrow":
                self._paint_arrow(painter, obj, ox, oy)
            elif kind == "text":
                self._paint_text(painter, obj, ox, oy)
            elif kind == "num":
                self._paint_num(painter, obj, ox, oy)
            elif kind == "marker":
                self._paint_marker(painter, obj, ox, oy)
            elif kind == "hl":
                self._paint_hl(painter, obj, ox, oy)
            elif kind == "frame":
                self._paint_frame(painter, obj, ox, oy)
            if not export and i == self._selected:
                self._paint_selection_chrome(painter, obj, ox, oy)

    def _paint_selection_chrome(self, painter, obj, ox=0, oy=0):
        """Ручки выбранного объекта: 3 опорные точки стрелки, 4 угла
        прямоугольных объектов (hl/frame/блюр/текст, и) или
        уголок BR у номера. У маркера ручек нет — он не ресайзится."""
        if obj["type"] == "marker":
            return
        painter.setPen(QPen(QColor(theme.NAVY), 1))
        painter.setBrush(QColor(theme.BG))
        if obj["type"] == "arrow":
            points = obj["pts"]
        elif ann.has_rect_corners(obj):
            points = ann.rect_corners(obj["rect"])
        else:
            points = [ann.corner_point(obj)]
        half = ann.ANCHOR_HALF
        for px, py in points:
            painter.drawRect(px + ox - half, py + oy - half, half * 2, half * 2)

    def _outline_pen(self, color_hex, width):
        """Тёмная обводка для почти белых фигур: на светлом кадре их не видно."""
        if not theme.is_light(color_hex):
            return None
        pen = QPen(QColor(theme.ANN_OUTLINE), width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen

    def _paint_arrow(self, painter, obj, ox=0, oy=0):
        pts = [(px + ox, py + oy) for px, py in obj["pts"]]
        tail, bend, tip = pts
        dx, dy = tip[0] - bend[0], tip[1] - bend[1]
        len2 = math.hypot(dx, dy)
        len1 = math.hypot(bend[0] - tail[0], bend[1] - tail[1])
        degenerate = len1 < 0.5 or len2 < 0.5  # вырожденная точка — как есть

        def stroke(pen):
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if degenerate:
                painter.drawPolyline([QPointF(*p) for p in pts])
                return
            # стрелка — квадратичная кривая Безье (правка 16.10, вид —
            # как в прототипе): точка сгиба — управляющая, изгиб плавный целиком
            path = QPainterPath(QPointF(*tail))
            path.quadTo(QPointF(*bend), QPointF(*tip))
            painter.drawPath(path)
            # наконечник: две линии под 150° от касательной в острие — для
            # квадратичной кривой это направление «сгиб → острие»
            head = max(10.0, obj["width"] * 4)
            base = math.atan2(dy, dx)
            for sign in (1, -1):
                angle = base + sign * math.radians(150)
                painter.drawLine(
                    QPointF(*tip),
                    QPointF(tip[0] + head * math.cos(angle),
                            tip[1] + head * math.sin(angle)),
                )

        outline = self._outline_pen(obj["color"], obj["width"] + 3)
        if outline is not None:
            stroke(outline)
        pen = QPen(QColor(obj["color"]), obj["width"])
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        stroke(pen)

    def _paint_text(self, painter, obj, ox=0, oy=0):
        painter.save()  # шрифт объекта не должен течь наружу (баг: росла
        font = QFont(self.font())  # плашка размеров после смены кегля)
        font.setPixelSize(obj["size"])
        painter.setFont(font)
        x, y = obj["pos"]
        baseline = y + oy + painter.fontMetrics().ascent()
        outline = self._outline_pen(obj["color"], 2.0)
        if outline is None:
            painter.setPen(QPen(QColor(obj["color"])))
            painter.drawText(x + ox, baseline, obj["text"])
        else:
            # белый текст: обводим глифы тёмным, иначе на светлом кадре пропадает
            path = QPainterPath()
            path.addText(x + ox, baseline, font, obj["text"])
            painter.setPen(outline)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(obj["color"]))
            painter.drawPath(path)
        painter.restore()

    def _paint_marker(self, painter, obj, ox=0, oy=0):
        """Маркер (спека v0.2, мок v2.13): линия 3,5 px цвета аннотаций
        сквозь все точки + кружок радиуса 1,75 px на каждой — визуально
        сплошной росчерк, как карандаш в Paint."""
        pts = [(px + ox, py + oy) for px, py in obj["pts"]]
        if len(pts) < 2:
            return
        polyline = [QPointF(*p) for p in pts]
        width = obj.get("width", ann.MARKER_WIDTH)
        r = width / 2

        def stroke(pen, dot_radius):
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(polyline)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(pen.color())
            for px, py in pts:
                painter.drawEllipse(QPointF(px, py), dot_radius, dot_radius)

        outline = self._outline_pen(obj["color"], width + 3)
        if outline is not None:
            stroke(outline, r + 1.5)
        pen = QPen(QColor(obj["color"]), width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        stroke(pen, r)

    def _paint_hl(self, painter, obj, ox=0, oy=0):
        """Выделение области (спека v0.2): жёлтая полупрозрачная заливка
        + внутренняя обводка 1,5 px; цвет фиксированный, не аннотаций."""
        fill = QColor(*ann.HL_FILL)
        if "transparency" in obj:
            fill.setAlpha(round(255 * (100 - obj["transparency"]) / 100))
        border = QColor(*ann.HL_BORDER)
        rect = QRect(*obj["rect"]).translated(ox, oy)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, ann.HL_RADIUS, ann.HL_RADIUS)
        pen = QPen(border, 1.5)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1),
                                ann.HL_RADIUS, ann.HL_RADIUS)

    def _paint_frame(self, painter, obj, ox=0, oy=0):
        """Рамка (спека v0.2): обводка 3 px цвета аннотаций, без заливки."""
        rect = QRect(*obj["rect"]).translated(ox, oy)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        width = obj.get("width", ann.FRAME_BORDER_W)
        outline = self._outline_pen(obj["color"], width + 3)
        if outline is not None:
            painter.setPen(outline)
            painter.drawRoundedRect(rect, ann.FRAME_RADIUS, ann.FRAME_RADIUS)
        pen = QPen(QColor(obj["color"]), width)
        painter.setPen(pen)
        painter.drawRoundedRect(rect, ann.FRAME_RADIUS, ann.FRAME_RADIUS)

    def _paint_num(self, painter, obj, ox=0, oy=0):
        painter.save()
        cx, cy = obj["pos"][0] + ox, obj["pos"][1] + oy
        r = obj["radius"]
        outline = self._outline_pen(obj["color"], 1.5)
        painter.setPen(outline if outline is not None else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(obj["color"]))
        painter.drawEllipse(cx - r, cy - r, r * 2, r * 2)
        font = QFont(self.font())
        font.setPixelSize(max(9, round(r * 1.1)))
        font.setBold(True)
        painter.setFont(font)
        # на белом бейдже цифра тёмная, иначе её не видно
        digit = theme.ANN_OUTLINE if theme.is_light(obj["color"]) else theme.BG
        painter.setPen(QPen(QColor(digit)))
        painter.drawText(cx - r, cy - r, r * 2, r * 2,
                         Qt.AlignmentFlag.AlignCenter, str(obj["value"]))
        painter.restore()

    def _paint_draft(self, painter):
        """Предпросмотр рисуемого объекта: стрелка/маркер — как готовые,
        блюр — рамка-превью, выделение/рамка — своим стилем, OCR — пунктиром
        выделения (объекта не будет: регион уходит в распознавание)."""
        kind = self._draft["type"]
        self._apply_size(self._draft)
        if kind == "spot":
            return
        if kind == "arrow":
            self._paint_arrow(painter, self._draft)
        elif kind == "marker":
            self._paint_marker(painter, self._draft)
        elif kind == "hl":
            self._paint_hl(painter, self._draft)
        elif kind == "frame":
            self._paint_frame(painter, self._draft)
        elif kind == "ocr":
            self._paint_ocr_frame(painter, QRect(*self._draft["rect"]))
        else:
            self._paint_blur_preview(painter, self._draft["rect"])

    def _paint_in_progress(self, painter):
        """Всё незавершённое рисование: росчерк маркера следует за курсором
        (как карандаш в Paint), draft-объект — своим превью."""
        if self._drag_mode == _DRAG_MARKER and self._drag_anchor:
            self._paint_marker(painter, {
                "type": "marker", "pts": self._drag_anchor,
                "width": self._sizes.get("marker", ann.MARKER_WIDTH),
                "color": self._ann_color,
            })
        if self._draft is not None:
            self._paint_draft(painter)
        if self._ocr_hold is not None:
            progress = None
            if theme.OCR_SCAN_BAND:
                elapsed = time.monotonic() - self._ocr_hold_started
                progress = (elapsed / theme.OCR_BAND_PERIOD) % 1.0
            self._paint_ocr_frame(painter, QRect(*self._ocr_hold), progress)

    def _paint_blur_preview(self, painter, rect):
        """Превью блюра: полупрозрачная рамка со штриховой границей."""
        fill = QColor(theme.NAVY)
        fill.setAlpha(60)
        painter.setPen(QPen(QColor(theme.ACCENT), 1, Qt.PenStyle.DashLine))
        painter.setBrush(fill)
        painter.drawRect(QRect(*rect))

    def _paint_dashed_frame(self, painter, rect):
        """Рамка выделения: штрих-пунктир акцент/белый (два пера со сдвигом).

        Штрих выровнен по целым физическим пикселям : толщина — ровно
        1 физ. px, координаты — по центрам пикселей. Иначе на дробном dpr
        (105/125/150%) линия в 1 логический px распыляется сглаживанием, и
        картина зависит от субпиксельной фазы ребра: левое «худеет», верх
        чёткий, после пина туда-обратно — наоборот. Стиль (пунктир, шаг 4 px,
        акцент/белый) не меняется: шаг задаётся в единицах толщины пера,
        поэтому остаётся 4 логических px на любом масштабе.
        """
        transform = painter.deviceTransform()
        scale = transform.m11()  # device-пикселей на логический (dpr × зум пин-окна)
        x0, y0, x1, y1, width = geometry.stroke_frame(
            (rect.x(), rect.y(), rect.width(), rect.height()),
            scale, (transform.dx(), transform.dy()),
        )
        # drawRect заливает текущей кистью — после аннотаций она цветная,
        # сбрасываем, иначе всё выделение заливается цветом последнего объекта
        painter.setBrush(Qt.BrushStyle.NoBrush)
        dash = DASH * scale  # dashPattern и offset — в единицах толщины пера
        edges = ((x0, y0, x1, y0), (x1, y0, x1, y1),
                 (x1, y1, x0, y1), (x0, y1, x0, y0))
        for color, offset in ((theme.ACCENT, 0.0), (theme.BG, dash)):
            pen = QPen(QColor(color), width)
            pen.setDashPattern([dash, dash])
            pen.setDashOffset(offset)
            painter.setPen(pen)
            for x_start, y_start, x_end, y_end in edges:
                painter.drawLine(QPointF(x_start, y_start), QPointF(x_end, y_end))

    # --- выделение под OCR: рамка, дымка, скан-полоса ---

    def _paint_ocr_frame(self, painter, rect, progress=None):
        """Рамка выделения под OCR: акцентная рамка, бело-голубая дымка и
        мягкое свечение к краям.

        Всё это — только превью поверх холста: в кадр для распознавания не
        попадает, OCR получает чистый снапшот (дымка мешала бы движку).
        """
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        if w <= 0 or h <= 0:
            return
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)

        haze = QColor(theme.OCR_HAZE)
        haze.setAlpha(round(255 * theme.OCR_HAZE_ALPHA))
        painter.setBrush(haze)
        painter.drawRect(rect)

        band = min(theme.OCR_GLOW_PX, w / 2, h / 2)
        if band > 1:
            glow = QColor(theme.OCR_GLOW)
            glow.setAlpha(round(255 * theme.OCR_GLOW_ALPHA))
            fade = QColor(glow)
            fade.setAlpha(0)
            strips = (
                (QPointF(x, y), QPointF(x, y + band), QRect(x, y, w, band)),
                (QPointF(x, y + h), QPointF(x, y + h - band), QRect(x, y + h - band, w, band)),
                (QPointF(x, y), QPointF(x + band, y), QRect(x, y, band, h)),
                (QPointF(x + w, y), QPointF(x + w - band, y), QRect(x + w - band, y, band, h)),
            )
            for start, stop, area in strips:
                gradient = QLinearGradient(start, stop)
                gradient.setColorAt(0.0, glow)
                gradient.setColorAt(1.0, fade)
                painter.setBrush(gradient)
                painter.drawRect(area)

        if progress is not None:
            self._paint_ocr_band(painter, rect, progress)

        # рамка лежит СНАРУЖИ выделения, ровно OCR_FRAME_PX физических пикселей
        transform = painter.deviceTransform()
        scale = transform.m11() or 1.0
        shift_x, shift_y = transform.dx(), transform.dy()
        px = theme.OCR_FRAME_PX
        dx = math.floor(x * scale + shift_x + 0.5)
        dy = math.floor(y * scale + shift_y + 0.5)
        dw = math.floor((x + w) * scale + shift_x + 0.5) - dx
        dh = math.floor((y + h) * scale + shift_y + 0.5) - dy
        half = px / 2
        painter.setPen(QPen(QColor(theme.ACCENT), px / scale))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF((dx - half - shift_x) / scale, (dy - half - shift_y) / scale,
                                (dw + px) / scale, (dh + px) / scale))

        # тонкое белое кольцо вплотную к рамке (вариант A макета): на тёмном
        # фоне акцентная рамка иначе сливается с фоном
        rpx = theme.OCR_RING_PX
        if rpx:
            ring = QColor(theme.OCR_RING)
            ring.setAlpha(round(255 * theme.OCR_RING_ALPHA))
            rhalf = rpx / 2
            painter.setPen(QPen(ring, rpx / scale))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF((dx - px - rhalf - shift_x) / scale,
                                    (dy - px - rhalf - shift_y) / scale,
                                    (dw + 2 * px + rpx) / scale,
                                    (dh + 2 * px + rpx) / scale))
        painter.restore()

    def _paint_ocr_band(self, painter, rect, progress):
        """Светлая полоса, идущая сверху вниз, пока идёт распознавание."""
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        band_h = max(18.0, h * 0.34)
        top = y - band_h + (h + band_h) * progress
        gradient = QLinearGradient(QPointF(0, top), QPointF(0, top + band_h))
        transparent = QColor(255, 255, 255, 0)
        middle = QColor(190, 220, 255, 77)
        gradient.setColorAt(0.0, transparent)
        gradient.setColorAt(0.5, middle)
        gradient.setColorAt(1.0, transparent)
        painter.save()
        painter.setClipRect(rect)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRect(QRectF(x, top, w, band_h))
        painter.restore()

    def _hold_ocr_frame(self, rect):
        """Рамка остаётся на время распознавания: по ней идёт скан-полоса."""
        self._ocr_hold_gen += 1
        self._flush_ocr_pending()  # результат прошлого захода уже готов
        self._ocr_hold = tuple(rect)
        self._ocr_hold_started = time.monotonic()
        if theme.OCR_SCAN_BAND:
            self._ocr_band_timer.start()
        self.update()

    def _finish_ocr_hold(self, pending=None):
        """Результат пришёл: рамка гаснет, когда скан-полоса добежит до конца.

        Ждём конца текущего прохода полосы, а не «минимального времени»:
        иначе рамка пропадает на середине, и сканирование выглядит оборванным.
        Тост по результату показывается в тот же момент — вместе с рамкой.
        """
        if pending is not None:
            self._ocr_pending = pending
        if self._ocr_hold is None:
            self._flush_ocr_pending()
            return
        target = (theme.OCR_BAND_PERIOD if theme.OCR_SCAN_BAND
                  else theme.OCR_HOLD_MS / 1000)
        elapsed = time.monotonic() - self._ocr_hold_started
        phase = elapsed % target
        # полоса только что закончила проход (не начало сканирования) — ждать
        # нечего; иначе ждём, пока она добежит до низа
        remaining = 0.0 if (elapsed >= target and phase < 0.001) else target - phase
        gen = self._ocr_hold_gen
        if remaining > 0:
            QTimer.singleShot(int(remaining * 1000),
                              lambda: self._clear_ocr_hold(gen))
        else:
            self._clear_ocr_hold(gen)

    def _flush_ocr_pending(self):
        """Показать отложенный тост по результату распознавания."""
        pending, self._ocr_pending = self._ocr_pending, None
        if pending is not None:
            pending()

    def _clear_ocr_hold(self, gen=None):
        """Убрать рамку распознавания (gen защищает от устаревшего таймера)."""
        if gen is not None and gen != self._ocr_hold_gen:
            return
        if self._ocr_hold is not None:
            self._ocr_hold = None
            self._ocr_band_timer.stop()
            self.update()
        self._flush_ocr_pending()

    def _on_ocr_band_tick(self):
        if self._ocr_hold is None:
            self._ocr_band_timer.stop()
            return
        self.update()
