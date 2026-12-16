"""Test bootstrap: make the in-package CLI/library importable from a clean clone.

Runtime code lives in ``src/smresearch`` (the single importable package; the
CLI ``__main__.py`` and ``cli.py`` live INSIDE the package so that
``python -m smresearch`` resolves from a clean clone — repository decision
record ADR-002). ``scripts/check`` and ``scripts/demo.sh`` set
``PYTHONPATH=src`` the same way.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))