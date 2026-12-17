import sys
from pathlib import Path

# The feature's modules sit one folder up and import each other by plain name, as when run as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
