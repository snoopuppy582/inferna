"""pytest configuration for integration tests."""

import sys
from pathlib import Path

# Ensure project subdirectories are importable
_project_root = Path(__file__).resolve().parents[2]
for _sub in ("server", "worker"):
    _d = str(_project_root / _sub)
    if _d not in sys.path:
        sys.path.insert(0, _d)
