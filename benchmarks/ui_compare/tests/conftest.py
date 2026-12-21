# SPDX-License-Identifier: MIT
"""Keep repository-wide collection independent of the optional Qt environment."""

import os
from importlib.util import find_spec

if find_spec("PySide6") is None or find_spec("pytestqt") is None:
    collect_ignore_glob = ["test_qt_*.py"]
else:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
