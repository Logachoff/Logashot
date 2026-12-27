""". Первый снимок за три шага. Фирменную подпись кнопки сохраняем."""

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import hotkey
import icons
import settings
import theme

_CARD_W = 370  # ширина карточки (мок)
_RADIUS = 12
# Тексты окна — функции: строки переводятся в момент показа (модульный
# литерал вычислился бы до установки переводчика, v0.5).
def headline():
    return QCoreApplication.translate("firstrun", "Первый снимок")


def subtitle():
    return QCoreApplication.translate(
        "firstrun", "Эта подсказка появится один раз.")


def items():
    """Первый шаг показывает оба способа запуска, включая настроенные клавиши."""
    return (
        (QCoreApplication.translate("firstrun", "Запуск"),
         QCoreApplication.translate(
             "firstrun", "Нажмите {combo} или щёлкните значок LogaShot возле часов. "
                         "Скрытые значки — под стрелкой вверх.").format(
             combo=hotkey.combo_label(settings.capture_hotkey()))),
        (QCoreApplication.translate("firstrun", "Область"),
         QCoreApplication.translate(
             "firstrun", "Щёлкните по окну или выделите область мышью.")),
        (QCoreApplication.translate("firstrun", "Результат"),
         QCoreApplication.translate(
             "firstrun", "Нажмите «Копировать» для вставки в чат "
                         "или «Сохранить как…» для записи в файл.")),
    )


def button_text():
    return QCoreApplication.translate("firstrun", "Логика понятна )")


class FirstRunWindow(QWidget):
    """Карточка-онбординг: заголовок, 3 шага, кнопка."""

    def __init__(self, parent=None, tray_icon=None):
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(headline())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 24)
        layout.setSpacing(0)

        heading = QHBoxLayout()
        heading.setSpacing(10)
        if tray_icon and not tray_icon.isNull():
            picture = QLabel(self)
            picture.setPixmap(icons.pixmap("brand", theme.BG, 26, self.devicePixelRatioF()))
            heading.addWidget(picture)
        brand = QLabel("LogaShot", self)
        brand.setStyleSheet(f"color: {theme.BG}; font-size: 17px; font-weight: 700;")
        heading.addWidget(brand, 1)
        layout.addLayout(heading)
        headline_label = QLabel(headline(), self)
        headline_label.setStyleSheet(
            f"color: {theme.BG}; font-size: 20px; font-weight: 700; padding-top: 12px;")
        layout.addWidget(headline_label)
        subtitle_label = QLabel(subtitle(), self)
        subtitle_label.setStyleSheet(
            f"color: {theme.LINE}; font-size: 12px; padding: 4px 0 14px;")
        layout.addWidget(subtitle_label)

        rows = items()
        for i, (key, text) in enumerate(rows):
            row = QHBoxLayout()
            row.setSpacing(10)
            badge = QLabel(key, self)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(
                f"background: {theme.INK}; color: {theme.BG};"
                f" border-radius: 7px; padding: 3px 8px;"
                f" font-size: 11px; font-weight: 700;")
            badge.setFixedSize(78, 26)
            row.addWidget(badge)
            label = QLabel(text, self)
            label.setWordWrap(True)
            label.setStyleSheet(
                f"color: {theme.BG}; font-size: 13px;")
            row.addWidget(label, 1)
            layout.addLayout(row)
            if i < len(rows) - 1:
                layout.addSpacing(14)

        layout.addSpacing(20)
        button = QPushButton(button_text(), self)
        button.setFixedHeight(40)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        hover = QColor(theme.ACCENT).darker(115).name()  # hover мока
        button.setStyleSheet(
            f"QPushButton {{ background: {theme.ACCENT}; color: #fff;"
            f" border: none; border-radius: 11px; padding: 11px;"
            f" font-size: 14px; font-weight: 700; }}"
            f"QPushButton:hover {{ background: {hover}; }}"
            f"QPushButton:pressed {{ background: {hover}; }}")
        button.clicked.connect(self.close)
        layout.addWidget(button)
        self.setFixedWidth(_CARD_W)
        self.ensurePolished()
        self.setFixedHeight(layout.totalHeightForWidth(_CARD_W))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()  # крестика нет (мок): закрытие кнопкой или Esc
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shadow = QColor(theme.NAVY)
        shadow.setAlpha(102)  # rgba(11,17,32,.4) из мока
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow)
        painter.drawRoundedRect(2, 8, self.width() - 4, self.height() - 12,
                                _RADIUS, _RADIUS)
        painter.setBrush(QColor(theme.NAVY))
        painter.drawRoundedRect(0, 0, self.width(), self.height() - 8,
                                _RADIUS, _RADIUS)
        painter.end()


def show_first_run(tray_icon=None) -> FirstRunWindow | None:
    """Показать окно первого запуска, если ещё не показывали; иначе None."""
    if settings.first_run_done():
        return None
    settings.mark_first_run_done()
    win = FirstRunWindow(tray_icon=tray_icon)
    # по центру экрана с курсором — там, куда пользователь смотрит
    from PySide6.QtGui import QCursor, QGuiApplication
    screen = (QGuiApplication.screenAt(QCursor.pos())
              or QGuiApplication.primaryScreen())
    sg = screen.availableGeometry()
    win.move(sg.x() + (sg.width() - win.width()) // 2,
             sg.y() + (sg.height() - win.height()) // 2)
    win.show()
    return win
