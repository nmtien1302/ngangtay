"""Command line."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from pathlib import Path

from . import adapters
from .bench import report
from .bench.serve import Session
from .bench.tasks import KINDS, make
from .execution.skills import SkillStore


def _computer(args):
    try:
        if args.computer == "local":
            return adapters.connect(stop_on_takeover=not getattr(args, "ignore_mouse", False))
        return adapters.connect(args.computer)
    except Exception as error:  # noqa: BLE001 - each system fails with its own error type
        sys.exit(f"Can't control this screen: {error}\nSee 'Supported systems' in the README.")


def _serve(args) -> None:
    programs = args.computer in adapters.surface_names() and not args.pixels
    if args.ask == "dialog":
        if sys.platform != "win32":
            sys.exit("--ask dialog shows a window of Windows, so it works on Windows only")
        if not programs:
            sys.exit("--ask dialog doesn't go with --pixels or --computer local: they don't ask")
    opened = []

    def open_computer():
        opened.append(_computer(args))
        return opened[-1]

    def open_surface():
        opened.append(adapters.surface(args.computer, args.folder))
        return opened[-1]

    def leave(*_) -> None:
        """Let go of keys and end at once, even in the middle of an action."""
        for computer in opened:
            computer.close()
        os._exit(0)

    signal.signal(signal.SIGTERM, leave)
    try:
        if programs:
            from .planning.program_server import build
            from .safety.box import Box
            from .safety.tiers import only_sends, site_of

            for origin, name in args.allow:
                site = site_of(origin)
                if (
                    not site.startswith(("http://", "https://"))
                    or origin.rstrip("/").lower() != site
                ):
                    sys.exit(
                        f"--allow {origin}: give the origin alone, such as https://example.com"
                    )
                if not only_sends(name):
                    print(f'--allow "{name}" has no effect: it is not a button that only sends or posts, '
                          "so it is asked about every time", file=sys.stderr)  # fmt: skip
            build(
                open_surface,
                args.allow,
                windows=args.computer == "windows",
                box=Box if args.ask == "dialog" else None,
            ).run("stdio")
        else:
            from .planning.mcp_server import build

            build(open_computer, SkillStore(), args.allow_risky).run("stdio")
    finally:
        leave()


def _skills(args) -> None:
    store = SkillStore()
    if args.forget:
        found = [p for p, _ in store.all() if p.stem == args.forget]
        if not found:
            sys.exit("No such skill.")
        found[0].unlink()
        return
    for path, skill in store.all():
        given = [f"{k}=…" for k in skill.slots] + [f"{k}={v}" for k, v in skill.fixed.items()]
        print(f"{path.stem}  {len(skill.steps):3} steps  {skill.goal}  {' '.join(given)}")


def _time(args) -> None:
    for kind in args.task or KINDS:
        for seed in range(args.seed, args.seed + args.runs):
            session = Session(make(kind, seed, args.hard))
            session.open(args.browser)
            print(f"{kind}, seed {seed}: press “Bắt đầu” on the page. The clock starts there.")
            try:
                result = session.wait()
            finally:
                session.close()
            row = {
                "task": kind + ("-hard" if args.hard else ""),
                "seed": seed,
                "who": args.who,
                **vars(result),
            }
            report.append(args.out, row)
            print(f"  {'passed' if result.passed else 'FAILED'} in {result.seconds} s")
    print(report.table(report.load(args.out)))


def _selftest(args) -> None:
    from .bench.selftest import run

    computer = _computer(args)
    try:
        rows = run(computer, args.browser)
    finally:
        computer.close()
    sys.exit(0 if all(r["passed"] for r in rows) else 1)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ngangtay", description=__doc__)
    commands = parser.add_subparsers(required=True)

    p = commands.add_parser("serve", help="run the MCP server that an AI app connects to")
    p.add_argument("--allow-risky", action="store_true", help="don't block risky actions")
    p.add_argument("--ignore-mouse", action="store_true", help="don't stop when you move the mouse")
    p.add_argument(
        "--computer",
        default="browser",
        help='"browser" (default): the AI gets a window of its own. "windows": Notepad, '
        'File Explorer and, to look only, Settings. "local": this screen and mouse',
    )
    p.add_argument(
        "--allow",
        action="append",
        default=[],
        nargs=2,
        metavar=("ORIGIN", "NAME"),
        help="a button that only sends or posts, and the one site where it may be pressed without "
        "asking you, such as https://example.com. All else is asked about, whatever is allowed here",
    )
    p.add_argument(
        "--ask",
        choices=("app", "dialog"),
        default="app",
        help='where you are asked for permission. "app" (default): in the AI app. "dialog": in a '
        "Yes/No window of Windows, for AI apps that don't show the question",
    )
    p.add_argument(
        "--folder",
        type=Path,
        help="with --computer windows: the only folder whose files may be shown and changed",
    )
    p.add_argument(
        "--pixels", action="store_true", help="work from screenshots, for pages such as drawings"
    )
    p.set_defaults(run=_serve)

    p = commands.add_parser("skills", help="list the learned skills")
    p.add_argument("--forget", metavar="ID")
    p.set_defaults(run=_skills)

    p = commands.add_parser("time", help="time a person or an agent on the practice tasks")
    p.add_argument("--who", default=report.HUMAN, help="name for the table (default: human)")
    p.add_argument("--task", action="append", choices=KINDS)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--hard", action="store_true", help="slow page and a surprise popup")
    p.add_argument("--out", type=Path, default=Path("results/times.jsonl"))
    p.add_argument("--browser", help="command that opens a URL (default: your browser)")
    p.set_defaults(run=_time)

    p = commands.add_parser("selftest", help="check mouse, keyboard and replay, without any AI")
    p.add_argument("--browser", help="command that opens a URL (default: your browser)")
    p.add_argument("--computer", default="local", help="adapter (default: this computer)")
    p.set_defaults(run=_selftest)

    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    main()
