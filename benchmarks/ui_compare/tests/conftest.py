# SPDX-License-Identifier: MIT
"""Run Qt widget tests offscreen unless a desktop backend was requested."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTEST_QT_API", "pyside6")
