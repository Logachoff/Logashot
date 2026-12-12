"""Статическая проверка установщика: маркер portable не должен ставиться (Б2.6).

Тест держит корневую причину бага: dev/build.py оставляет `portable` в
dist\\LogaShot, [Files] копирует папку целиком — установленная копия
попадала в portable-режим и теряла настройки в Program Files.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETUP_ISS = ROOT / "scripts" / "setup.iss"
VERSION_FILE = ROOT / "dev" / "version_file.txt"
BUILD_PY = ROOT / "dev" / "build.py"

sys.path.insert(0, str(ROOT / "src"))

import version as version_mod


def _section(text, name):
    """Тело секции [name] Inno-скрипта без строк-комментариев."""
    body, inside = [], False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            inside = stripped == f"[{name}]"
            continue
        if inside and stripped and not stripped.startswith(";"):
            body.append(stripped)
    return "\n".join(body)


def test_installer_excludes_portable_marker():
    text = SETUP_ISS.read_text(encoding="utf-8")
    assert 'Excludes: "portable,settings.ini"' in _section(text, "Files")


def test_installer_removes_leftover_portable_marker():
    delete = _section(SETUP_ISS.read_text(encoding="utf-8"), "InstallDelete")
    assert "{app}\\portable" in delete
    assert "{app}\\settings.ini" in delete


def test_installer_version_matches_version_file():
    text = SETUP_ISS.read_text(encoding="utf-8")
    setup_version = re.search(r'#define AppVersion\s+"([\d.]+)"', text).group(1)
    assert f"OutputBaseFilename=LogaShot_{setup_version}_setup" in text
    version = VERSION_FILE.read_text(encoding="utf-8")
    nums = re.search(r"filevers=\(([^)]+)\)", version).group(1).split(",")
    assert ".".join(n.strip() for n in nums[:3]) == setup_version


def test_version_single_source_matches_artifacts():
    """VERSION из src/version.py — тот же, что в артефактах сборки (v0.2)."""
    text = SETUP_ISS.read_text(encoding="utf-8")
    setup_version = re.search(r'#define AppVersion\s+"([\d.]+)"', text).group(1)
    assert setup_version == version_mod.VERSION
    assert f"LogaShot_{version_mod.VERSION}_setup" in text

    version = VERSION_FILE.read_text(encoding="utf-8")
    nums = re.search(r"filevers=\(([^)]+)\)", version).group(1).split(",")
    assert ".".join(n.strip() for n in nums[:3]) == version_mod.VERSION
    assert f"FileVersion', u'{version_mod.VERSION}.0'" in version


def test_build_ships_openssl_pair():
    """Сборка обязана класть OpenSSL-пару: без неё TLS не работает.

    Регресс 0.5.9: пара попадала в прежние сборки из окружения машины,
    в чистой папке dist её не оказалось — проверка обновлений (https)
    в такой сборке не работает. Теперь пара лежит в dev/openssl и кладётся явно.
    """
    text = BUILD_PY.read_text(encoding="utf-8")
    for name in ("libcrypto-3-x64.dll", "libssl-3-x64.dll"):
        assert name in text, name
        assert (ROOT / "dev" / "openssl" / name).is_file(), name


def test_trim_keeps_plugin_for_output_formats():
    """Обрезка сборки не выкидывает Qt-плагины форматов записи.

    PNG в Qt6 встроен в QtGui (плагина нет), JPG пишется через qjpeg.dll.
    Регресс 0.5.2: qjpeg.dll был в списке обрезки — из исходников JPG
    писался, а в собранном exe QPixmap.save(path, "JPG") возвращал False
    и скриншот не сохранялся (тост про доступ к папке только путал).
    """
    text = BUILD_PY.read_text(encoding="utf-8")
    trim = text.split("_TRIM = [", 1)[1].split("]", 1)[0]
    # записи списка, не комментарии: комментарий вправе упоминать формат
    entries = [line.strip().strip('",')
               for line in trim.splitlines() if line.strip().startswith('"')]
    assert not any("qjpeg" in entry for entry in entries), entries
