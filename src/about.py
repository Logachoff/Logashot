"""Диалог «О программе» (план 27.10): минимум по традиции.

Монограмма L из бренд-пакета (icons.py — единственный источник графики),
название, версия из version.py, автор и кликабельная ссылка на сайт.
Фон — тёмный NAVY, как у пин-окна; только токены темы, новых цветов нет.
Закрытие — крестик или Esc. Открывается пунктом меню трея «О программе»;
ЛКМ по иконке трея остаётся захватом (решение 16.10).

«Проверить обновления» (0.4.0) — сеть только по этому клику: кнопка
дизейблится на время запроса, результат появляется строкой в карточке,
отдельных диалогов нет. Последний результат живёт в настройках (
список доработок): карточка показывает его при открытии, пока не случится
новая проверка.
"""

from datetime import datetime

from PySide6.QtCore import QCoreApplication, QRectF, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QCursor,
    QDesktopServices,
    QGuiApplication,
    QIcon,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import icons
import settings
import theme
import updates
import version

SITE_URL = "https://logachoff.ru/"  # подтверждён 27.10
LICENSE_URL = "https://github.com/Logachoff/Logashot/blob/main/LICENSE"
AUTHOR = "Сергей Логачев"
TITLE = "LogaShot"

# Подписи карточки — функции, а не константы: строки переводятся в момент
# показа (модульный литерал вычислился бы до установки переводчика, v0.5).
def check_text():
    return QCoreApplication.translate("about", "Проверить обновления")


def busy_text():
    return QCoreApplication.translate("about", "Проверяю…")


def moment_text(moment):
    """Метка времени для строки проверки: 01.12.2026 16:00."""
    return moment.strftime("%d.%m.%Y %H:%M")


def last_check_text(state, found, moment):
    """Строка последней проверки обновлений для карточки.

    Форматы по, с реальными значениями: состояние + версия сервера + время.
    Один рендер на два случая — сразу после проверки и при открытии карточки:
    иначе один и тот же факт выглядел бы двумя разными фразами.
    """
    when = moment_text(moment)
    if state == updates.NEWER:
        return QCoreApplication.translate(
            "about", "Доступна v{version} · проверено {moment}").format(
                version=found, moment=when)
    if state == updates.ACTUAL:
        return QCoreApplication.translate(
            "about",
            "Проверено {moment} · на GitHub: v{version} · у вас актуальная",
        ).format(version=found, moment=when)
    return QCoreApplication.translate(
        "about", "Проверка не удалась · {moment}").format(moment=when)


def download_text():
    return QCoreApplication.translate("about", "Скачать")


def open_source_text():
    return QCoreApplication.translate("about", "Открытое ПО")


def license_text():
    return QCoreApplication.translate("about", "лицензия MIT")


def license_hint():
    return QCoreApplication.translate("about", "Открыть текст лицензии")

_FLAT_BUTTON = (
    "QPushButton {{ border: none; background: transparent; color: {color};"
    " font-size: {size}px; padding: 6px 8px; }}"
    "QPushButton:hover {{ background: rgba(255, 255, 255, 18);"
    " border-radius: 6px; }}"
    "QPushButton:disabled {{ color: {muted}; }}"
)


class AboutDialog(QWidget):
    """Компактная карточка: монограмма, название, версия, автор, сайт."""

    _WIDTH = 300
    _RADIUS = 12

    def __init__(self, parent=None):
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # тултип крестика: Qt показывает подсказки только активному окну, а
        # диалог открывается поверх оверлея и активацию забирает сам
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        self.setWindowTitle(QCoreApplication.translate("about", "О программе"))
        self.setFixedWidth(self._WIDTH)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 12, 24, 22)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addStretch(1)
        self.close_button = QPushButton(self)
        # крестик — своя SVG-иконка (без хардкода цвета), 14 px как у шапки
        self.close_button.setIcon(
            QIcon(icons.pixmap("cancel", theme.GRAY, 14,
                               self.devicePixelRatioF())))
        self.close_button.setFixedSize(24, 24)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setToolTip(QCoreApplication.translate("about", "Закрыть"))
        self.close_button.setStyleSheet(
            "QPushButton { border: none; background: transparent;"
            " border-radius: 6px; }"
            "QPushButton:hover { background: rgba(255, 255, 255, 18); }")
        self.close_button.clicked.connect(self.close)
        top.addWidget(self.close_button)
        layout.addLayout(top)

        logo = QLabel(self)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(icons.pixmap("brand", theme.BG, 56,
                                    self.devicePixelRatioF()))
        layout.addWidget(logo)

        name = QLabel(TITLE, self)
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name.setStyleSheet(
            f"color: {theme.BG}; font-size: 17px; font-weight: 800;"
            f" padding-top: 10px;")
        layout.addWidget(name)

        release = QLabel(QCoreApplication.translate(
            "about", "версия {version}").format(version=version.VERSION), self)
        release.setAlignment(Qt.AlignmentFlag.AlignCenter)
        release.setStyleSheet(
            f"color: {theme.GRAY}; font-size: 12px; padding-top: 3px;")
        self.release_label = release
        layout.addWidget(release)

        author = QLabel(QCoreApplication.translate(
            "about", "Автор: {author}").format(author=AUTHOR), self)
        author.setAlignment(Qt.AlignmentFlag.AlignCenter)
        author.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 12px; padding-top: 14px;")
        layout.addWidget(author)

        self.link = QLabel(
            f'<a href="{SITE_URL}" style="color: {theme.ACCENT};'
            f' text-decoration: none;">logachoff.ru</a>', self)
        self.link.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.link.setTextFormat(Qt.TextFormat.RichText)
        self.link.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.link.setStyleSheet("font-size: 13px; padding-top: 6px;")
        self.link.linkActivated.connect(self._open_site)
        layout.addWidget(self.link)

        # лицензия — одна строка: «Открытое ПО · лицензия MIT», ссылка ведёт
        # на полный текст в публичном репозитории (список доработок)
        license_row = QHBoxLayout()
        license_row.setContentsMargins(0, 4, 0, 0)
        license_row.setSpacing(4)
        license_row.addStretch(1)
        self.license_label = QLabel(open_source_text(), self)
        self.license_label.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 12px;")
        license_row.addWidget(self.license_label)
        separator = QLabel("·", self)
        separator.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        license_row.addWidget(separator)
        self.license_link = QLabel(
            f'<a href="{LICENSE_URL}" style="color: {theme.ACCENT};'
            f' text-decoration: none;">{license_text()}</a>', self)
        self.license_link.setTextFormat(Qt.TextFormat.RichText)
        self.license_link.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.license_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.license_link.setToolTip(license_hint())
        self.license_link.setStyleSheet("font-size: 12px;")
        self.license_link.linkActivated.connect(self._open_license)
        license_row.addWidget(self.license_link)
        license_row.addStretch(1)
        layout.addLayout(license_row)

        self.check_button = QPushButton(check_text(), self)
        self.check_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_button.setStyleSheet(_FLAT_BUTTON.format(
            color=theme.ACCENT, size=13, muted=theme.MUTED))
        self.check_button.clicked.connect(self._check_updates)
        layout.addWidget(self.check_button)

        # результат — строкой в карточке: версия и «Скачать» или одна фраза
        self.result_row = QWidget(self)
        column = QVBoxLayout(self.result_row)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        self.result_label = QLabel("", self.result_row)
        self.result_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_label.setWordWrap(True)
        self.result_label.setTextFormat(Qt.TextFormat.RichText)
        self.result_label.setStyleSheet(
            f"color: {theme.GRAY}; font-size: 12px; padding-top: 4px;")
        column.addWidget(self.result_label)
        self.download_button = QPushButton(download_text(), self.result_row)
        self.download_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_button.setStyleSheet(_FLAT_BUTTON.format(
            color=theme.ACCENT, size=12, muted=theme.MUTED))
        self.download_button.clicked.connect(self._open_download)
        self.download_button.hide()
        column.addWidget(self.download_button,
                         0, Qt.AlignmentFlag.AlignHCenter)
        self.result_row.hide()
        layout.addWidget(self.result_row)

        self.checker = updates.UpdateChecker(self)
        self.checker.finished.connect(self._show_result)
        self.show_last_check()  # результат прошлой проверки, если он есть

    def _open_site(self, _link=None):
        """Ссылка в диалоге: открываем сайт в системном браузере."""
        QDesktopServices.openUrl(QUrl(SITE_URL))

    def _open_license(self, _link=None):
        """Строка лицензии: полный текст LICENSE в системном браузере."""
        QDesktopServices.openUrl(QUrl(LICENSE_URL))

    def _check_updates(self):
        """Кнопка: один запрос за раз, повторный клик во время него — no-op."""
        if self.checker.busy:
            return
        self.result_label.clear()
        self.result_row.hide()
        self.check_button.setEnabled(False)
        self.check_button.setText(busy_text())
        self.checker.start()

    def _show_result(self, state, found):
        """Ответ проверки: кнопка назад, строка — тем же форматом, что при
        открытии карточки (запись в настройки уже сделал UpdateChecker)."""
        self.check_button.setEnabled(True)
        self.check_button.setText(check_text())
        self._render(state, found, datetime.now())

    def _render(self, state, found, moment):
        """Строка результата в карточке; «Скачать» — только когда есть новее."""
        self.result_label.setText(last_check_text(state, found, moment))
        newer = state == updates.NEWER
        self.result_label.setStyleSheet(
            f"color: {theme.BG if newer else theme.GRAY};"
            f" font-size: 12px; padding-top: 4px;")
        self.download_button.setVisible(newer)
        self.result_row.show()
        self.adjustSize()  # карточка выросла на строку результата

    def show_last_check(self):
        """Показать последнюю проверку из настроек.

        Проверок ещё не было (или запись битая) — строки нет.
        """
        stored = settings.last_update_check()
        if stored is None:
            self.result_row.hide()
            return
        self._render(*stored)

    def _open_download(self):
        """«Скачать»: страница последнего релиза в системном браузере."""
        QDesktopServices.openUrl(QUrl(updates.RELEASES_URL))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        """Фон карточки: тёмный NAVY со скруглением и светлой окантовкой.

        У окна с WA_TranslucentBackground stylesheet-фон не рисуется (нет
        системного фона) — карточку рисуем сами, как в окне настроек.
        """
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        border = QColor(theme.LINE)
        border.setAlpha(165)  # как окантовка пин-окна
        painter.setPen(QPen(border, 1))
        painter.setBrush(QColor(theme.NAVY))
        painter.drawRoundedRect(rect, self._RADIUS, self._RADIUS)
        painter.end()


def QIcon_from_theme(dpr):
    """Крестик шапки: своя SVG-иконка на тёмном фоне (без хардкода цвета)."""
    from PySide6.QtGui import QIcon

    return QIcon(icons.pixmap("cancel", theme.GRAY, 14, dpr))


_dialog = None  # один диалог на процесс (как окно настроек)


def show_about():
    """Показать «О программе» по центру экрана с курсором."""
    global _dialog
    if _dialog is None:
        _dialog = AboutDialog()
    _dialog.show_last_check()  # строку могла перезаписать проверка из трея
    _dialog.adjustSize()

    screen = (QGuiApplication.screenAt(QCursor.pos())
              or QGuiApplication.primaryScreen())
    sg = screen.availableGeometry()
    _dialog.move(sg.x() + (sg.width() - _dialog.width()) // 2,
                 sg.y() + (sg.height() - _dialog.height()) // 2)
    _dialog.show()
    _dialog.raise_()
    return _dialog
