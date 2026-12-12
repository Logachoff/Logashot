""": ручной portable E2E изолирован от файлов и процессов."""

import ast
import hashlib
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCE_ROOT = Path(os.environ.get("LOGA_DS17_SOURCE_ROOT", ROOT))


def _script_path():
    public_path = SOURCE_ROOT / "tests" / "e2e_portable_save.py"
    return public_path if public_path.exists() else SOURCE_ROOT / "dev" / "test_portable_save.py"


def _load_script():
    path = _script_path()
    spec = importlib.util.spec_from_file_location("ds17_e2e", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _calls(tree, names):
    return [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in names
    ]


def test_no_deletions_or_process_kill_by_name():
    tree = ast.parse(_script_path().read_text(encoding="utf-8"))
    deletions = _calls(tree, {"unlink", "remove", "rmtree"})
    forbidden = [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and ("Stop-Process" in node.value or "taskkill" in node.value)
    ]
    assert not deletions and not forbidden, {
        "удаления": [ast.unparse(node) for node in deletions],
        "завершение по имени": forbidden,
    }


def test_no_real_home_or_process_killer_dependency():
    tree = ast.parse(_script_path().read_text(encoding="utf-8"))
    home_calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "home"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "Path"
    ]
    assert not home_calls, "реальный домашний профиль не должен вычисляться"
    imports = {
        alias.name for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert "psutil" not in imports


class FakeProcess:
    def __init__(self, exe, pid=12345):
        self.args = [str(exe)]
        self.pid = pid
        self.running = True
        self.terminate_calls = 0
        self.kill_calls = 0

    def poll(self):
        return None if self.running else 0

    def terminate(self):
        self.terminate_calls += 1
        self.running = False

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.kill_calls += 1
        self.running = False


def _digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


def test_prepare_uses_only_new_temp_tree_and_preserves_controls(tmp_path):
    module = _load_script()
    outside = tmp_path / "outside"
    outside.mkdir()
    control_png = outside / "control.png"
    control_settings = outside / "settings.ini"
    control_png.write_bytes(b"owner-png\x00\xff")
    control_settings.write_bytes(b"owner-settings\x00\xff")
    before = (_digest(control_png), _digest(control_settings))

    source = tmp_path / "source"
    source.mkdir()
    (source / "LogaShot.exe").write_bytes(b"not-an-executable-for-this-test")
    workspace = tmp_path / "new-workspace"
    module.prepare_workspace(source, workspace)

    exe = workspace / "app" / "LogaShot.exe"
    assert exe.is_file()
    assert (workspace / "app" / "portable").is_file()
    assert (workspace / "app" / "settings.ini").is_file()
    assert (workspace / "home").is_dir()
    assert (workspace / "home" / "Pictures" / "LogaShot").is_dir()
    assert (_digest(control_png), _digest(control_settings)) == before


def test_only_saved_child_process_can_be_terminated(tmp_path, monkeypatch):
    module = _load_script()
    workspace = tmp_path / "workspace"
    exe = workspace / "app" / "LogaShot.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"fake")
    child = FakeProcess(exe)
    monkeypatch.setattr(module, "_process_image", lambda process: exe)

    module.stop_child(child, workspace)
    assert child.terminate_calls == 1
    assert child.kill_calls == 0

    with pytest.raises(TypeError):
        module.stop_child(child.pid, workspace)


def test_foreign_process_is_not_touched(tmp_path, monkeypatch):
    module = _load_script()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    foreign_exe = tmp_path / "outside" / "LogaShot.exe"
    foreign_exe.parent.mkdir()
    foreign_exe.write_bytes(b"foreign")
    foreign = FakeProcess(foreign_exe, pid=54321)
    monkeypatch.setattr(module, "_process_image", lambda process: foreign_exe)

    with pytest.raises(ValueError, match="временной папки"):
        module.stop_child(foreign, workspace)
    assert foreign.terminate_calls == 0
    assert foreign.kill_calls == 0


def test_configuration_error_happens_before_launch(tmp_path, monkeypatch):
    module = _load_script()
    launched = []
    monkeypatch.setattr(module.subprocess, "Popen", lambda *args, **kwargs: launched.append(args))
    with pytest.raises(FileNotFoundError):
        module.main(["--source-dist", str(tmp_path / "missing"), "--run",
                     "--workspace", str(tmp_path / "workspace")])
    assert launched == []
