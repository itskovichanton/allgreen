"""Container entry: render config.yml, then start the service."""

import os
import runpy
import sys
from pathlib import Path

SERVICE = os.environ["SERVICE"]
ROOT = Path("/opt/allgreen")
os.chdir(ROOT / SERVICE)
sys.path.insert(0, str(ROOT / "deploy"))
from render_config import main as render  # noqa: E402

sys.argv = ["render_config.py", SERVICE, str(ROOT / SERVICE / "config.yml")]
render()
runpy.run_path(str(ROOT / SERVICE / "main.py"), run_name="__main__")
