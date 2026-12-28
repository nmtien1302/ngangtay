"""Looks through everything that would be published: python scripts/pre_release_check.py

    python scripts/pre_release_check.py                  this folder; exit code 0 only when nothing was found
    python scripts/pre_release_check.py --self-test      plants one bad sample per rule in a temporary folder; all must be caught
    python scripts/pre_release_check.py --path FOLDER    another folder, such as one with logs or a planted sample
    python scripts/pre_release_check.py --name WORD      also forbid this word (repeatable), such as a person's name
    python scripts/pre_release_check.py --final          also fail on numbers, links or videos that are still pending

It looks for keys and passwords, paths of one computer, the names of this computer and of its user, email addresses, IP
addresses, and a LICENSE that is missing or doesn't match the package. Archives are opened. Findings show the place and a
shortened text, never the whole secret. It needs only Python 3.11, and runs the same on Windows, Linux and macOS.

It can't judge pictures and videos: they are listed, for a person to look at."""

import argparse
import getpass
import io
import ipaddress
import os
import pathlib
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPOSITORY = "https://github.com/nmtien1302/ngangtay"
"""Meant to be public. Only this exact address is allowed: the user name in it is still a finding anywhere else."""
HOLDER = "NgangTay contributors"
NOT_SHIPPED = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "dist", "build"}
"""Folders that .gitignore keeps out. In a git repository, git itself says what is shipped."""
LOOK_AT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".webm", ".mov", ".pdf"}
PENDING = "ĐANG" + " CHỜ"
COMMON = {
    "user",
    "root",
    "admin",
    "administrator",
    "runner",
    "home",
    "ubuntu",
    "localhost",
    "vm",
    "runsc",
    "desktop",
    "pc",
}
"""Names that say nothing about anybody. They would only match ordinary words."""

SECRETS = {
    "private key": r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY",
    "AWS key": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "AI service key": r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}",
    "Google key": r"\bAIza[0-9A-Za-z_-]{35}",
    "Slack token": r"\bxox[abprs]-[0-9A-Za-z-]{10,}",
    "Hugging Face token": r"\bhf_[A-Za-z0-9]{30,}",
    "PyPI token": r"\bpypi-[A-Za-z0-9_-]{30,}",
    "signed token": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.",
    "sign-in in an address": r"\b[a-z][a-z0-9+.-]*://[^\s/:@'\"]+:[^\s/@'\"]+@",
    "password or key in text": r"(?i)\b(?:password|passwd|mat_khau|api[_-]?key|secret|access[_-]?token)\b[\"']?\s*[:=]\s*[\"'][^\"'\s$<{]{6,}[\"']",
}
PATHS = {
    "path on a Windows drive": r"(?<![A-Za-z0-9])[A-Za-z]:(?:\\{1,2}(?!n\")|/(?!/))(?=[^\s\"'\\/])",
    "home folder": r"(?<![\w.])/(?:home|Users)/[A-Za-z0-9._-]+",
    "network share": r"(?<![\\\w])\\\\[A-Za-z0-9._-]{2,}\\[A-Za-z0-9$._-]{2,}\\",
}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")
IP = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
SAMPLE_DOMAINS = {"example.com", "example.org", "example.net"}
"""Reserved for examples. The test suite also uses two made-up one-word addresses, listed in SAMPLE_EMAILS."""
SAMPLE_EMAILS = {("tests", "a@" + "a.com"), ("tests", "a.com@" + "evil.com")}


def own_names() -> dict[str, str]:
    """This computer and its user. They are read when the check runs, so they are never written in this file."""
    found = {}
    for what, get in (("user name", getpass.getuser), ("home folder name", lambda: pathlib.Path.home().name),
                      ("computer name", platform.node), ("computer name ", lambda: os.environ.get("COMPUTERNAME", ""))):  # fmt: skip
        try:
            name = get().split(".")[0].strip()
        except (OSError, KeyError, ImportError):
            continue
        if len(name) >= 3 and name.lower() not in COMMON:
            found[name] = what.strip()
    return found


def shipped(folder: pathlib.Path) -> list[pathlib.Path]:
    if (folder / ".git").exists():
        listed = subprocess.run(
            [
                "git",
                "-C",
                str(folder),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            check=True,
        )
        return sorted(
            p
            for name in listed.stdout.decode("utf-8").split("\0")
            if name and (p := folder / name).is_file()
        )
    return sorted(
        p
        for p in folder.rglob("*")
        if p.is_file() and not NOT_SHIPPED.intersection(p.relative_to(folder).parts)
    )


def pieces(name: str, data: bytes, depth: int = 0):
    """The file itself, and what is inside when it is an archive."""
    yield name, data
    if depth > 2:
        return
    if zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as box:
            for item in box.infolist():
                if not item.is_dir():
                    yield from pieces(f"{name} > {item.filename}", box.read(item), depth + 1)
    elif name.endswith((".tar.gz", ".tgz", ".tar")):
        with tarfile.open(fileobj=io.BytesIO(data)) as box:
            for item in box.getmembers():
                if item.isfile():
                    yield from pieces(
                        f"{name} > {item.name}", box.extractfile(item).read(), depth + 1
                    )


def texts(data: bytes):
    """Windows tools often write UTF-16, where a plain search would find nothing."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        yield data.decode("utf-16", "replace")
        return
    yield data.decode("utf-8", "replace")
    if b"\0" in data:
        yield data.decode("utf-16-le", "replace")


def short(text: str) -> str:
    text = text.strip()
    return text if len(text) <= 6 else f"{text[:4]}...({len(text)} characters)"


def by_chance(name: str, rule: str, line: str, end: int) -> bool:
    """The data of a picture holds any three bytes sooner or later. There, a drive needs a readable path behind it."""
    return (
        rule == "path on a Windows drive"
        and pathlib.PurePosixPath(name).suffix.lower() in LOOK_AT
        and not re.match(r"[\w .()-]{3}", line[end:], re.ASCII)
    )


def look(name: str, text: str, names: dict[str, str]):
    """Every finding in one text: (rule, line number, shortened text)."""
    text = re.sub(re.escape(REPOSITORY) + r"(?:\.git)?(?![\w-])", "", text)
    for number, line in enumerate([name, *text.splitlines()]):  # Line 0 is the name of the file.
        for rule, pattern in {**SECRETS, **PATHS}.items():
            for hit in re.finditer(pattern, line):
                if not by_chance(name, rule, line, hit.end()):
                    yield rule, number, short(hit[0])
        for hit in EMAIL.finditer(line):
            sample = (
                hit[1].lower() in SAMPLE_DOMAINS or (name.split("/")[0], hit[0]) in SAMPLE_EMAILS
            )
            if not sample:
                yield "email address", number, short(hit[0])
        for hit in IP.finditer(line):
            try:
                address = ipaddress.ip_address(hit[0])
            except ValueError:
                continue
            if not (address.is_loopback or address.is_unspecified):
                yield "IP address", number, short(hit[0])
        for word, what in names.items():
            if re.search(rf"(?<![^\W_]){re.escape(word)}(?![^\W_])", line, re.IGNORECASE):
                yield what, number, short(word)


def licence(folder: pathlib.Path):
    try:
        text = (folder / "LICENSE").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        yield "LICENSE is missing or can't be read"
        return
    if not text.startswith("MIT License") or "WITHOUT WARRANTY OF ANY KIND" not in text:
        yield "LICENSE is not the MIT text"
    if not re.search(rf"^Copyright \(c\) 20\d\d {re.escape(HOLDER)}$", text, re.MULTILINE):
        yield "LICENSE does not name the copyright holder"
    try:
        project = tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    except (OSError, KeyError, ValueError):
        yield "pyproject.toml is missing or can't be read"
        return
    if project.get("license") != "MIT":
        yield "pyproject.toml does not say MIT"
    if project.get("urls", {}).get("Repository") != REPOSITORY:
        yield "pyproject.toml does not hold the address of the repository"


def check(
    folder: pathlib.Path, extra: list[str], final: bool = False, release: bool = True
) -> list[tuple[str, str]]:
    """All findings as (rule, where). `release` False: a folder of samples or logs, which needs no LICENSE."""
    names = {**own_names(), **{word: "forbidden name" for word in extra}}
    files, found, pending, see = shipped(folder), [], [], []
    for path in files:
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            found.append(("link to another file", name))
            continue
        if path.suffix.lower() in LOOK_AT:
            see.append(name)
        for inner, data in pieces(name, path.read_bytes()):
            once = set()
            for text in texts(data):
                for rule, number, hit in look(inner, text, names):
                    if (rule, number, hit) not in once:
                        once.add((rule, number, hit))
                        found.append((rule, f"{inner}:{number}  {hit}"))
                if PENDING in text and not inner.endswith(".py"):
                    pending.append(inner)
    if release:
        found += [("license", problem) for problem in licence(folder)]
    if final:
        found += [("still pending", name) for name in dict.fromkeys(pending)]
    print(
        f"Looked at {len(files)} files in {folder.name}, for {len(SECRETS)} kinds of secrets, {len(PATHS)} kinds of paths, email and IP addresses,"
    )
    print(
        f"and {len(names)} names ({', '.join(sorted(set(names.values()))) or 'none to look for on this computer'})."
    )
    for name in see:
        print(f"LOOK YOURSELF  {name}")
    for name in dict.fromkeys(pending) if not final else ():
        print(f"PENDING        {name}")
    for rule, where in found:
        print(f"FOUND          {rule}: {where}")
    print("CLEAN: nothing found" if not found else f"NOT CLEAN: {len(found)} found")
    return found


def self_test() -> int:
    """The samples are put together from parts, so that this file itself stays clean."""
    bs, letters = "\\", "Ab3" * 14
    bad = {
        "private key": "-----BEGIN " + "RSA PRIVATE KEY-----",
        "AWS key": "AK" + "IA" + "ABCDEFGH12345678",
        "GitHub token": "gh" + "p_" + letters[:36],
        "AI service key": "sk" + "-ant-" + letters[:30],
        "Google key": "AI" + "za" + letters[:35],
        "Slack token": "xo" + "xb-" + "1234567890ab",
        "Hugging Face token": "h" + "f_" + letters[:34],
        "PyPI token": "py" + "pi-" + letters[:40],
        "signed token": "ey" + "J" + letters[:12] + ".ey" + "J" + letters[:12] + ".x",
        "sign-in in an address": "https" + "://me:hidden" + "@example.com/",
        "password or key in text": "pass" + 'word = "' + 'correct-horse"',
        "path on a Windows drive": "D" + ":" + bs + "work" + bs + "a.txt",
        "home folder": "/ho" + "me/somebody/x",
        "network share": bs * 2 + "server" + bs + "share" + bs + "x",
        "email address": "somebody" + "@" + "company.vn",
        "IP address": '"origin": "' + ".".join(["203", "113", "7", "9"]) + '"',  # noqa: FLY002
        "forbidden name": "made by Planted" + "Name today",
    }
    variants = {
        "in JSON": (
            "path on a Windows drive",
            ('"C' + ":" + bs * 2 + "Users" + bs * 2 + 'x"').encode(),
        ),
        "with /": ("path on a Windows drive", ("C" + ":/Us" + "ers/x").encode()),
        "UTF-16": ("email address", bad["email address"].encode("utf-16")),
    }
    box = io.BytesIO()
    with zipfile.ZipFile(box, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("inside.txt", bad["GitHub token"])
    variants["in a zip"] = ("GitHub token", box.getvalue())
    missed = []
    good_text = (
        "https"
        + "://example.com/a?b=c, version 0.7.0, an@example.com, 127.0.0.1:8080, 12:30, "
        + REPOSITORY
    )
    for title, rule, data in [
        *((r, r, t.encode()) for r, t in bad.items()),
        *((f"{r}, {t}", r, d) for t, (r, d) in variants.items()),
    ]:
        hits = {
            h[0]
            for inner, part in pieces("sample.log", data)
            for text in texts(part)
            for h in look(inner, text, {"Planted" + "Name": "forbidden name"})
        }
        print("caught" if rule in hits else "MISSED", title)
        missed += [title] if rule not in hits else []
    with tempfile.TemporaryDirectory() as empty:
        problems = list(licence(pathlib.Path(empty)))
        print("caught" if problems else "MISSED", "no LICENSE")
        missed += [] if problems else ["no LICENSE"]
        pathlib.Path(empty, "sample.log").write_text("\n".join(bad.values()), encoding="utf-8")
        whole = subprocess.run(
            [sys.executable, __file__, "--path", empty, "--name", "Planted" + "Name"],
            check=False,
            capture_output=True,
        )
        print(
            "caught" if whole.returncode == 1 else "MISSED",
            f"the whole command on a folder of bad samples: exit code {whole.returncode}",
        )
        missed += [] if whole.returncode == 1 else ["exit code"]
        person, computer = "Planted" + "User", "Planted" + "Computer"
        pathlib.Path(empty, "sample.log").write_text(f"{person} on {computer}", encoding="utf-8")
        said = subprocess.run([sys.executable, __file__, "--path", empty], check=False, capture_output=True,
                              env={**os.environ, "LOGNAME": person, "USER": person, "USERNAME": person, "COMPUTERNAME": computer}).stdout.decode("utf-8")  # fmt: skip
        for what in ("user name", "computer name"):
            print("caught" if f"FOUND          {what}:" in said else "MISSED", what)
            missed += [] if f"FOUND          {what}:" in said else [what]
    drive = "D" + ":" + bs
    noted = {h[0] for h in look("sample.png", "\ufffd\1" + drive + "work" + bs + "a.png\ufffd", {})}
    print("caught" if noted else "MISSED", "path on a Windows drive, in the data of a picture")
    missed += [] if noted else ["picture"]
    false = [
        *look("sample.log", good_text, {}),
        *look("sample.gif", "\ufffd" + drive + "q\ufffd\1", {}),
    ]
    print("ok" if not false else "FALSE ALARM", "harmless text", *false)
    print("SELF-TEST PASSED" if not missed and not false else "SELF-TEST FAILED")
    return 0 if not missed and not false else 1


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--path", type=pathlib.Path)
    p.add_argument("--name", action="append", default=[])
    p.add_argument("--final", action="store_true")
    p.add_argument("--self-test", action="store_true")
    a = p.parse_args()
    if a.self_test:
        return self_test()
    folder = (a.path or ROOT).resolve()
    if not folder.is_dir():
        raise SystemExit("--path must be a folder")
    return 1 if check(folder, a.name, a.final, release=a.path is None) else 0


if __name__ == "__main__":
    sys.exit(main())
