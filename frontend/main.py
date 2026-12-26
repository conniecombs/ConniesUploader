# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Start Connie's Uploader with any files and folders supplied by the shell."""

import sys

from launch_args import input_paths


def main():
    paths = input_paths(sys.argv[1:])
    try:
        from modules.ui_qt.app import run
    except ModuleNotFoundError as exc:
        if (exc.name or "").split(".")[0] not in {"PySide6", "shiboken6"}:
            raise
        if getattr(sys, "frozen", False):
            raise SystemExit("Qt runtime missing. Reinstall Connie's Uploader.") from None
        raise SystemExit(
            "Install PySide6 with python -m pip install -r frontend/requirements.txt "
            "from the repository root."
        ) from None
    return run(paths)


if __name__ == "__main__":
    sys.exit(main())
