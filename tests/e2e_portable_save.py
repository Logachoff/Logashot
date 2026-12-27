"""Ручной portable E2E для изолированной VM; обычный pytest его не запускает.

Подготовка без живого запуска:
    python tests/e2e_portable_save.py --source-dist dist/LogaShot
Живой сценарий — только отдельным явным действием в тестовом профиле VM:
    python tests/e2e_portable_save.py --source-dist dist/LogaShot --run

Portable-копия, HOME, временные файлы и настройки создаются в новой папке.
Сценарий ничего не удаляет и завершает только сохранённый дочерний Popen.
"""

import argparse
import ctypes
import ctypes.wintypes as wt
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE_DIST = ROOT / "dist" / "LogaShot"

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulonglong)),
    ]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT)]

    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def prepare_workspace(source_dist, workspace=None):
    """Создать новую изолированную структуру; существующую папку не принимать."""
    source_dist = Path(source_dist).resolve()
    source_exe = source_dist / "LogaShot.exe"
    if not source_exe.is_file():
        raise FileNotFoundError(f"не найден portable exe: {source_exe}")

    if workspace is None:
        root = Path(tempfile.mkdtemp(prefix="logashot-e2e-")).resolve()
    else:
        root = Path(workspace).resolve()
        if root.exists():
            raise FileExistsError(f"рабочая папка должна быть новой: {root}")
        root.mkdir(parents=True)

    app_dir = root / "app"
    shutil.copytree(
        source_dist, app_dir,
        ignore=shutil.ignore_patterns("portable", "settings.ini", "__pycache__"),
    )
    home = root / "home"
    shots = home / "Pictures" / "LogaShot"
    shots.mkdir(parents=True)
    (root / "tmp").mkdir()
    (app_dir / "portable").touch()
    (app_dir / "settings.ini").write_text(
        "[General]\n"
        "app/autostart=false\n"
        "app/first_run_done=true\n"
        "hotkey/capture=print screen\n"
        "storage/format=png\n",
        encoding="utf-8",
    )
    return root


def _child_environment(root):
    """Перенаправить домашний и временный профиль дочернего процесса в root."""
    root = Path(root).resolve()
    env = os.environ.copy()
    values = {
        "HOME": root / "home",
        "USERPROFILE": root / "home",
        "APPDATA": root / "home" / "AppData" / "Roaming",
        "LOCALAPPDATA": root / "home" / "AppData" / "Local",
        "TEMP": root / "tmp",
        "TMP": root / "tmp",
    }
    for name, path in values.items():
        path.mkdir(parents=True, exist_ok=True)
        env[name] = str(path)
    return env


def _process_image(process):
    """Фактический exe по сохранённому Windows handle именно этого Popen."""
    if os.name != "nt":
        raise RuntimeError("ручной E2E поддерживает только Windows VM")
    handle = getattr(process, "_handle", None)
    if handle is None:
        raise ValueError("у дочернего процесса нет сохранённого Windows handle")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = ctypes.create_unicode_buffer(32768)
    size = wt.DWORD(len(buffer))
    ok = kernel32.QueryFullProcessImageNameW(
        ctypes.c_void_p(int(handle)), 0, buffer, ctypes.byref(size))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(buffer.value)


def stop_child(process, workspace):
    """Завершить только сохранённый Popen с exe внутри новой рабочей папки."""
    if isinstance(process, int) or not all(
            hasattr(process, name) for name in ("args", "pid", "poll", "terminate", "wait")):
        raise TypeError("нужен сохранённый объект Popen, а не произвольный PID")
    if process.poll() is not None:
        return False

    root = Path(workspace).resolve()
    expected_exe = (root / "app" / "LogaShot.exe").resolve()
    try:
        command_exe = Path(process.args[0]).resolve()
    except (IndexError, TypeError) as exc:
        raise ValueError("не сохранён путь исполняемого файла дочернего процесса") from exc
    if command_exe != expected_exe:
        raise ValueError(f"процесс PID {process.pid} не запущен из временной папки")

    actual_exe = Path(_process_image(process)).resolve()
    if actual_exe != expected_exe:
        raise ValueError(f"процесс PID {process.pid} имеет exe вне временной папки")

    process.terminate()
    try:
        process.wait(timeout=3.0)
    except subprocess.TimeoutExpired:
        if process.poll() is None:
            process.kill()
        process.wait()
    return True


def _send_mouse(flags, x=0, y=0):
    extra = ctypes.c_ulonglong(0)
    mi = MOUSEINPUT(dx=x, dy=y, mouseData=0, dwFlags=flags, time=0,
                    dwExtraInfo=ctypes.pointer(extra))
    inp = INPUT(type=0, mi=mi)
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))


def _to_absolute(px, py, width, height):
    return int(px * 65535 / (width - 1)), int(py * 65535 / (height - 1))


def _drag(x1, y1, x2, y2, steps=20):
    width = ctypes.windll.user32.GetSystemMetrics(0)
    height = ctypes.windll.user32.GetSystemMetrics(1)
    ax1, ay1 = _to_absolute(x1, y1, width, height)
    ax2, ay2 = _to_absolute(x2, y2, width, height)
    _send_mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, ax1, ay1)
    time.sleep(0.05)
    _send_mouse(MOUSEEVENTF_LEFTDOWN | MOUSEEVENTF_ABSOLUTE, ax1, ay1)
    for index in range(1, steps + 1):
        ax = ax1 + (ax2 - ax1) * index // steps
        ay = ay1 + (ay2 - ay1) * index // steps
        _send_mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, ax, ay)
        time.sleep(0.01)
    _send_mouse(MOUSEEVENTF_LEFTUP | MOUSEEVENTF_ABSOLUTE, ax2, ay2)


def _exercise(root):
    """Живой ввод вызывается только после явного --run в изолированной VM."""
    import keyboard

    keyboard.send("print screen")
    time.sleep(1.5)
    width = ctypes.windll.user32.GetSystemMetrics(0)
    height = ctypes.windll.user32.GetSystemMetrics(1)
    _drag(int(width * 0.30), int(height * 0.30),
          int(width * 0.65), int(height * 0.60))
    time.sleep(0.5)
    keyboard.send("enter")
    time.sleep(2.0)

    files = sorted((Path(root) / "home" / "Pictures" / "LogaShot").glob("*.png"))
    if not files:
        raise RuntimeError("не найден сохранённый скриншот во временной папке")
    if not (Path(root) / "app" / "settings.ini").is_file():
        raise RuntimeError("не найден portable settings.ini во временной папке")
    print(f"файл сохранён: {files[-1]}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dist", default=str(DEFAULT_SOURCE_DIST))
    parser.add_argument("--workspace", help="новая папка; без аргумента — tempfile")
    parser.add_argument("--run", action="store_true", help="живой ввод, только в VM")
    args = parser.parse_args(argv)

    root = prepare_workspace(args.source_dist, args.workspace)
    print(f"изолированная папка: {root}")
    if not args.run:
        print("подготовка завершена без запуска LogaShot; для VM добавьте --run")
        return 0

    exe = root / "app" / "LogaShot.exe"
    process = subprocess.Popen([str(exe), "--background"], cwd=exe.parent,
                               env=_child_environment(root))
    try:
        time.sleep(3.0)
        _exercise(root)
    finally:
        stop_child(process, root)
    print("OK: portable exe сохранил файл и настройки только во временной папке")
    return 0


if __name__ == "__main__":
    sys.exit(main())
