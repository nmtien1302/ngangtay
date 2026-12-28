"""Computers that NgangTay can control.

`local` is this computer's screen, with its real mouse and keyboard. `browser` is a browser window
of the agent's own, with its own cursor, which leaves the mouse and keyboard to the person. Another
package adds one, such as a virtual machine, with an entry point:

    [project.entry-points."ngangtay.computers"]
    my-vm = "my_package:MyComputer"

It is called with no arguments and returns an object that has everything in `core.Computer`.

A computer whose controls can be found by role and name is also a surface, and then programs run on
it (`execution.program`). There are two: `browser`, and `windows` for a few Windows apps. Another
package adds one with the group "ngangtay.surfaces", and returns a `core.Surface`.
"""

from __future__ import annotations

from importlib.metadata import entry_points
from pathlib import Path

from ..core import Computer, Surface, shared_files

GROUP = "ngangtay.computers"
SURFACES = "ngangtay.surfaces"


def names() -> list[str]:
    return ["local", "browser", *sorted(point.name for point in entry_points(group=GROUP))]


def connect(name: str = "local", **options) -> Computer:
    if name == "local":
        from .local import LocalComputer

        return LocalComputer(**options)
    if name == "browser":
        from .browser import BrowserComputer

        return BrowserComputer(**options)
    for point in entry_points(group=GROUP, name=name):
        return point.load()()
    raise ValueError(f"No computer is called {name!r}. Known: {', '.join(names())}.")


def surface_names() -> list[str]:
    return ["browser", "windows", *sorted(p.name for p in entry_points(group=SURFACES))]


def surface(name: str = "browser", folder: Path | None = None) -> Surface:
    """`folder` is the only one whose files `windows` may show and change."""
    if name == "browser":
        from .web import WebSurface

        return WebSurface()
    if name == "windows":
        from .uia.surface import WindowsSurface

        return WindowsSurface(folder or shared_files())
    for point in entry_points(group=SURFACES, name=name):
        return point.load()()
    raise ValueError(f"No surface is called {name!r}. Known: {', '.join(surface_names())}.")
