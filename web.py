"""Convenience launcher for the local web console.

Runs straight from a checkout, without installing the package:

    python web.py
    python web.py --port 9000 --no-browser
"""

from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    from bridge.webapp.server import main as run_server

    return run_server()


if __name__ == "__main__":
    raise SystemExit(main())
