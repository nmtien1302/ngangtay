"""Types that every module shares."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from PIL import Image


def home_folder() -> Path:
    """Where skills and the agent's browser profile are kept."""
    return Path(os.environ.get("NGANGTAY_HOME") or Path.home() / ".ngangtay")


def shared_files() -> Path:
    """The only folder whose files the agent can read into a program or give to a web page."""
    return home_folder() / "files"


class Computer(Protocol):
    size: tuple[int, int]
    """Width and height of the screenshots, which is also the coordinate space of actions."""
    scale: float
    """Screenshot pixels per real screen pixel. A skill uses it on a screen of another size."""
    opens_pages: bool
    """Whether `perform` knows "open", which loads a web address."""

    def screenshot(self) -> Image.Image: ...

    def zoom(self, region: tuple[int, int, int, int]) -> Image.Image: ...

    def perform(self, name: str, args: dict[str, Any]) -> str | None:
        """Run an action, and return anything the model should know that the screen won't show."""

    def close(self) -> None: ...


class Surface(Protocol):
    """A screen whose controls can be found by role and name: a web page, or the windows of an app.

    `execution.program.Engine` needs nothing else, so a new kind of screen is one class with these
    members. The questions that `ask` answers are listed in docs/ARCHITECTURE.md.
    """

    native: list[str]
    """Messages of dialogs that the system itself showed since this list was last emptied."""
    address: str
    """Where the program is now, for the person who is asked for permission."""

    gone: bool
    """The window was closed, so this object can't be used any more."""

    def ask(self, question: str, *args: Any) -> Any:
        """Answer a question about the controls, such as "locate", "read" or "see".

        "about" and "keyPresses" tell the permission gate what a press would really do.
        """

    def click(self, x: float, y: float, count: int = 1) -> None: ...

    def move(self, x: float, y: float) -> None: ...

    def insert(self, text: str) -> None: ...

    def key(self, combo: str) -> None: ...

    def set_files(self, ref: str, paths: list[str]) -> None: ...

    def address_of(self, address: str) -> str:
        """The address in full, as `goto` would open it. Raises when it is not one that may be opened."""

    def goto(
        self, address: str, seconds: float | None, again: bool, old_page: float | None
    ) -> dict[str, Any]:
        """Open an address, wait for it, and return what was unusual. `again` False: never twice."""

    def ready(self, quiet: float, longest: float) -> None:
        """Wait until nothing has changed for `quiet` seconds, at most `longest`."""

    def waiting_for_server(self) -> bool: ...

    def just_answered(self, within: float) -> bool: ...

    def close(self) -> None: ...


class ActionError(Exception):
    """The action could not run. The message goes back to the model."""


class SurfaceError(ActionError):
    """The surface could not do what was asked, or is gone."""

    reason = "browser"
    """The fixed word that tells the model what kind of problem this is."""


class UserTakeover(ActionError):
    """The person moved the mouse, so the agent must let go."""
