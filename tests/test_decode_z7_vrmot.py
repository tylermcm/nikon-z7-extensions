"""Unit-suite entry (python -m unittest discover -s tests) for tools/test_z7_vrmot.py:
the Z7VRMOT.DAT decoder and the Gyroflow IBIS converter (MIT)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from test_z7_vrmot import *  # noqa: E402,F401,F403  (its TestCase classes, listed in its __all__)
