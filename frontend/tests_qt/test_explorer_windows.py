# SPDX-License-Identifier: MIT
"""Use the real Windows APIs with a private, file-backed hive. Never edit HKCU."""

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace

import pytest

from modules.ui_qt import explorer
from ui_choice import select_ui

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows shell APIs")


@pytest.fixture
def private_registry(tmp_path):
    import winreg

    load = ctypes.WinDLL("advapi32").RegLoadAppKeyW
    load.argtypes = (
        wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.HKEY),
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
    )
    load.restype = wintypes.LONG
    root = wintypes.HKEY()
    # REG_PROCESS_APPKEY confines the new hive to this test process.
    error = load(str(tmp_path / "test.hive"), ctypes.byref(root), winreg.KEY_ALL_ACCESS, 1, 0)
    if error:
        raise ctypes.WinError(error)
    try:
        registry = SimpleNamespace(**vars(winreg))
        registry.HKEY_CURRENT_USER = root.value
        yield registry
    finally:
        winreg.CloseKey(root.value)


def windows_argv(command):
    parse = ctypes.WinDLL("shell32", use_last_error=True).CommandLineToArgvW
    parse.argtypes = wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)
    parse.restype = ctypes.POINTER(wintypes.LPWSTR)
    free = ctypes.WinDLL("kernel32").LocalFree
    free.argtypes = (ctypes.c_void_p,)
    free.restype = ctypes.c_void_p
    count = ctypes.c_int()
    argv = parse(command, ctypes.byref(count))
    if not argv:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return argv[: count.value]
    finally:
        free(argv)


@pytest.mark.parametrize("frozen", [True, False])
def test_windows_shortcut_round_trip(private_registry, tmp_path, monkeypatch, frozen):
    registry = private_registry
    executable = tmp_path / "Connie's 工具" / ("Uploader.exe" if frozen else "python.exe")
    executable.parent.mkdir()
    monkeypatch.setattr(explorer, "sys", SimpleNamespace(executable=str(executable), frozen=frozen))
    launcher = [str(executable)]
    if not frozen:
        launcher.append(str(Path(explorer.__file__).resolve().parents[2] / "main.py"))
    monkeypatch.setenv("CONNIESUPLOADER_UI", "tk")
    assert explorer.installed_command(registry) is None
    explorer.install(registry)
    command = explorer.installed_command(registry)
    with registry.OpenKey(registry.HKEY_CURRENT_USER, explorer._KEY) as key:
        assert registry.QueryValueEx(key, "MultiSelectModel") == ("Single", registry.REG_SZ)
    for folder in (r"C:\Photos & scans\été (1)", r"\\server\Photos\--ui tk 日本語"):
        args = windows_argv(command.replace("%1", folder))
        assert args[: len(launcher)] == launcher
        assert select_ui(args[len(launcher) :]) == ("qt", [folder])
    explorer.remove(registry, command)
    assert explorer.installed_command(registry) is None
    assert select_ui([]) == ("tk", [])


def test_windows_partial_install_can_be_retried(private_registry, monkeypatch):
    registry = private_registry
    write = registry.SetValueEx

    def fail_command(key, name, reserved, kind, value):
        if value == explorer.command():
            raise PermissionError("cannot store the command")
        write(key, name, reserved, kind, value)

    with monkeypatch.context() as patch:
        patch.setattr(registry, "SetValueEx", fail_command)
        with pytest.raises(PermissionError, match="cannot store"):
            explorer.install(registry)
    assert explorer.installed_command(registry) is None
    explorer.install(registry)
    assert explorer.installed_command(registry) == explorer.command()
