"""Shared Rich components for the RE:EXIST terminal."""

from __future__ import annotations

import os
import sys
from typing import IO, cast
from unicodedata import category

from rich import box
from rich.console import Console, RenderableType
from rich.panel import Panel
from rich.table import Column, Table
from rich.text import Text
from rich.theme import Theme

THEME = Theme(
    {
        "brand": "#ab96db",
        "afterlife": "#e0aa53",
        "beforelife": "#72cddd",
        "success": "green",
        "partial": "yellow",
        "error": "red",
        "muted": "#8b909d",
    }
)

_STATUS_STYLES = {
    "running": "brand",
    "in_progress": "brand",
    "completed": "success",
    "partial": "partial",
    "failed": "error",
    "cancelled": "partial",
}


class _TerminalStream:
    """Display unrepresentable characters as escapes on legacy encodings."""

    def __init__(self, target: IO[str], encoding: str) -> None:
        self._target = target
        self.encoding = encoding

    def write(self, value: str) -> int:
        encoded = value.encode(self.encoding, errors="backslashreplace")
        self._target.write(encoded.decode(self.encoding))
        return len(value)

    def flush(self) -> None:
        if not self._target.closed:
            self._target.flush()

    def isatty(self) -> bool:
        return self._target.isatty()

    def fileno(self) -> int:
        return self._target.fileno()


def make_console(
    *, stderr: bool = False, file: IO[str] | None = None, width: int | None = None
) -> Console:
    """Build a console for the current stream and terminal capabilities."""
    output: IO[str] = file if file is not None else (sys.stderr if stderr else sys.stdout)
    encoding: str = getattr(output, "encoding", None) or "utf-8"
    stream = output
    if not encoding.lower().startswith("utf"):
        # Rich uses the write, flush, and terminal capability methods on its output stream.
        stream = cast(IO[str], _TerminalStream(output, encoding))
    no_color = "NO_COLOR" in os.environ
    return Console(
        file=stream,
        width=width,
        theme=THEME,
        markup=False,
        emoji=False,
        highlight=False,
        force_terminal=None if output.isatty() else False,
        color_system=None if no_color else "auto",
        no_color=no_color,
    )


def terminal_text(value: str) -> str:
    """Escape control and formatting characters before terminal rendering."""
    return "".join(
        f"\\u{ord(char):04x}" if category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"} else char
        for char in value
    )


def text(value: object, *, style: str = "") -> Text:
    """Render a value literally with an optional trusted style."""
    return Text(terminal_text(str(value)), style=style)


def summary_text(summary: str) -> Text:
    """Keep paragraph separators while escaping controls within each line."""
    return Text("\n").join(text(line) for line in summary.split("\n"))


def status_text(status: str) -> Text:
    """Use readable state labels with color as a secondary indicator."""
    return text(status.replace("_", " "), style=_STATUS_STYLES.get(status, "muted"))


def panel(console: Console, content: RenderableType, title: str, *, accent: str = "brand") -> Panel:
    """Frame a section with a compact left-aligned title."""
    return Panel(
        content,
        title=text(title),
        title_align="left",
        border_style=accent,
        box=box.ROUNDED if console.is_terminal and not console.options.ascii_only else box.ASCII,
        expand=False,
    )


def table(console: Console, *headers: str) -> Table:
    """Create a compact table with consistent headers and spacing."""
    return Table(
        *(Column(header=text(header)) for header in headers),
        header_style="bold",
        border_style="muted",
        box=box.SIMPLE if console.is_terminal and not console.options.ascii_only else box.ASCII,
        padding=(0, 1),
        highlight=False,
    )


def fields(*rows: tuple[str, RenderableType]) -> Table:
    """Lay out labelled values in a wrapping, borderless grid."""
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="muted", ratio=1)
    grid.add_column(ratio=3)
    for label, value in rows:
        grid.add_row(text(label), value)
    return grid
