# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Plugin discovery never lets one plugin silently replace another."""

import sys
import types

import pytest

import modules.plugins
from modules import plugin_manager
from modules.plugins.base import ImageHostPlugin


def _plugin_class(plugin_id, module_name, class_name):
    def metadata(self):
        return {"id": plugin_id, "name": class_name, "version": "1", "implementation": "python"}

    cls = type(
        class_name,
        (ImageHostPlugin,),
        {
            "id": property(lambda self: plugin_id),
            "name": property(lambda self: class_name),
            "metadata": property(metadata),
            "get_settings_schema": lambda self: [],
            "build_http_request": lambda self, file_path, config, creds: {},
            "validate_configuration": lambda self, config: [],
            "__module__": module_name,
        },
    )
    for abstract in getattr(ImageHostPlugin, "__abstractmethods__", ()):
        if abstract not in cls.__dict__:
            setattr(cls, abstract, lambda self, *a, **k: None)
    cls.__abstractmethods__ = frozenset()
    return cls


@pytest.fixture
def fake_plugins(monkeypatch):
    """Discover only the fake modules a test registers."""
    names = []

    def add(module_name, *classes):
        full = f"modules.plugins.{module_name}"
        module = types.ModuleType(full)
        for cls in classes:
            setattr(module, cls.__name__, cls)
        monkeypatch.setitem(sys.modules, full, module)
        names.append(module_name)
        return module

    monkeypatch.setattr(
        plugin_manager.pkgutil,
        "iter_modules",
        lambda path: [(None, name, False) for name in names],
    )
    return add


def test_a_second_plugin_with_the_same_id_is_rejected_not_swapped_in(fake_plugins):
    first = _plugin_class("dup.host", "modules.plugins.aaa_first", "FirstPlugin")
    second = _plugin_class("dup.host", "modules.plugins.bbb_second", "SecondPlugin")
    fake_plugins("aaa_first", first)
    fake_plugins("bbb_second", second)

    manager = plugin_manager.PluginManager()

    assert type(manager.get_plugin("dup.host")) is first
    assert any("dup.host" in str(error) for error in manager.load_errors), manager.load_errors


def test_a_plugin_class_imported_into_another_module_is_registered_once(fake_plugins):
    own = _plugin_class("own.host", "modules.plugins.own", "OwnPlugin")
    fake_plugins("own", own)
    # A second module that merely imports OwnPlugin (e.g. to subclass or reuse it).
    fake_plugins("user_of_own", own)

    manager = plugin_manager.PluginManager()

    assert type(manager.get_plugin("own.host")) is own
    assert manager.load_errors == []


def test_a_plugin_without_an_id_is_rejected(fake_plugins):
    nameless = _plugin_class("", "modules.plugins.nameless", "NamelessPlugin")
    fake_plugins("nameless", nameless)

    manager = plugin_manager.PluginManager()

    assert manager.get_all_plugins() == []
    assert manager.load_errors, "a plugin without an id must be reported"


def test_reloading_plugins_starts_from_a_clean_state(fake_plugins):
    fake_plugins("keep", _plugin_class("keep.host", "modules.plugins.keep", "KeepPlugin"))
    manager = plugin_manager.PluginManager()
    manager._plugins["stale.host"] = object()
    manager.load_errors.append(("stale", None, "old"))

    manager.load_plugins()

    assert [p.id for p in manager.get_all_plugins()] == ["keep.host"]
    assert manager.load_errors == []


def test_the_bundled_plugins_have_unique_ids():
    manager = plugin_manager.PluginManager()
    ids = [plugin.id for plugin in manager.get_all_plugins()]
    assert len(ids) == len(set(ids)) == 5
    assert manager.load_errors == []


def test_retired_plugin_left_on_disk_cannot_register_even_under_another_name(fake_plugins):
    fake_plugins("turbo", _plugin_class("stale", "modules.plugins.turbo", "OldPlugin"))
    fake_plugins("old", _plugin_class("TurboImageHost", "modules.plugins.old", "RetiredPlugin"))
    manager = plugin_manager.PluginManager()
    assert manager.get_service_names() == []
    assert manager.get_plugin("turboimagehost") is None
    assert manager.load_errors == []
