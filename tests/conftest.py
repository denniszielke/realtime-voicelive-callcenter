"""Pytest configuration shared by every test module.

Puts `src/` on `sys.path` so tests can `import shared.xyz` exactly the way
every `src/<app>` does, without installing the repo as a package.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC_ROOT = Path(__file__).resolve().parents[1] / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))
