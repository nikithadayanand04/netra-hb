"""Start the local Netra-Hb website with the active Python interpreter."""

import importlib.util
from pathlib import Path
import subprocess
import sys


PROJECT_ROOT = Path(__file__).resolve().parent


def main() -> int:
    if importlib.util.find_spec("streamlit") is None:
        print("Install the website dependencies in this interpreter first:", file=sys.stderr)
        print(f'"{sys.executable}" -m pip install -r "{PROJECT_ROOT / "requirements-app.txt"}"', file=sys.stderr)
        return 1

    command = [
        sys.executable, "-m", "streamlit", "run", "app/Home.py",
        "--server.address", "127.0.0.1", *sys.argv[1:],
    ]
    try:
        return subprocess.call(command, cwd=PROJECT_ROOT)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
