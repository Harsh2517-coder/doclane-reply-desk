"""pytest reads this file first. It lets the tests import the main files from the folder above."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
