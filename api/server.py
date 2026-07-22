"""API entry point.

Importing a slice is what registers its routes, so the import list below is the
whole wiring. Slices never import each other.

    python api/server.py [port]
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "slices"))

import shared  # noqa: E402

import anomalies  # noqa: E402,F401
import metrics  # noqa: E402,F401
import pipeline  # noqa: E402,F401

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.getenv("API_PORT", "8787"))
    shared.serve(port=port)
