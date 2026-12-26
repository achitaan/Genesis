"""Tiled text panes on a character screen."""

import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

MIN_PANE_WIDTH = 6
MIN_PANE_HEIGHT = 3
FIRST_PANE = "main"


class CommandError(Exception):
    """A command failed; the message is shown to the user."""


# --------------------------------------------------------------------- layout


@dataclass(frozen=True)
class Area:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height


@dataclass(frozen=True)
class Leaf:
    name: str


@dataclass(frozen=True)
class Split:
    direction: str  # "right" or "down"
    percent: int  # share of the first half
    first: "Layout"
    second: "Layout"


# Layouts are immutable: an edit builds a new one, so that it can be checked
# before it replaces the current layout.
Layout = Leaf | Split


def pane_names(layout: Layout) -> Iterator[str]:
    """Pane names in tree order."""
    if isinstance(layout, Leaf):
        yield layout.name
    else:
        yield from pane_names(layout.first)
        yield from pane_names(layout.second)


def edit_layout(layout: Layout, edit: Callable[[Layout], Layout]) -> Layout:
    """Rebuild a layout, passing every part through `edit`, halves first."""
    if isinstance(layout, Split):
        first = edit_layout(layout.first, edit)
        second = edit_layout(layout.second, edit)
        layout = Split(layout.direction, layout.percent, first, second)
    return edit(layout)


def place_panes(layout: Layout, area: Area) -> dict[str, Area]:
    """The area of each pane, in tree order."""
    if isinstance(layout, Leaf):
        return {layout.name: area}
    if layout.direction == "right":
        width = area.width * layout.percent // 100
        first = Area(area.x, area.y, width, area.height)
        second = Area(area.x + width, area.y, area.width - width, area.height)
    else:
        height = area.height * layout.percent // 100
        first = Area(area.x, area.y, area.width, height)
        second = Area(area.x, area.y + height, area.width, area.height - height)
    return place_panes(layout.first, first) | place_panes(layout.second, second)


def overlap(start: int, end: int, other_start: int, other_end: int) -> int:
    return max(0, min(end, other_end) - max(start, other_start))


def shared_edge(area: Area, other: Area, way: str) -> int:
    """How many cells of `area`'s edge on side `way` the other area touches."""
    if way in ("left", "right"):
        touching = other.right == area.x if way == "left" else other.x == area.right
        length = overlap(area.y, area.bottom, other.y, other.bottom)
    else:
        touching = other.bottom == area.y if way == "up" else other.y == area.bottom
        length = overlap(area.x, area.right, other.x, other.right)
    return length if touching else 0


# ----------------------------------------------------------------------- text


@dataclass(frozen=True)
class Paragraph:
    words: list[str]
    is_bullet: bool


@dataclass
class Pane:
    title: str
    alignment: str = "left"
    scroll: int = 0
    paragraphs: list[Paragraph] = field(default_factory=list)


def wrap(words: list[str], width: int) -> list[list[str]]:
    """Distribute words over lines; words longer than a line are cut up."""
    pieces = [word[start : start + width] for word in words for start in range(0, len(word), width)]
    lines: list[list[str]] = []
    room = 0
    for piece in pieces:
        if lines and len(piece) + 1 <= room:
            lines[-1].append(piece)
            room -= len(piece) + 1
        else:
            lines.append([piece])
            room = width - len(piece)
    return lines


def justify(words: list[str], width: int) -> str:
    gaps = len(words) - 1
    if gaps == 0:
        return words[0].ljust(width)
    spaces, extra = divmod(width - sum(map(len, words)), gaps)
    line = words[0]
    for index, word in enumerate(words[1:]):
        line += " " * (spaces + (index < extra)) + word
    return line


def align(words: list[str], width: int, alignment: str, is_last: bool) -> str:
    """Join the words of a line and pad it to the width."""
    text = " ".join(words)
    match alignment:
        case "right":
            return text.rjust(width)
        case "center":
            left = (width - len(text)) // 2
            return (" " * left + text).ljust(width)
        case "justify" if not is_last:
            return justify(words, width)
        case _:
            return text.ljust(width)


def format_paragraph(paragraph: Paragraph, width: int, alignment: str) -> list[str]:
    text_width = width - 2 if paragraph.is_bullet else width
    wrapped = wrap(paragraph.words, text_width)
    lines = [
        align(words, text_width, alignment, is_last=index == len(wrapped) - 1)
        for index, words in enumerate(wrapped)
    ]
    if paragraph.is_bullet:
        lines = [("  " if index else "* ") + line for index, line in enumerate(lines)]
    return lines


def render_border(text: str, width: int, dash: str) -> str:
    text = text[: width - 4]
    return "+" + dash + text + dash * (width - 3 - len(text)) + "+"


def render_pane(pane: Pane, width: int, height: int, focused: bool) -> list[str]:
    inner_width, inner_height = width - 2, height - 2
    lines = [
        line
        for paragraph in pane.paragraphs
        for line in format_paragraph(paragraph, inner_width, pane.alignment)
    ]
    footer = ""
    visible = lines
    hidden_above = len(lines) - inner_height
    if hidden_above > 0:
        first = hidden_above - min(pane.scroll, hidden_above)
        visible = lines[first : first + inner_height]
        footer = f"{first + 1}-{first + inner_height}/{len(lines)}"
    visible = visible + [" " * inner_width] * (inner_height - len(visible))

    dash = "=" if focused else "-"
    return [
        render_border(pane.title, width, dash),
        *(f"|{line}|" for line in visible),
        render_border(footer, width, dash),
    ]


# ------------------------------------------------------------ argument parsing
# Each parser returns the value of a word, or raises ValueError if malformed.


def number(low: int, high: int) -> Callable[[str], int]:
    def parse(word: str) -> int:
        # No range goes beyond three digits.
        if not re.fullmatch(r"0|[1-9][0-9]{0,2}", word) or not low <= int(word) <= high:
            raise ValueError(word)
        return int(word)

    return parse


def choice(*options: str) -> Callable[[str], str]:
    def parse(word: str) -> str:
        if word not in options:
            raise ValueError(word)
        return word

    return parse


def new_pane(word: str) -> str:
    if not re.fullmatch(r"[a-z]{1,8}", word):
        raise ValueError(word)
    return word


def existing_pane(word: str) -> str:
    """Like `new_pane`, but Screen also checks that the pane exists."""
    return new_pane(word)


percentage = number(10, 90)


@dataclass(frozen=True)
class Command:
    action: Callable[..., str | None]  # None means: echo the command
    parsers: tuple[Callable[[str], object], ...] = ()
    takes_text: bool = False  # one or more words follow, passed as a list

    def accepts_count(self, count: int) -> bool:
        return count > len(self.parsers) if self.takes_text else count == len(self.parsers)


# --------------------------------------------------------------------- screen


class Screen:
    def __init__(self):
        self.width = 40
        self.height = 12
        self.layout: Layout = Leaf(FIRST_PANE)
        self.panes = {FIRST_PANE: Pane(title=FIRST_PANE)}
        self.focused = FIRST_PANE
        self.commands = {
            "screen": Command(self.set_size, (number(20, 100), number(6, 40))),
            "split": Command(self.split, (existing_pane, choice("right", "down"), percentage, new_pane)),
            "close": Command(self.close, (existing_pane,)),
            "resize": Command(self.resize, (existing_pane, percentage)),
            "swap": Command(self.swap, (existing_pane, existing_pane)),
            "focus": Command(self.focus, (existing_pane,)),
            "move": Command(self.move, (choice("left", "right", "up", "down"),)),
            "title": Command(self.set_title, (existing_pane,), takes_text=True),
            "align": Command(self.set_alignment, (existing_pane, choice("left", "right", "center", "justify"))),
            "scroll": Command(self.set_scroll, (existing_pane, number(0, 999))),
            "write": Command(self.write, (existing_pane,), takes_text=True),
            "bullet": Command(self.write_bullet, (existing_pane,), takes_text=True),
            "tree": Command(self.show_tree),
        }
        self.draw_screen_command = Command(self.draw_screen)
        self.draw_pane_command = Command(self.draw_pane, (existing_pane,))

    def execute(self, words: list[str]) -> str:
        """Run one command and return its output."""
        name, *arguments = words
        command = self.find_command(name, len(arguments))
        values: list = []
        for parse, word in zip(command.parsers, arguments):
            try:
                values.append(parse(word))
            except ValueError:
                raise CommandError(f"bad {word}") from None
        for parse, word in zip(command.parsers, arguments):
            if parse is existing_pane and word not in self.panes:
                raise CommandError(f"unknown {word}")
        if command.takes_text:
            values.append(arguments[len(command.parsers) :])
        output = command.action(*values)
        return " ".join(words) if output is None else output

    def find_command(self, name: str, argument_count: int) -> Command:
        if name == "draw":
            command = self.draw_pane_command if argument_count else self.draw_screen_command
        else:
            command = self.commands.get(name)
        if command is None or not command.accepts_count(argument_count):
            raise CommandError("usage")
        return command

    def areas(self) -> dict[str, Area]:
        return place_panes(self.layout, Area(0, 0, self.width, self.height))

    # Commands that change the layout

    def change_layout(self, layout: Layout, width: int, height: int) -> None:
        """Adopt a layout and screen size unless a pane would be too small."""
        areas = place_panes(layout, Area(0, 0, width, height))
        if any(area.width < MIN_PANE_WIDTH or area.height < MIN_PANE_HEIGHT for area in areas.values()):
            raise CommandError("too small")
        self.layout, self.width, self.height = layout, width, height

    def set_size(self, width: int, height: int) -> None:
        self.change_layout(self.layout, width, height)

    def split(self, name: str, direction: str, percent: int, new_name: str) -> None:
        if new_name in self.panes:
            raise CommandError(f"duplicate {new_name}")

        def edit(part: Layout) -> Layout:
            return Split(direction, percent, part, Leaf(new_name)) if part == Leaf(name) else part

        self.change_layout(edit_layout(self.layout, edit), self.width, self.height)
        self.panes[new_name] = Pane(title=new_name)
        self.focused = new_name

    def check_not_last(self) -> None:
        if len(self.panes) == 1:
            raise CommandError("last pane")

    def close(self, name: str) -> str:
        self.check_not_last()
        closed = Leaf(name)
        heir = ""

        def edit(part: Layout) -> Layout:
            nonlocal heir
            if isinstance(part, Split) and closed in (part.first, part.second):
                other_half = part.second if part.first == closed else part.first
                heir = next(pane_names(other_half))
                return other_half
            return part

        self.layout = edit_layout(self.layout, edit)
        del self.panes[name]
        if self.focused == name:
            self.focused = heir
        return f"close {name} focus {self.focused}"

    def resize(self, name: str, percent: int) -> None:
        self.check_not_last()
        pane = Leaf(name)

        def edit(part: Layout) -> Layout:
            if isinstance(part, Split):
                if part.first == pane:
                    return Split(part.direction, percent, part.first, part.second)
                if part.second == pane:
                    return Split(part.direction, 100 - percent, part.first, part.second)
            return part

        self.change_layout(edit_layout(self.layout, edit), self.width, self.height)

    def swap(self, name: str, other: str) -> None:
        if name == other:
            raise CommandError("same pane")
        replacements = {Leaf(name): Leaf(other), Leaf(other): Leaf(name)}
        self.layout = edit_layout(self.layout, lambda part: replacements.get(part, part))

    # Commands that change the focus

    def focus(self, name: str) -> None:
        self.focused = name

    def move(self, way: str) -> str:
        areas = self.areas()
        here = areas[self.focused]
        candidates = []
        for name, area in areas.items():
            shared = shared_edge(here, area, way)
            if shared:
                candidates.append((-shared, area.y, area.x, name))
        if not candidates:
            raise CommandError("no pane there")
        self.focused = min(candidates)[-1]
        return f"focus {self.focused}"

    # Commands that change a pane

    def set_title(self, name: str, words: list[str]) -> None:
        self.panes[name].title = " ".join(words)

    def set_alignment(self, name: str, alignment: str) -> None:
        self.panes[name].alignment = alignment

    def set_scroll(self, name: str, lines: int) -> None:
        self.panes[name].scroll = lines

    def write(self, name: str, words: list[str]) -> None:
        self.panes[name].paragraphs.append(Paragraph(words, is_bullet=False))

    def write_bullet(self, name: str, words: list[str]) -> None:
        self.panes[name].paragraphs.append(Paragraph(words, is_bullet=True))

    # Commands that only print

    def draw_screen(self) -> str:
        canvas = [[" "] * self.width for _ in range(self.height)]
        for name, area in self.areas().items():
            rows = render_pane(self.panes[name], area.width, area.height, name == self.focused)
            for y, row in enumerate(rows, start=area.y):
                canvas[y][area.x : area.right] = row
        return "\n".join("".join(row) for row in canvas)

    def draw_pane(self, name: str) -> str:
        return "\n".join(render_pane(self.panes[name], self.width, self.height, name == self.focused))

    def show_tree(self) -> str:
        return "\n".join(self.tree_lines(self.layout, depth=0))

    def tree_lines(self, layout: Layout, depth: int) -> Iterator[str]:
        indent = "  " * depth
        if isinstance(layout, Leaf):
            yield indent + layout.name + (" *" if layout.name == self.focused else "")
        else:
            yield f"{indent}{layout.direction} {layout.percent}"
            yield from self.tree_lines(layout.first, depth + 1)
            yield from self.tree_lines(layout.second, depth + 1)


def main() -> None:
    screen = Screen()
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print(screen.execute(words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
