"""`python -m prepflix` and the `prepflix` console script."""

from __future__ import annotations

import sys

from prepflix.cli import main

if __name__ == "__main__":
    sys.exit(main())
