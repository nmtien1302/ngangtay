"""Proves an installation: python scripts/smoke_test.py

It needs Chrome, Edge or Chromium, and no AI. All pages are on this computer, the browser is hidden, and the person's answer
is simulated, so this does not test the real permission window: `python khuon.py thu` does. Exit code 0 only when every check
passed. Two checks send wrong data on purpose, to show that the grader notices."""

import contextlib
import io
import pathlib
import platform
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
WANTED = {
    "custname": "Nguyen Van Thu",
    "custtel": "0900000000",
    "size": "medium",
    "topping": "bacon",
    "custemail": "",
    "comments": "",
}


def graded(received: list[dict], wanted: dict) -> bool:
    """Exactly one form reached the server, and it holds what was asked for and nothing else."""
    return len(received) == 1 and {k: v for k, v in received[0].items() if v} == {
        k: v for k, v in wanted.items() if v
    }


def checks(home: str):
    from ngangtay.khuon import chay, trang_thu
    from ngangtay.khuon.__main__ import main

    asked: list[str] = []

    def person(answer: str):
        def reply(text: str) -> str:
            asked.append(text)
            return answer

        return reply

    def khuon(*args: str, yes: bool) -> int:
        chay.hoi = person("yes" if yes else "no")
        asked.clear()
        trang_thu.DA_NHAN.clear()
        said = io.StringIO()
        said.reconfigure = lambda **_: None
        with contextlib.redirect_stdout(said):
            code = main([*args, "--an"])
        return code or 0

    with trang_thu.may_chu() as site:
        kho = ("--kho", home)
        fields = (
            "--o",
            "Customer name=Nguyen Van Thu",
            "--o",
            "Telephone=0900000000",
            "--o",
            "Pizza Size=Medium",
            "--o",
            "Bacon=co",
        )
        code = khuon(
            *kho,
            "tao",
            "thu",
            site + "/forms/post",
            "--nut",
            "Submit order",
            "--gia-tri",
            yes=False,
        )
        yield (
            "a template is written from a page, without AI",
            code == 0 and (pathlib.Path(home) / "thu.json").exists(),
        )
        code = khuon(*kho, "chay", "thu", *fields, "--nut", "Submit order", yes=True)
        yield (
            "a yes sends the form once, with the right values",
            code == 0 and graded(trang_thu.DA_NHAN, WANTED),
        )
        yield "every choice and the send were asked about", len(asked) == 3
        code = khuon(*kho, "chay", "thu", *fields, "--nut", "Submit order", yes=False)
        yield "a no sends nothing", code == 1 and not trang_thu.DA_NHAN
        code = khuon(*kho, "chay", "thu", "--o", "Customer name=Nguyen Van Thu", yes=True)
        yield "without --nut nothing is pressed", code == 0 and not asked and not trang_thu.DA_NHAN
        code = khuon(*kho, "chay", "thu", "--o", "Address=1", "--nut", "Submit order", yes=True)
        yield (
            "an unknown field stops before the page is touched",
            code == 2 and not trang_thu.DA_NHAN,
        )
        wrong = [x.replace("0900000000", "0900000009") for x in fields]
        khuon(*kho, "chay", "thu", *wrong, "--nut", "Submit order", yes=True)
        yield (
            "WRONG ON PURPOSE: a wrong phone number is noticed",
            len(trang_thu.DA_NHAN) == 1 and not graded(trang_thu.DA_NHAN, WANTED),
        )
        khuon(*kho, "chay", "thu", *fields[2:], "--nut", "Submit order", yes=True)
        yield (
            "WRONG ON PURPOSE: a missing name is noticed",
            len(trang_thu.DA_NHAN) == 1 and not graded(trang_thu.DA_NHAN, WANTED),
        )


def run() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import ngangtay

    print(
        f"ngangtay {ngangtay.__version__}, Python {platform.python_version()}, {platform.system()} {platform.release()}"
    )
    good = total = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        for name, passed in checks(home):
            total += 1
            good += passed
            print("PASS" if passed else "FAIL", name, flush=True)
    print(f"{good}/{total} checks passed")
    return 0 if good == total == 8 else 1


if __name__ == "__main__":
    try:
        import ngangtay.khuon  # noqa: F401
    except ImportError:
        if not PYTHON.exists() or pathlib.Path(sys.executable) == PYTHON:
            raise SystemExit("Not installed yet. Run: python install.py") from None
        sys.exit(subprocess.call([str(PYTHON), __file__]))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:
        import os

        os.environ["KHUON_HOME"] = own  # Not the person's own templates and browser profile.
        sys.exit(run())
