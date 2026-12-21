"""Optional, offline queue comparison. Run from the repository root with -m."""

import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "frontend"))
