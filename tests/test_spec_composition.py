"""Спека сборки и штатная сборка содержат одинаковые критичные компоненты.

Спека вычисляется с заглушками PyInstaller: так проверка работает и для
переносимой спеки репозитория (относительные пути), и для спеки, которую
генерирует сборка на машине (абсолютные пути).
"""

import ast
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_ROOT = Path(os.environ.get("LOGA_DS17_SOURCE_ROOT", ROOT))


def _tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def _assignment(tree, name):
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"нет статического списка {name}")


class _Stub:
    """Заглушка вызовов PyInstaller: всё, что нужно — именованные аргументы."""

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    def __getattr__(self, name):
        return _Stub()


def _spec_kwargs():
    """Вычисляем спеку с заглушками и снимаем аргументы Analysis."""
    spec_path = SOURCE_ROOT / "LogaShot.spec"
    captured = {}

    class _Capture(_Stub):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            captured["args"] = args
            captured.update(kwargs)

    namespace = {
        "Analysis": _Capture,
        "PYZ": _Stub,
        "EXE": _Stub,
        "COLLECT": _Stub,
        "SPECPATH": str(SOURCE_ROOT),
        "__file__": str(spec_path),
        "__name__": "logashot_spec",
    }
    code = spec_path.read_text(encoding="utf-8")
    exec(compile(code, str(spec_path), "exec"), namespace)  # noqa: S102 — спека как модуль
    return captured


def test_qtnetwork_not_excluded_in_either_build():
    build = _tree(SOURCE_ROOT / "dev" / "build.py")
    spec = _spec_kwargs()
    build_excludes = _assignment(build, "_QT_EXCLUDES") + _assignment(build, "_OTHER_EXCLUDES")
    spec_excludes = list(spec["excludes"])
    assert "PySide6.QtNetwork" not in build_excludes
    assert "PySide6.QtNetwork" not in spec_excludes


def test_both_qm_in_spec_and_build_pipeline():
    build_text = (SOURCE_ROOT / "dev" / "build.py").read_text(encoding="utf-8")
    build = _tree(SOURCE_ROOT / "dev" / "build.py")
    spec = _spec_kwargs()
    datas = list(spec["datas"])
    qm_targets = {
        Path(str(source)).name: target for source, target in datas
        if Path(str(source)).name in {"logashot_ru.qm", "logashot_en.qm"}
    }
    assert qm_targets == {"logashot_ru.qm": "i18n", "logashot_en.qm": "i18n"}

    globs = [
        node for node in ast.walk(build)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "glob" and ast.literal_eval(node.args[0]) == "*.qm"
    ]
    assert globs, "штатная сборка должна брать оба QM из i18n/*.qm"
    assert 'f"{qm};i18n"' in build_text


def test_pywinrt_modules_and_tables_match():
    build = _tree(SOURCE_ROOT / "dev" / "build.py")
    spec = _spec_kwargs()
    modules = _assignment(build, "_WINRT_MODULES")
    hidden = list(spec["hiddenimports"])
    datas = list(spec["datas"])
    table_targets = {
        str(target).replace("\\", "/") for source, target in datas
        if Path(str(source)).name == "_table.pywinrt"
    }
    expected_targets = {"/".join(name.split(".")) for name in modules}
    assert set(modules).issubset(hidden)
    assert table_targets == expected_targets
    assert "_table.pywinrt" in (SOURCE_ROOT / "dev" / "build.py").read_text(encoding="utf-8")


def test_qjpeg_is_not_trimmed_or_excluded():
    build = _tree(SOURCE_ROOT / "dev" / "build.py")
    trim = _assignment(build, "_TRIM")
    spec = _spec_kwargs()
    spec_excludes = list(spec["excludes"])
    assert not any("qjpeg" in entry.lower() for entry in trim)
    assert not any("qjpeg" in entry.lower() for entry in spec_excludes)


def test_spec_ships_openssl_pair():
    """Спека кладёт OpenSSL-пару: без неё в сборке не работает TLS."""
    spec = _spec_kwargs()
    binaries = list(spec["binaries"])
    names = {Path(str(source)).name for source, _ in binaries}
    assert {"libcrypto-3-x64.dll", "libssl-3-x64.dll"} <= names
