# SPDX-License-Identifier: MIT
"""Select the UI before either toolkit is loaded. Leave file arguments intact."""

import argparse
import os


def select_ui(arguments):
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--ui", choices=("tk", "qt"))
    options, remaining = parser.parse_known_args(arguments)
    choice = options.ui or os.environ.get("CONNIESUPLOADER_UI", "").strip().lower() or "tk"
    if choice not in ("tk", "qt"):
        parser.error("CONNIESUPLOADER_UI must be tk or qt")
    if remaining[:1] == ["--"]:
        remaining.pop(0)
    return choice, remaining
