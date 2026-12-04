"""Independent CLI entrypoint for the ICT job scraping subsystem."""

from __future__ import annotations

from pathlib import Path
import sys

_SRC_DIR = str(Path(__file__).resolve().parents[1] / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from scraper.collector import main

if __name__ == "__main__":
    main()
