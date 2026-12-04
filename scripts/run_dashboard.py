"""Independent CLI launcher for the Streamlit analytics dashboard subsystem."""

from __future__ import annotations

from pathlib import Path
import sys

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = str(_PROJECT_ROOT / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)


def main() -> None:
    from streamlit.web import cli as stcli

    app_path = _PROJECT_ROOT / "src" / "dashboard" / "streamlit_app.py"
    sys.argv = ["streamlit", "run", str(app_path), *sys.argv[1:]]
    raise SystemExit(stcli.main())


if __name__ == "__main__":
    main()
