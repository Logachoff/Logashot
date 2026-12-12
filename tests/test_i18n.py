""": i18n — выбор языка (system/ru/en),.ts/.qm, применение перевода.

Проверяем чистым ядром (resolve), настройками (ключ language), артефактами
(оба.ts и.qm) и реальной установкой QTranslator'а: после неё известные
строки интерфейса отдаются переводом.
"""

import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
from PySide6.QtCore import QCoreApplication, QTranslator
from PySide6.QtWidgets import QApplication

import i18n
import settings as s

ROOT = Path(__file__).resolve().parent.parent
I18N_DIR = ROOT / "i18n"
EN_TS = I18N_DIR / "logashot_en.ts"
RU_TS = I18N_DIR / "logashot_ru.ts"

# Критичные строки: панель, трей, тосты, диалоги, онбординг (список из)
CRITICAL = (
    ("panel", "Настройки"),
    ("panel", "Скопировать в буфер — Ctrl+C"),
    ("panel", "Отменить — Esc"),
    ("tray", "Снять скриншот"),
    ("tray", "Выход"),
    ("tray", "Сохранить все экраны"),
    ("canvas", "Скопировано в буфер"),
    ("canvas", "Письмо открыто в почте"),
    ("canvas", "Текст аннотации"),
    ("about", "О программе"),
    ("about", "Проверить обновления"),
    ("about", "Скачать"),
    ("firstrun", "Логика понятна )"),
    ("main", "LogaShot уже работает — иконка в трее"),
    ("ocr", "Текст не распознан"),
    ("quiet", "Сохранено"),
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def portable_dir(tmp_path, app):
    """Портативные настройки в tmp: реальный профиль не трогаем."""
    (tmp_path / "portable").touch()
    old_app_dir = s._app_dir
    s._app_dir = lambda: tmp_path
    s.reset_store()
    yield tmp_path
    s._app_dir = old_app_dir
    s.reset_store()


# --- (1) чистое ядро выбора локали ---

@pytest.mark.parametrize("setting, languages, expected", [
    ("ru", ["en-US"], "ru"),           # явный выбор важнее локали ОС
    ("en", ["ru-RU"], "en"),
    ("system", ["ru-RU"], "ru"),
    ("system", ["ru"], "ru"),
    ("system", ["ru-RU", "en-US"], "ru"),
    ("system", ["en-US"], "en"),
    ("system", ["en-US", "ru-RU"], "en"),   # решает ПЕРВЫЙ язык системы
    ("system", ["de-DE"], "en"),            # не ru — английский (этап 1)
    ("system", [], "en"),                   # пустой список — английский
    ("system", [""], "en"),
])
def test_resolve_language_table(setting, languages, expected):
    assert i18n.resolve(setting, languages) == expected


# --- (2) ключ language в настройках ---

def test_language_setting_default_and_roundtrip(portable_dir):
    assert s.language() == "system"  # дефолт — «как в системе»
    s.set_language("en")
    assert s.language() == "en"
    s.reset_store()
    assert s.language() == "en"  # записалось в settings.ini рядом с exe
    s.set_language("system")
    assert s.language() == "system"


def test_language_setting_rejects_unknown(portable_dir):
    with pytest.raises(ValueError):
        s.set_language("de")


def test_broken_language_value_falls_back_to_system(portable_dir):
    s._store().setValue("language", "klingon")
    assert s.language() == "system"


# --- (3).ts компилируются в.qm,.qm валиден ---

def test_qm_files_exist_and_load(app):
    for language in ("ru", "en"):
        path = i18n.qm_path(language)
        assert path.exists(), f"нет {path}"
        assert path.stat().st_size > 0
        translator = QTranslator()
        assert translator.load(str(path)), f"{path.name} не загрузился"
        assert translator.translate("panel", "Настройки")


def test_ts_compile_to_qm(tmp_path):
    """Оба.ts реально компилируются lrelease'ом в валидный.qm.

    Spawn утилиты изредка падает с OSError WinError 50 (антивирус сканирует
    исполняемый файл под нагрузкой полного прогона; одиночный запуск чист) —
    до трёх попыток с паузой в секунду (список доработок). Skip — только когда
    утилиты действительно нет: это делает _pyside_tool.
    """
    lrelease = _pyside_tool("pyside6-lrelease")

    for ts in (EN_TS, RU_TS):
        out = tmp_path / (ts.stem + ".qm")
        _lrelease(lrelease, ts, out)
        assert out.exists() and out.stat().st_size > 0
        translator = QTranslator()
        assert translator.load(str(out))


def _lrelease(lrelease, ts, out, attempts=3):
    """Запустить lrelease с ретраем: OSError — сбой spawn, а не ошибка.ts.

    Ошибку компиляции (ненулевой код возврата) не ретраим: это дефект.ts,
    и повтор её только замаскирует.
    """
    import subprocess
    import time

    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            subprocess.run([lrelease, str(ts), "-qm", str(out)], check=True,
                           capture_output=True)
            return
        except OSError as exc:  # WinError 50: антивирус держит exe
            last_error = exc
            if attempt < attempts:
                time.sleep(1)
    raise AssertionError(
        f"lrelease не запустился за {attempts} попытки: {last_error}")


def _pyside_tool(name):
    """Путь к утилите PySide6 (lrelease/lupdate) или skip теста."""
    import site
    import sysconfig

    found = shutil.which(name) or shutil.which(f"{name}.exe")
    if found:
        return found
    for base in (Path(sysconfig.get_path("scripts") or ""),
                 Path(sysconfig.get_path("scripts", scheme="nt_user") or ""),
                 Path(site.getuserbase()) / "Scripts"):
        exe = base / f"{name}.exe"
        if exe.exists():
            return str(exe)
    pytest.skip(f"нет утилиты {name}")


# --- (4) переводы критичных строк есть в обоих.ts ---

def _ts_messages(path):
    tree = ET.parse(path)
    return {
        (context.find("name").text, "".join(message.find("source").itertext())):
            "".join(message.find("translation").itertext())
        for context in tree.getroot().iter("context")
        for message in context.iter("message")
    }


def test_critical_strings_translated_to_english():
    messages = _ts_messages(EN_TS)
    for context, source in CRITICAL:
        assert (context, source) in messages, f"нет строки в .ts: {source}"
        assert messages[(context, source)].strip(), f"пустой перевод: {source}"
        assert messages[(context, source)] != source, f"без перевода: {source}"


def test_no_unfinished_translations():
    """Обе локали переведены целиком: ни одной незакрытой строки."""
    for path in (EN_TS, RU_TS):
        text = path.read_text(encoding="utf-8")
        assert 'type="unfinished"' not in text, path.name


# --- (5) применение: язык из настроек ставит переводчик ---

def test_install_en_translates_interface(app, portable_dir):
    s.set_language("en")
    try:
        assert i18n.install() == "en"  # стартовая цепочка читает настройку
        assert QCoreApplication.translate("panel", "Настройки") == "Settings"
        assert QCoreApplication.translate("tray", "Выход") == "Quit"
        import main  # реальная строка запуска: тост о старте
        assert "is running" in main._launch_toast_text()
    finally:
        s.set_language("ru")
        i18n.install()


def test_install_ru_keeps_russian(app, portable_dir):
    s.set_language("ru")
    try:
        assert i18n.install() == "ru"
        assert QCoreApplication.translate("panel", "Настройки") == "Настройки"
    finally:
        s.set_language("system")
        i18n.install()


# --- (6) русский.ts — эталон (identity) ---

def test_ru_ts_is_identity():
    tree = ET.parse(RU_TS)
    count = 0
    for message in tree.getroot().iter("message"):
        source = "".join(message.find("source").itertext())
        translation = "".join(message.find("translation").itertext())
        assert translation == source, source
        count += 1
    assert count >= 100  # все строки интерфейса на месте
