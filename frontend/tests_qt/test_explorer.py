# SPDX-License-Identifier: MIT
"""Exercise shortcut consent and rollback entirely in memory on every platform."""

import ctypes
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modules.ui_qt import explorer


class Registry:
    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self):
        self.keys = {}

    def OpenKey(self, parent, name):
        path = parent + "\\" + name
        if path not in self.keys:
            raise FileNotFoundError(path)
        return nullcontext(path)

    def CreateKey(self, parent, name):
        self.keys.setdefault(parent + "\\" + name, {})
        return self.OpenKey(parent, name)

    def SetValueEx(self, key, name, reserved, kind, value):
        self.keys[key][name] = (value, kind)

    def QueryValueEx(self, key, name):
        return self.keys[key][name]

    def QueryInfoKey(self, key):
        children = sum(path.rpartition("\\")[0] == key for path in self.keys)
        return children, len(self.keys[key]), 0

    def DeleteKey(self, parent, name):
        path = parent + "\\" + name
        if self.QueryInfoKey(path)[0]:
            raise PermissionError(path)
        del self.keys[path]


ROOT = "HKCU\\" + explorer._KEY
COMMAND = ROOT + r"\command"


def test_shell_tray_presence_is_rechecked_after_explorer_exits(monkeypatch):
    monkeypatch.setattr(explorer, "sys", SimpleNamespace(platform="win32"))
    find = Mock(side_effect=[1234, None, OSError("Unavailable")])
    loader = Mock(return_value=SimpleNamespace(FindWindowW=find))
    monkeypatch.setattr(ctypes, "WinDLL", loader, raising=False)
    assert explorer.shell_tray_available()
    find.assert_called_once_with("Shell_TrayWnd", None)
    assert not explorer.shell_tray_available()
    assert not explorer.shell_tray_available()


def test_source_command_quotes_pythonw_script_and_one_folder(tmp_path, monkeypatch):
    python = tmp_path / "with spaces" / "python.exe"
    python.parent.mkdir()
    pythonw = python.with_name("pythonw.exe")
    pythonw.touch()
    monkeypatch.setattr(explorer, "sys", SimpleNamespace(executable=str(python)))
    script = Path(explorer.__file__).resolve().parents[2] / "main.py"
    assert script.is_file()
    assert explorer.command() == f'"{pythonw}" "{script}" -- "%1"'
    pythonw.unlink()
    assert explorer.command() == f'"{python}" "{script}" -- "%1"'


def test_beta_folder_shortcut_can_be_removed_after_upgrading():
    registry = Registry()
    explorer.install(registry)
    previous = explorer.command().replace(' -- "%1"', ' --ui qt -- "%1"')
    registry.keys[COMMAND][""] = (previous, registry.REG_SZ)
    assert explorer.installed_command(registry) == previous
    explorer.remove(registry, previous)
    assert not registry.keys


def test_lifecycle_defaults_to_no_and_rechecks_command_after_confirmation(monkeypatch):
    registry = Registry()
    prompt = Mock(Yes=1, No=2)
    prompt.return_value.exec.side_effect = [prompt.No, prompt.Yes, prompt.No, prompt.Yes]
    monkeypatch.setitem(explorer.sys.modules, "winreg", registry)
    monkeypatch.setattr(
        explorer, "sys", SimpleNamespace(platform="win32", executable="App.exe", frozen=True)
    )
    monkeypatch.setattr(explorer, "QMessageBox", prompt)
    window = Mock()
    explorer.configure(window)
    prompt.return_value.setDefaultButton.assert_called_with(prompt.No)
    assert not registry.keys
    explorer.configure(window)
    expected = explorer.command()
    assert explorer.installed_command(registry) == expected
    assert registry.QueryValueEx(ROOT, "MultiSelectModel")[0] == "Single"
    explorer.configure(window)
    assert explorer.installed_command(registry) == expected
    with pytest.raises(OSError, match="changed"):
        explorer.remove(registry, "old command")
    explorer.configure(window)
    assert not registry.keys
    assert window.note.call_count == 2
    prompt.warning.assert_not_called()


@pytest.mark.parametrize("extra", [ROOT, COMMAND, ROOT + r"\other"])
def test_remove_never_discards_unrecognized_values_or_subkeys(extra):
    registry = Registry()
    explorer.install(registry)
    expected = explorer.installed_command(registry)
    registry.keys.setdefault(extra, {})["Unrelated"] = ("preserve", registry.REG_SZ)
    with pytest.raises(OSError):
        explorer.remove(registry, expected)
    assert registry.keys[COMMAND][""][0] == expected
    assert registry.keys[extra]["Unrelated"][0] == "preserve"


@pytest.mark.parametrize("command", [None, "different.exe"])
def test_unknown_shortcut_is_never_overwritten_or_removed(command):
    registry = Registry()
    explorer.install(registry)
    registry.keys[COMMAND][""] = (command, registry.REG_SZ)
    with pytest.raises(OSError):
        explorer.install(registry)
    with pytest.raises(OSError):
        explorer.remove(registry, explorer.command())
    assert registry.QueryValueEx(COMMAND, "")[0] == command


def test_can_finish_removing_an_incomplete_shortcut_after_interruption():
    registry = Registry()
    explorer.install(registry)
    registry.DeleteKey(ROOT, "command")
    incomplete = explorer.installed_command(registry)
    assert incomplete == ""
    explorer.remove(registry, incomplete)
    assert not registry.keys


def test_install_rolls_back_after_command_write_error(monkeypatch):
    registry = Registry()
    write_value = registry.SetValueEx

    def fail_command(key, *args):
        if key == COMMAND:
            raise PermissionError("Write failed")
        write_value(key, *args)

    monkeypatch.setattr(registry, "SetValueEx", fail_command)
    with pytest.raises(PermissionError, match="Write failed"):
        explorer.install(registry)
    assert not registry.keys


def test_install_requires_fresh_consent_if_launcher_changes(monkeypatch):
    registry = Registry()
    prompt = Mock(Yes=1, No=2)
    prompt.return_value.exec.return_value = prompt.Yes
    monkeypatch.setitem(explorer.sys.modules, "winreg", registry)
    monkeypatch.setattr(explorer, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(explorer, "QMessageBox", prompt)
    monkeypatch.setattr(explorer, "command", Mock(side_effect=["original", "changed"]))
    window = Mock()
    explorer.configure(window)
    assert not registry.keys
    prompt.warning.assert_called_once()
    window.note.assert_not_called()


@pytest.mark.parametrize("extra", [ROOT, COMMAND])
def test_rollback_preserves_concurrent_changes(monkeypatch, extra):
    registry = Registry()
    write_value = registry.SetValueEx

    def fail_command(key, *args):
        if key == COMMAND:
            write_value(extra, "Unrelated", 0, registry.REG_SZ, "keep")
            raise PermissionError("Write failed")
        write_value(key, *args)

    monkeypatch.setattr(registry, "SetValueEx", fail_command)
    with pytest.raises(PermissionError, match="Write failed"):
        explorer.install(registry)
    assert registry.QueryValueEx(extra, "Unrelated")[0] == "keep"


@pytest.mark.parametrize("raced", [ROOT, COMMAND])
def test_create_key_does_not_replace_a_concurrent_install(monkeypatch, raced):
    registry = Registry()
    create = registry.CreateKey

    def open_existing(parent, name):
        handle = create(parent, name)
        if parent + "\\" + name == raced:
            registry.SetValueEx(raced, "", 0, registry.REG_SZ, "Other action")
        return handle

    monkeypatch.setattr(registry, "CreateKey", open_existing)
    with pytest.raises(FileExistsError):
        explorer.install(registry)
    assert registry.QueryValueEx(raced, "")[0] == "Other action"
