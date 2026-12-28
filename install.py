"""One command installs NgangTay into .venv in this folder: python install.py

It needs Python 3.11 or newer and a network connection to PyPI. It changes nothing outside this folder."""

import pathlib
import subprocess
import sys
import venv

ROOT = pathlib.Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def main() -> None:
    if sys.version_info < (3, 11):  # noqa: UP036
        raise SystemExit(
            f"Python 3.11 or newer is needed. This is {sys.version.split()[0]}: https://www.python.org/downloads/"
        )
    if not PYTHON.exists():
        print("Creating .venv ...", flush=True)
        venv.create(ROOT / ".venv", with_pip=True)
    print("Installing (download about 85 MB, 300 to 400 MB on disk) ...", flush=True)
    pip = [str(PYTHON), "-m", "pip", "install", "--quiet", "--disable-pip-version-check"]
    # A plain "install ." keeps an older copy when only the source changed and the version did not.
    subprocess.run([*pip, str(ROOT)], check=True)
    subprocess.run([*pip, "--force-reinstall", "--no-deps", str(ROOT)], check=True)
    subprocess.run(
        [
            str(PYTHON),
            "-c",
            "import ngangtay, ngangtay.khuon.chay; print('Installed ngangtay', ngangtay.__version__)",
        ],
        check=True,
        cwd=ROOT / "scripts",
    )
    print("Next: python scripts/smoke_test.py")


if __name__ == "__main__":
    main()
