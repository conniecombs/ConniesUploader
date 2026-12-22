# SPDX-License-Identifier: MIT
"""Read dropped files and folders, including shortcuts installed by the 3.x beta."""

import argparse


def input_paths(arguments):
    # The old per-user Explorer command used --ui qt -- "%1". Keep it functional
    # after an in-place upgrade. Anything after -- is a literal file argument.
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--ui", choices=("qt",), help=argparse.SUPPRESS)
    _, paths = parser.parse_known_args(arguments)
    if "--" in paths:
        paths.remove("--")
    return paths
