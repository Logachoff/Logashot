""": условные строки проходят реальный lupdate/lrelease и QTranslator."""

import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QTranslator

ROOT = Path(__file__).resolve().parent.parent
SOURCE_ROOT = Path(os.environ.get("LOGA_DS17_SOURCE_ROOT", ROOT))
EXPECTED = {
    ("canvas", "Водяной знак включён"): "Watermark enabled",
    ("canvas", "Водяной знак выключен"): "Watermark disabled",
    ("pin", "Восстановить"): "Restore",
}


def _messages(path):
    tree = ET.parse(path)
    return {
        (context.findtext("name"), "".join(message.find("source").itertext())):
            "".join(message.find("translation").itertext())
        for context in tree.getroot().iter("context")
        for message in context.iter("message")
    }


def test_conditional_strings_survive_real_i18n_pipeline(tmp_path):
    pipeline = tmp_path / "pipeline"
    pipeline.mkdir()
    for name in ("src", "dev", "i18n"):
        shutil.copytree(SOURCE_ROOT / name, pipeline / name)
    subprocess.run([sys.executable, str(pipeline / "dev" / "i18n_update.py")],
                   cwd=pipeline, check=True, capture_output=True, text=True)

    app = QCoreApplication.instance() or QCoreApplication([])
    english = QTranslator()
    russian = QTranslator()
    assert english.load(str(pipeline / "i18n" / "logashot_en.qm"))
    assert russian.load(str(pipeline / "i18n" / "logashot_ru.qm"))
    app.installTranslator(english)
    try:
        for (context, source), translated in EXPECTED.items():
            assert QCoreApplication.translate(context, source) == translated
        assert QCoreApplication.translate("pin", "Развернуть во весь экран") == "Maximize"
    finally:
        app.removeTranslator(english)

    app.installTranslator(russian)
    try:
        for context, source in EXPECTED:
            assert QCoreApplication.translate(context, source) == source
        assert QCoreApplication.translate("pin", "Развернуть во весь экран") == (
            "Развернуть во весь экран")
    finally:
        app.removeTranslator(russian)

    messages = _messages(pipeline / "i18n" / "logashot_en.ts")
    for key, translated in EXPECTED.items():
        assert messages[key] == translated
