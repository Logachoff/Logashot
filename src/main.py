"""Точка входа LogaShot v0.1: single-instance + трей + глобальный PrtScr +
оверлей захвата + пин-окна."""

import ctypes
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

import autostart
import hotkey as hotkey_mod
import i18n
import quiet as quiet_mod
import settings
import toast as toast_mod
from about import show_about
from firstrun import show_first_run
from overlay import CaptureOverlay
from pin import PinWindow
from single_instance import CaptureRequests, SingleInstanceGuard
from tray import TrayIcon, open_settings_window


def _set_dpi_awareness():
    """Per-Monitor V2: захват идёт в физических пикселях, текст не "плывёт"
    при масштабе Windows > 100% (баг 1 dogfooding)."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass  # fail-soft: старая Windows или ошибка API


def _assets_dir() -> Path:
    if getattr(sys, "frozen", False):
        # PyInstaller onedir: исполняемый файл на уровень выше _internal/
        return Path(sys.executable).resolve().parent / "_internal" / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


def _icon_path() -> Path:
    """Иконка приложения: exe, ярлык, установщик (брендовая, без правок)."""
    return _assets_dir() / "LogaShot.ico"


def _tray_icon_path() -> Path:
    """Иконка трея: увеличенный глиф (Б2.5), отдельный файл."""
    return _assets_dir() / "LogaShot_tray.ico"


def _load_icon(path: Path | None = None) -> QIcon | None:
    path = path or _icon_path()
    if not path.exists():
        print(f"Ошибка: не найдена иконка {path}", file=sys.stderr)
        return None
    icon = QIcon(str(path))
    if icon.isNull():
        print(f"Ошибка: не удалось загрузить иконку {path}", file=sys.stderr)
        return None
    return icon


def _load_tray_icon() -> QIcon | None:
    """Трей — увеличенный глиф; нет файла — обычная иконка приложения."""
    return _load_icon(_tray_icon_path()) or _load_icon()


def _show_already_running_toast():
    """Совместимость со старой запущенной версией без события захвата."""
    app = QApplication(sys.argv)
    i18n.install()  # язык интерфейса — до любых окон (список доработок)
    icon = _load_tray_icon()
    if icon is None or not QSystemTrayIcon.isSystemTrayAvailable():
        return

    tray = QSystemTrayIcon(icon)
    tray.setToolTip("LogaShot")
    tray.show()
    tray.showMessage(
        "LogaShot",
        QCoreApplication.translate("main", "LogaShot уже работает — иконка в трее"),
        QSystemTrayIcon.MessageIcon.Information,
        2600,
    )

    t0 = time.perf_counter()
    while time.perf_counter() - t0 < 2.8:
        app.processEvents()
        time.sleep(0.02)


def _log_startup(elapsed_sec: float, tray_ok: int, reason: str = ""):
    """Для релизных метрик: логируем время старта и состояние трея.

    Пишем только в собранном exe (sys.frozen). Файл в %TEMP% — не требует
    прав и не отличает portable/installed.
    """
    if not getattr(sys, "frozen", False):
        return
    log_dir = Path(os.environ.get("TEMP", "."))
    reason = reason.replace("\t", " ").replace("\n", " ")
    try:
        with open(log_dir / "LogaShot_startup.log", "a", encoding="utf-8") as f:
            f.write(f"{elapsed_sec:.3f}\ttray={tray_ok}\t{reason}\n")
    except OSError:
        pass


def _tray_status(tray: TrayIcon) -> tuple[int, str]:
    """Проверка, что иконка реально отображается в трее (для smoke)."""
    if not tray.isVisible():
        return 0, "tray not visible"
    geom = tray.geometry()
    if not geom.isValid() or geom.width() <= 0 or geom.height() <= 0:
        return 0, "tray geometry empty"
    pm = tray.icon().pixmap(32)
    if pm.isNull():
        return 0, "tray icon pixmap null"
    return 1, "ok"


def _launch_toast_text():
    """Тост о запуске : сочетание — актуальное из настроек.

    Подпись сочетания берём тем же `hotkey.combo_label`, что и окно
    настроек, поэтому после смены сочетания тост покажет новое.
    """
    combo = hotkey_mod.combo_label(settings.capture_hotkey())
    return QCoreApplication.translate(
        "main", "LogaShot запущен · живёт в трее · {combo} — снять скриншот"
    ).format(combo=combo)


def _announce_startup(first_run_window, tray_anchor):
    """Тост «LogaShot запущен» на каждом старте, кроме старта с онбордингом.

     старты после первого раньше были полностью молчаливыми — по тосту
    видно, что приложение действительно запустилось. Автозапуск с Windows,
    portable и installed ведут себя одинаково: ветки по способу старта нет.
    Если в этом старте показан онбординг (он и так объясняет, что дальше) —
    тост не нужен, поэтому None.
    """
    if first_run_window is not None:
        return None
    return toast_mod.show_launch(_launch_toast_text(), tray_anchor)


def _sync_autostart():
    """Привести ключ автозагрузки Windows к настройке (список доработок).

    Вызывается на каждом старте — это закрывает сразу три случая: первый
    запуск после установки (ключа ещё нет), миграцию машин, где онбординг
    пройден раньше, и переезд portable-папки (путь в ключе обновится сам).
    Ошибку реестра не маскируем, но и не роняем приложение ради автозагрузки.
    """
    enabled = settings.autostart_enabled()
    try:
        return autostart.sync(enabled)
    except OSError as exc:
        print(f"Ошибка: не удалось изменить автозагрузку — {exc}", file=sys.stderr)
        return None


def _start_capture(overlay, notify):
    """Обычный захват: сбой источника не показывает пустой оверлей."""
    if overlay.isVisible() and not getattr(overlay, "_restored_from_pin", False):
        return
    try:
        overlay.start()
    except OSError as exc:
        print(f"Ошибка: скриншот не создан — {exc}", file=sys.stderr)
        notify(QCoreApplication.translate(
            "main", "Скриншот не создан — попробуйте ещё раз"))


def _run_quiet_capture(overlay, notify, capture=None):
    """Тихий скриншот всех экранов по хоткею или из меню трея.

    Активный оверлей — модальный режим: тихий захват игнорируется. Ошибку
    записи не маскируем (Fail Fast): тост-ошибка по гайду «факт + выход»,
    файлы, которые успели записаться, остаются. Тост один на весь захват.
    """
    if overlay.isVisible():
        return None
    try:
        paths = (capture or quiet_mod.capture)()
    except OSError as exc:
        print(f"Ошибка: тихий захват не сохранился — {exc}", file=sys.stderr)
        notify(quiet_mod.fail_text())
        return None
    notify(quiet_mod.toast_text(len(paths)))
    return paths


def _listen_for_capture(handle, callback):
    notifier = CaptureRequests(handle)
    notifier.requested.connect(callback, Qt.ConnectionType.QueuedConnection)
    notifier.start()
    return notifier


def _run_app(capture=False, capture_event=None):
    t0 = time.perf_counter()
    app = QApplication(sys.argv)
    i18n.install()  # язык интерфейса — до создания любых окон (список доработок)
    app.setQuitOnLastWindowClosed(False)  # живём в трее, окон по умолчанию нет

    _sync_autostart()  # до появления трея: ключ Run уже соответствует настройке

    icon = _load_icon()
    if icon is None:
        return 1
    app.setWindowIcon(icon)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("Ошибка: системный трей недоступен", file=sys.stderr)
        return 1

    overlay = CaptureOverlay()
    pin_windows = []  # живые пин-окна (реестр, чтобы GC не собрал)
    first_run_windows = []  # окно первого запуска — тоже держим ссылку
    prepared_pins = []  # окна, собранные во время fade оверлея (см. prepare_pin)

    startup_toasts = []

    def hide_intro():
        visible = False
        for win in first_run_windows + startup_toasts:
            if win.isVisible():
                win.hide()
                visible = True
        return visible

    def start_capture():
        if hide_intro():
            # Даём DWM убрать карточку из кадра до запроса снимка.
            QTimer.singleShot(60, start_capture)
            return
        _start_capture(overlay, notify_quiet)

    def manual_capture():
        # Не перезаписываем даже захват, в который только что вернулись из пина.
        if not overlay.isVisible():
            start_capture()

    def _forget_pin(win):
        if win in pin_windows:
            pin_windows.remove(win)
        if win in prepared_pins:
            prepared_pins.remove(win)

    def prepare_pin():
        # «Пин» нажат: оверлей ещё гаснет (180 мс) — окно собираем в это время,
        # чтобы сборка не добавлялась к переходу. Показывает open_pin.
        if prepared_pins:
            return prepared_pins[0]
        win = PinWindow(overlay)
        pin_windows.append(win)
        prepared_pins.append(win)
        win.destroyed.connect(lambda: _forget_pin(win))
        return win

    def open_pin():
        # оверлей спрятался (сигнал pinned): показываем собранное окно
        # с тем же состоянием — первый кадр сразу за анимацией
        win = prepared_pins.pop() if prepared_pins else prepare_pin()
        win.open()

    def discard_prepared_pin():
        # Отмена до pinned: удалить только ещё не открытое окно; открытые
        # пины уже изъяты из prepared_pins и продолжают жить независимо.
        if not prepared_pins:
            return
        win = prepared_pins.pop()
        if win in pin_windows:
            pin_windows.remove(win)
        win.close()
        win.deleteLater()

    overlay.pin_started.connect(prepare_pin)
    overlay.pinned.connect(open_pin)
    overlay.cancelled.connect(discard_prepared_pin)

    def quit_app():
        hotkey.stop()
        app.quit()

    hotkey = hotkey_mod.get_listener()
    # QueuedConnection явно: колбэк keyboard приходит из чужого потока,
    # показ окна должен идти только из GUI-потока
    hotkey.triggered.connect(start_capture, Qt.ConnectionType.QueuedConnection)
    hotkey.start()

    # трей — отдельная иконка с увеличенным глифом (Б2.5); окна/ярлык/exe —
    # брендовая иконка без изменений (правка 30.10)
    quiet_toasts = []  # живые тосты тихого захвата — ссылку держим мы

    def notify_quiet(text):
        """Один тост на тихий захват у иконки трея, без действий."""
        toast = toast_mod.show_launch(text, tray.geometry(),
                                      duration_ms=quiet_mod.TOAST_MS)
        quiet_toasts.append(toast)
        toast.destroyed.connect(
            lambda: quiet_toasts.remove(toast) if toast in quiet_toasts else None)

    def save_all_screens():
        # та же механика, что хоткей Shift+PrtScr: без оверлея и панели
        if hide_intro():
            QTimer.singleShot(60, save_all_screens)
            return
        _run_quiet_capture(overlay, notify_quiet)

    hotkey.quiet.connect(save_all_screens, Qt.ConnectionType.QueuedConnection)
    tray = TrayIcon(_load_tray_icon() or icon, on_capture=start_capture,
                    on_settings=open_settings_window, on_quit=quit_app,
                    on_about=show_about, on_save_all=save_all_screens)
    tray.show()

    def welcome():
        first_run = show_first_run(_load_tray_icon() or icon)
        if first_run is not None:
            first_run_windows.append(first_run)
        return first_run

    if capture:
        # Первый ручной запуск сразу выполняет запрос. Подсказка появляется
        # один раз после выхода из захвата, не попадая на скриншот.
        if not settings.first_run_done():
            def after_first():
                overlay.cancelled.disconnect(after_first)
                overlay.pinned.disconnect(after_first)
                welcome()

            overlay.cancelled.connect(after_first)
            overlay.pinned.connect(after_first)
        QTimer.singleShot(0, manual_capture)
    else:
        startup_toast = _announce_startup(welcome(), tray.geometry())
        if startup_toast is not None:
            startup_toasts.append(startup_toast)
            startup_toast.destroyed.connect(startup_toasts.clear)

    notifier = (_listen_for_capture(capture_event, manual_capture)
                if capture_event is not None else None)
    tray_ok, reason = _tray_status(tray)
    _log_startup(time.perf_counter() - t0, tray_ok, reason)
    try:
        return app.exec()
    finally:
        if notifier is not None:
            notifier.stop()


def main():
    _set_dpi_awareness()  # до создания QApplication
    capture = autostart.wants_capture(sys.argv[1:])
    with SingleInstanceGuard() as guard:
        if guard.is_another_running:
            if capture and not guard.request_capture():
                _show_already_running_toast()
            return 0
        return _run_app(capture, guard.capture_event)


if __name__ == "__main__":
    sys.exit(main())
