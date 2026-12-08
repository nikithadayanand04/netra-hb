"""NETRA Hb landing page and anaemia screening workspace."""

from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[1]
if str(BASE / "src") not in sys.path:
    sys.path.insert(0, str(BASE / "src"))

from anaemia.main import run

run()
