"""Single-instance через именованный мьютекс Windows.

Для повторного ручного запуска используем локальное событие Windows.
"""

import ctypes
import ctypes.wintypes as wt
import time

import pywintypes
import win32event
from PySide6.QtCore import QThread, Signal

ERROR_ALREADY_EXISTS = 183


def acquire_mutex(name: str):
    """Создать/открыть именованный мьютекс. Вернуть хэндл или None, если
    мьютекс уже захвачен другим процессом."""
    CreateMutexW = ctypes.windll.kernel32.CreateMutexW
    CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
    CreateMutexW.restype = wt.HANDLE

    handle = CreateMutexW(None, False, name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())

    if ctypes.windll.kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        ctypes.windll.kernel32.CloseHandle(handle)
        return None
    return handle


def release_mutex(handle):
    """Закрыть хэндл мьютекса."""
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)


class CaptureRequests(QThread):
    """Ожидание без опроса. GUI получает сигнал в своём потоке."""

    requested = Signal()

    def __init__(self, event):
        super().__init__()
        self._event = event
        self._stop = win32event.CreateEvent(None, True, False, None)

    def run(self):
        handles = (self._stop, self._event)
        while win32event.WaitForMultipleObjects(handles, False, win32event.INFINITE) == 1:
            self.requested.emit()

    def stop(self):
        win32event.SetEvent(self._stop)
        self.wait()
        self._stop.Close()


class SingleInstanceGuard:
    """Контекстный менеджер: захватывает мьютекс на время жизни объекта."""

    MUTEX_NAME = "Local\\Logachoff_LogaShot_SingleInstance_v0_1"

    def __init__(self, name: str | None = None):
        self.name = name or self.MUTEX_NAME
        self._handle = None
        self.capture_event = None

    def __enter__(self):
        self._handle = acquire_mutex(self.name)
        if self._handle:
            try:
                # Сигнал сохраняется до запуска цикла Qt. Повторные запросы
                # до обработки объединяются в один (auto-reset).
                self.capture_event = win32event.CreateEvent(None, False, False, self.name + "_Capture")
            except pywintypes.error:
                release_mutex(self._handle)
                raise
        return self

    def request_capture(self):
        """Сигнал только экземпляру в текущей сессии, без передачи данных."""
        for attempt in range(11):
            try:
                event = win32event.OpenEvent(
                    win32event.EVENT_MODIFY_STATE, False, self.name + "_Capture")
            except pywintypes.error as exc:
                # Второй запуск мог застать создание события сразу после мьютекса.
                if exc.winerror != 2 or attempt == 10:
                    return False
                time.sleep(0.025)
                continue
            try:
                win32event.SetEvent(event)
                return True
            finally:
                event.Close()

    def __exit__(self, exc_type, exc, tb):
        if self.capture_event is not None:
            self.capture_event.Close()
        release_mutex(self._handle)
        return False

    @property
    def is_another_running(self) -> bool:
        return self._handle is None
