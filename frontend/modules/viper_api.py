# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Compatibility facade for the ViperGirls modules (split in v3.1.3).

This module re-exports the functions, classes and constants defined by
``viper_storage`` and ``viper_client``, plus ``SidecarBridge`` and the
transport helpers. The desktop dialogs live in ``ui_qt``.
Values are bound at import time: read changed settings from the owning module.
Assigning to a re-exported name here (for example ``monkeypatch.setattr(
viper_api, "THREADS_FILE", ...)``) would not change the owning module, so it
raises with the module to patch instead.
"""

import sys as _sys
import types as _types

from modules import viper_client as _viper_client
from modules import viper_storage as _viper_storage

_OWNERS = {}
for _module in (_viper_storage, _viper_client):
    # Frozen builds have module objects but no source files to inspect.
    for _name, _value in vars(_module).items():
        if _name in _OWNERS:
            continue
        if not _name.isupper() and getattr(_value, "__module__", None) != _module.__name__:
            continue
        _OWNERS[_name] = _module.__name__
        globals()[_name] = _value

# Imported names older callers reached through this module. Listed in
# _OWNERS too, so a patch here is refused like any other re-export.
for _name in ("SidecarBridge", "build_transport_spec", "execute_transport_request"):
    _OWNERS[_name] = _viper_client.__name__
    globals()[_name] = getattr(_viper_client, _name)


class _ViperApiFacade(_types.ModuleType):
    def __setattr__(self, name, value):
        owner = _OWNERS.get(name)
        if owner is not None:
            raise AttributeError(
                f"modules.viper_api.{name} is re-exported from {owner}; "
                f"patch {owner}.{name} instead"
            )
        super().__setattr__(name, value)


_sys.modules[__name__].__class__ = _ViperApiFacade
