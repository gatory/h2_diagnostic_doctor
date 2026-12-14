import sys
from pathlib import Path

# The socialize modules are run as scripts (`uv run python features/socialize/terminal.py`), not as a package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
