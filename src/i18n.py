"""Выбор языка интерфейса и загрузка переводов (список доработок, v0.5.0).

Два слоя:
- `resolve` — чистое ядро: какой язык включить по настройке и списку
  языков системы (без Qt, под P0-тесты);
- `install` / `qm_dir` — поиск скомпилированных `.qm` и установка
  QTranslator'а в приложение.

Перевод применяется при запуске (решение 29.11): смена языка в
настройках только пишет ключ, интерфейс переключается после перезапуска —
динамического retranslate всех окон в этом пакете нет.

Русский — эталон строк: исходники в коде на русском, `logashot_ru.qm`
содержит переводы-тождества (нужен, чтобы ru-ветка шла тем же путём, что
и en, и чтобы проверяющий видел эталон в.ts).
"""

import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLocale, QTranslator

LANG_SYSTEM = "system"  # «как в системе» — дефолт
LANG_RU = "ru"
LANG_EN = "en"
CHOICES = (LANG_SYSTEM, LANG_RU, LANG_EN)
FALLBACK = LANG_EN  # система не русская и не английская — английский
QM_PREFIX = "logashot_"  # logashot_ru.qm / logashot_en.qm

_translators = []  # ссылки: QTranslator живёт, пока живёт приложение


def resolve(setting, ui_languages):
    """Язык интерфейса: явный выбор из настроек или первый язык системы.

    Правило : «Как в системе» смотрит на ПЕРВЫЙ uiLanguage —
    начинается с «ru» → русский, иначе английский (этап 1 — ru+en).
    """
    if setting in (LANG_RU, LANG_EN):
        return setting
    if ui_languages:
        first = (ui_languages[0] or "").strip().lower()
        if first.startswith(LANG_RU):
            return LANG_RU
    return FALLBACK


def system_languages():
    """Список языков интерфейса ОС (первый — предпочтительный)."""
    return QLocale.system().uiLanguages()


def qm_dir():
    """Папка с.qm: рядом с exe в сборке, в корне проекта при разработке."""
    if getattr(sys, "frozen", False):
        # PyInstaller onedir: exe на уровень выше _internal/ (как assets)
        return Path(sys.executable).resolve().parent / "_internal" / "i18n"
    return Path(__file__).resolve().parent.parent / "i18n"


def qm_path(language):
    return qm_dir() / f"{QM_PREFIX}{language}.qm"


def install(setting=None):
    """Поставить переводчик под выбранный язык; вернуть код языка.

    Вызывается в `main.py` сразу после создания QApplication и ДО любых
    окон: строки в момент создания виджетов уже должны быть переведены.
    """
    app = QCoreApplication.instance()
    if app is None:
        raise RuntimeError("i18n.install вызван до создания QApplication")
    language = resolve(_stored_setting() if setting is None else setting,
                       system_languages())
    for translator in _translators:
        app.removeTranslator(translator)
    _translators.clear()
    translator = QTranslator(app)
    path = qm_path(language)
    if path.exists() and translator.load(str(path)):
        app.installTranslator(translator)
        _translators.append(translator)  # без ссылки Qt соберёт объект
    return language


def current_language():
    """Язык, реально включённый сейчас (для тестов и отчёта)."""
    return resolve(_stored_setting(), system_languages())


def _stored_setting():
    import settings  # локально: settings не тянет i18n на импорте

    return settings.language()
