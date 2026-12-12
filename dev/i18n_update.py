"""Пересобрать.ts/.qm LogaShot : lupdate → переводы → lrelease.

Источник строк — код (`QCoreApplication.translate("контекст", "строка")`),
источник английских переводов — `dev/i18n_strings.py`. Русский.ts —
эталон: перевод = исходной строке (identity).

Оба.ts пересоздаются с нуля, поэтому правки руками в.ts не живут —
меняем `i18n_strings.py` и запускаем этот скрипт..ts и.qm лежат в
`i18n/` в корне песочницы: их кладёт в сборку `dev/build.py`.

Запуск из корня песочницы: python dev/i18n_update.py
"""

import shutil
import site
import subprocess
import sys
import sysconfig
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
I18N = ROOT / "i18n"
EN_TS = I18N / "logashot_en.ts"
RU_TS = I18N / "logashot_ru.ts"
HEADER = '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n'

sys.path.insert(0, str(Path(__file__).resolve().parent))
from i18n_strings import CONDITIONAL_MESSAGES, TRANSLATIONS


def _tool(name):
    """Путь к утилите PySide6: PATH, затем Scripts интерпретатора и user-base."""
    found = shutil.which(name) or shutil.which(f"{name}.exe")
    if found:
        return found
    for base in (Path(sysconfig.get_path("scripts") or ""),
                 Path(sysconfig.get_path("scripts", scheme="nt_user") or ""),
                 Path(site.getuserbase()) / "Scripts"):
        exe = base / f"{name}.exe"
        if exe.exists():
            return str(exe)
    raise SystemExit(f"не найдена утилита {name} (pip install PySide6)")


def _run(args):
    result = subprocess.run(args, check=False, capture_output=True, text=True)
    out = (result.stdout + result.stderr).strip()
    print("  " + out.replace("\n", "\n  "))
    if result.returncode != 0:
        raise SystemExit(f"команда упала ({result.returncode}): {args[0]}")


def _messages(tree):
    """Все <message> дерева.ts (в порядке контекстов)."""
    return tree.getroot().iter("message")


def _add_conditional_messages(path):
    """Добавить ветки conditional-выражений, которые lupdate пропускает."""
    tree = ET.parse(path)
    contexts = {context.findtext("name"): context
                for context in tree.getroot().iter("context")}
    for context_name, sources in CONDITIONAL_MESSAGES.items():
        context = contexts.get(context_name)
        if context is None:
            context = ET.SubElement(tree.getroot(), "context")
            ET.SubElement(context, "name").text = context_name
            contexts[context_name] = context
        existing = {
            "".join(message.find("source").itertext())
            for message in context.iter("message")
        }
        for source in sources:
            if source in existing:
                continue
            message = ET.SubElement(context, "message")
            ET.SubElement(message, "source").text = source
            ET.SubElement(message, "translation", type="unfinished")
    path.write_text(HEADER + ET.tostring(tree.getroot(), encoding="unicode") + "\n",
                    encoding="utf-8")


def extract():
    """Свежий.ts из исходников (существующий удаляем — без слияния)."""
    I18N.mkdir(exist_ok=True)
    for path in (EN_TS, RU_TS):
        path.unlink(missing_ok=True)
    files = sorted(str(p) for p in SRC.glob("*.py"))
    print("lupdate:", len(files), "файлов")
    _run([_tool("pyside6-lupdate"), "-extensions", "py", *files, "-ts", str(EN_TS)])
    if not EN_TS.exists():
        raise SystemExit("lupdate не создал " + str(EN_TS))
    _add_conditional_messages(EN_TS)


def _source_text(message):
    node = message.find("source")
    return "".join(node.itertext()) if node is not None else ""


def fill(path, translations):
    """Проставить переводы (None — identity, как в русском эталоне)."""
    tree = ET.parse(path)
    missing = []
    for message in _messages(tree):
        source = _source_text(message)
        text = source if translations is None else translations.get(source)
        if text is None:
            missing.append(source)
            continue
        node = message.find("translation")
        if node is None:
            node = ET.SubElement(message, "translation")
        node.attrib.pop("type", None)
        node.text = text
    if missing:
        raise SystemExit(
            "нет перевода для строк (добавь в dev/i18n_strings.py):\n  "
            + "\n  ".join(missing))
    path.write_text(
        HEADER + ET.tostring(tree.getroot(), encoding="unicode") + "\n",
        encoding="utf-8")
    count = len(list(_messages(tree)))
    print(f"  {path.name}: {count} строк переведено")


def compile_qm():
    print("lrelease:")
    # без -qm:.qm кладутся рядом с.ts (i18n/logashot_en.qm, logashot_ru.qm)
    _run([_tool("pyside6-lrelease"), str(EN_TS), str(RU_TS)])


def main():
    extract()
    fill(EN_TS, TRANSLATIONS)
    shutil.copyfile(EN_TS, RU_TS)  # структура та же, меняются только переводы
    fill(RU_TS, None)  # русский — эталон: перевод равен исходнику
    compile_qm()
    for name in ("logashot_en.qm", "logashot_ru.qm"):
        path = I18N / name
        if not path.exists() or path.stat().st_size == 0:
            raise SystemExit(f"не собрался {path}")
        print(f"  {name}: {path.stat().st_size} Б")
    return 0


if __name__ == "__main__":
    sys.exit(main())
