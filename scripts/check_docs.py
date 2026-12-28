"""Checks README.md, AGENTS.md, docs and skills against the package: python scripts/check_docs.py

Links lead to files that exist, documented commands and options exist, every SKILL.md has only `name` and `description` on
top, all files name the same version and license, and claims without a measurement behind them are absent."""

import json
import pathlib
import re
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORBIDDEN = (
    "nhanh hơn haiku",
    "nhanh ngang",
    "speed of a person",
    "faster than haiku",
    "apache",
    "wikipedia",
)


def problems():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = re.search(
        r'__version__ = "(.+)"', (ROOT / "src/ngangtay/__init__.py").read_text(encoding="utf-8")
    )[1]
    if project["version"] != version:
        yield f"pyproject.toml says {project['version']}, the package says {version}"
    skills = sorted((ROOT / "skills").glob("*/SKILL.md"))
    docs = [ROOT / "README.md", ROOT / "AGENTS.md", *sorted((ROOT / "docs").glob("*.md")), *skills]
    if not skills:
        yield "no skills"
    source = {
        "khuon": (ROOT / "src/ngangtay/khuon/__main__.py").read_text(encoding="utf-8"),
        "ngangtay": (ROOT / "src/ngangtay/cli.py").read_text(encoding="utf-8"),
    }
    for path in docs:
        name = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        for claim in FORBIDDEN:
            if claim in text.lower():
                yield f"{name}: says {claim!r}"
        for link in re.findall(r"\]\((?!https?:|#)([^)#]+)[^)]*\)", text):
            if not (path.parent / link).exists():
                yield f"{name}: the link {link} leads nowhere"
        for file in re.findall(r"\bpython (?!-)([\w./-]+\.py)", text):
            if not (ROOT / file).exists():
                yield f"{name}: {file} does not exist"
        for program, word, rest in re.findall(
            r"(?m)^ *(?:python )?(khuon|ngangtay)(?:\.py)? ([a-z]+)(.*)$",
            "\n".join(re.findall(r"```\w*\n(.*?)```", text, re.DOTALL)),
        ):
            if f'"{word}"' not in source[program]:
                yield f"{name}: `{program} {word}` does not exist"
            for option in re.findall(r"(?<!\S)(--[a-z-]+)", rest):
                if f'"{option}"' not in source[program]:
                    yield f"{name}: {program} has no option {option}"
        for block in re.findall(r"```json\n(.*?)```", text, re.DOTALL):
            try:
                json.loads(block)
            except ValueError as error:
                yield f"{name}: a JSON example can't be read: {error}"
    for path in skills:
        name = path.relative_to(ROOT).as_posix()
        top = re.match(r"---\n(.*?)\n---\n\s*\S", path.read_text(encoding="utf-8"), re.DOTALL)
        keys = dict(re.findall(r"(?m)^([\w-]+):\s*(.+)$", top[1])) if top else {}
        if list(keys) != ["name", "description"] or len(top[1].splitlines()) != 2:
            yield f"{name}: the top must hold `name` and `description`, one line each, and nothing else"
        elif keys["name"] != path.parent.name or not re.fullmatch(r"[a-z0-9-]{1,64}", keys["name"]):
            yield f"{name}: the name must be the name of its folder"
        elif len(keys["description"]) > 1024:
            yield f"{name}: the description is too long"
    for path in sorted((ROOT / "src/ngangtay/khuon/mau").glob("*.json")):
        template = json.loads(path.read_text(encoding="utf-8"))
        if (
            not template["dia_chi"].startswith("https://")
            or not template["o"]
            or not template["nut"]
        ):
            yield f"{path.name}: a template needs an https address, fields and a button"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    found = list(problems())
    print(*(f"PROBLEM {x}" for x in found), sep="\n", end="\n" if found else "")
    print("DOCS OK" if not found else f"{len(found)} problems")
    sys.exit(1 if found else 0)
