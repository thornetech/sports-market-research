"""``python -m smresearch`` entry point.

The CLI lives inside the package (``smresearch.cli``) so that
``python -m smresearch`` resolves from a clean clone without depending on a
sibling module that would not be on the import path (repository decision
record ADR-002, per the SPORTS-01 review finding RevDataEng F2).
"""

from __future__ import annotations

import sys

from smresearch.cli import main

if __name__ == "__main__":
    sys.exit(main())