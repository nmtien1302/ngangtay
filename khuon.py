"""Starts the installed `khuon` command without activating .venv: python khuon.py thu"""

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")

if __name__ == "__main__":
    if not PYTHON.exists():
        raise SystemExit("Not installed yet. Run: python install.py")
    sys.exit(subprocess.call([str(PYTHON), "-P", "-m", "ngangtay.khuon", *sys.argv[1:]]))
