"""Чистое ядро сохранения скриншотов — без Qt, под P0-тесты.

- маска имени файла: LogaShot_ГГГГ-ММ-ДД_чч-мм-сс_счётчик.png;
- счётчик без коллизий: два сохранения в одну секунду не затирают друг друга
  (Ctrl+S после Enter — файл №2 рядом);
- суффикс монитора «_мон<N>» для тихого захвата всех экранов : файлы
  одного захвата различаются только им, счётчик у них общий;
- пресеты масштаба 100/75/50 применяются к сохраняемому файлу.

Папка сохранения — %USERPROFILE%\\Pictures\\LogaShot (создаётся при первом
сохранении). Пользовательской маски имени в v0.1 нет.
"""

import os
from datetime import datetime
from pathlib import Path

SHOTS_SUBDIR = Path("Pictures") / "LogaShot"  # папка сохранения внутри домашней
SCALE_PRESETS = (100, 75, 50)  # пресеты масштаба файла
_COUNTER_W = 3  # ширина счётчика в имени файла (001, 002, …)
MONITOR_SUFFIX = "_мон"  # суффикс монитора в тихом захвате всех экранов
# Форматы файла (список доработок): расширение → имя формата для QImage/QPixmap.save
IMAGE_FORMATS = {"png": "PNG", "jpg": "JPG"}


def ext_for(fmt):
    """Расширение файла для формата: «jpg» → «jpg», всё прочее → «png»."""
    return fmt if fmt in IMAGE_FORMATS else "png"


def writer_for(fmt):
    """Имя формата для QPixmap.save/QImage.save: «jpg» → «JPG», иначе «PNG»."""
    return IMAGE_FORMATS.get(fmt, "PNG")


def open_shots_folder(folder: Path):
    """Открыть папку в проводнике Windows; надёжнее QDesktopServices.openUrl.

    Баг 6 dogfooding: QDesktopServices иногда молча не срабатывает
    (OneDrive-редирект, нестандартный обработчик). os.startfile —
    стандартный Windows-способ, при сбое бросает ошибку.
    """
    folder.mkdir(parents=True, exist_ok=True)
    if not folder.exists():
        raise OSError(f"папка не существует: {folder}")
    try:
        os.startfile(str(folder))
    except OSError as exc:
        raise OSError(f"не удалось открыть папку {folder}: {exc}") from exc


def open_shot_file(path):
    """Открыть файл скриншота в программе просмотра по умолчанию.

    Тот же механизм, что у open_shots_folder (os.startfile). Отсутствие файла
    и сбой просмотрщика — OSError: вызывающий показывает тост, захват живёт.
    """
    path = Path(path)
    if not path.is_file():
        raise OSError(f"файл не найден: {path}")
    try:
        os.startfile(str(path))
    except OSError as exc:
        raise OSError(f"не удалось открыть файл {path}: {exc}") from exc


def shot_dir(home: Path) -> Path:
    """Папка сохранения: <домашняя>/Pictures/LogaShot."""
    return home / SHOTS_SUBDIR


def stem_for(moment: datetime) -> str:
    """Основа имени без счётчика: LogaShot_2026-10-16_15-03-07."""
    return moment.strftime("LogaShot_%Y-%m-%d_%H-%M-%S")


def file_name(moment: datetime, counter: int, monitor: int | None = None,
              ext: str = "png") -> str:
    """Имя файла по маске: основа + счётчик с ведущими нулями + расширение.

    monitor (1..N) добавляет перед расширением суффикс «_мон<N>» — так
    тихий захват всех экранов даёт по файлу на монитор.
    ext — расширение/формат файла : png по умолчанию, jpg по настройке.
    """
    if counter < 1:
        raise ValueError(f"счётчик начинается с 1, получено {counter}")
    if ext not in IMAGE_FORMATS:
        raise ValueError(f"неизвестный формат файла: {ext}")
    name = f"{stem_for(moment)}_{counter:0{_COUNTER_W}d}"
    if monitor is not None:
        name += f"{MONITOR_SUFFIX}{monitor}"
    return f"{name}.{ext}"


def _counter_in(name, prefix):
    """Счётчик из имени по маске (с суффиксом монитора или без); None — чужое.

    Расширения считаем оба, png и jpg: иначе jpg-файл не занимает номер и
    png с тем же номером в ту же секунду затирает его.
    """
    if not name.startswith(prefix):
        return None
    for ext in IMAGE_FORMATS:
        suffix = f".{ext}"
        if name.endswith(suffix):
            number = name[len(prefix):-len(suffix)].split(MONITOR_SUFFIX)[0]
            return int(number) if number.isdigit() else None
    return None


def is_shot_file(name):
    """Наш ли это скриншот: LogaShot_ГГГГ-ММ-ДД_чч-мм-сс_<счётчик>[_монN].png|jpg.

    Чужие файлы в папке сохранения (скопированные картинки, заметки) не
    считаются: кнопка «Открыть файл» открывает только скриншоты LogaShot.
    """
    if not name.startswith("LogaShot_"):
        return False
    body = None
    for ext in IMAGE_FORMATS:
        suffix = f".{ext}"
        if name.endswith(suffix):
            body = name[:-len(suffix)]
            break
    if body is None:
        return False
    stamp, _, counter = body.split(MONITOR_SUFFIX)[0].rpartition("_")
    if not counter.isdigit():
        return False
    try:
        datetime.strptime(stamp, "LogaShot_%Y-%m-%d_%H-%M-%S")
    except ValueError:
        return False
    return True


def latest_shot(folder):
    """Последний сохранённый скриншот в папке (по времени записи) или None.

     (вариант Б): кнопка «Открыть файл» открывает последний
    скриншот папки — в том числе снятый в прошлом захвате. Смотрим только
    файлы нашей маски; ошибки доступа к отдельным файлам пропускаем.
    """
    folder = Path(folder)
    if not folder.is_dir():
        return None
    newest = None
    for path in folder.iterdir():
        try:
            if not path.is_file() or not is_shot_file(path.name):
                continue
            key = (path.stat().st_mtime, path.name)
        except OSError:
            continue
        if newest is None or key > newest[0]:
            newest = (key, path)
    return newest[1] if newest else None


def next_counter(names, moment: datetime) -> int:
    """Первый свободный счётчик для этой секунды по списку имён в папке.

    Два сохранения подряд в одну секунду: первое берёт 001, второе видит
    его в папке и берёт 002 — автосохранение не затирается.
    Имена с суффиксом монитора считаются теми же файлами этой секунды:
    второй тихий захват не должен затирать первый.
    """
    prefix = stem_for(moment) + "_"
    used = set()
    for name in names:
        counter = _counter_in(name, prefix)
        if counter is not None:
            used.add(counter)
    counter = 1
    while counter in used:
        counter += 1
    return counter


def scale_size(size, percent: int):
    """Размер (w, h) после пресета масштаба; минимум 1 px, округление half-up."""
    if percent not in SCALE_PRESETS:
        raise ValueError(f"неизвестный пресет масштаба: {percent}")
    w, h = size
    # int(x + 0.5) вместо round: round в Python банковский (50.5 → 50),
    # для размеров кадра привычнее «половина — вверх»
    return max(1, int(w * percent / 100 + 0.5)), max(1, int(h * percent / 100 + 0.5))
