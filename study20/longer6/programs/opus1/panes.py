"""Tiled text panes: a screen split into bordered panes of wrapped text."""

import re
import sys
from dataclasses import dataclass, field, replace

MIN_WIDTH = 6
MIN_HEIGHT = 3
ALIGNMENTS = ("left", "right", "center", "justify")
BULLET_INDENT = 2


class CommandError(Exception):
    """A command failed; the message is shown to the user."""


# --- Layout -----------------------------------------------------------------
# A layout is a pane's name or a Split of two layouts. Layouts are immutable, so
# a command can build a changed one and only keep it if every pane fits.


@dataclass(frozen=True)
class Split:
    direction: str  # right or down
    percent: int  # share of the first half
    first: "str | Split"
    second: "str | Split"


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self):
        return self.x + self.width

    @property
    def bottom(self):
        return self.y + self.height


def pane_names(layout):
    """Return the names of the panes in tree order."""
    if isinstance(layout, str):
        return [layout]
    return pane_names(layout.first) + pane_names(layout.second)


def place(layout, rect):
    """Return the rectangle of each pane when the layout fills rect."""
    if isinstance(layout, str):
        return {layout: rect}
    if layout.direction == "right":
        size = rect.width * layout.percent // 100
        first = replace(rect, width=size)
        second = replace(rect, x=rect.x + size, width=rect.width - size)
    else:
        size = rect.height * layout.percent // 100
        first = replace(rect, height=size)
        second = replace(rect, y=rect.y + size, height=rect.height - size)
    return place(layout.first, first) | place(layout.second, second)


def substitute(layout, replacements):
    """Replace each pane named in replacements by the layout given for it."""
    if isinstance(layout, str):
        return replacements.get(layout, layout)
    return replace(
        layout,
        first=substitute(layout.first, replacements),
        second=substitute(layout.second, replacements),
    )


def change_parent(layout, name, change):
    """Replace the split directly holding a pane by change(split)."""
    if isinstance(layout, str):
        return layout
    if name in (layout.first, layout.second):
        return change(layout)
    return replace(
        layout,
        first=change_parent(layout.first, name, change),
        second=change_parent(layout.second, name, change),
    )


# --- Text -------------------------------------------------------------------


@dataclass(frozen=True)
class Block:
    """A paragraph or a bullet."""

    words: list[str]
    is_bullet: bool

    def render(self, width, alignment):
        if not self.is_bullet:
            return wrap_and_align(self.words, width, alignment)
        lines = wrap_and_align(self.words, width - BULLET_INDENT, alignment)
        return [
            ("* " if index == 0 else "  ") + line for index, line in enumerate(lines)
        ]


def wrap_and_align(words, width, alignment):
    lines = wrap(words, width)
    last = len(lines) - 1
    return [
        align(line, width, alignment, is_last=index == last)
        for index, line in enumerate(lines)
    ]


def wrap(words, width):
    """Fill lines greedily; each line is a list of words."""
    pieces = [
        word[start : start + width]
        for word in words
        for start in range(0, len(word), width)
    ]
    lines = []
    room = 0
    for piece in pieces:
        if lines and len(piece) + 1 <= room:
            lines[-1].append(piece)
            room -= len(piece) + 1
        else:
            lines.append([piece])
            room = width - len(piece)
    return lines


def align(words, width, alignment, is_last):
    text = " ".join(words)
    match alignment:
        case "right":
            return text.rjust(width)
        case "center":
            left = (width - len(text)) // 2
            return (" " * left + text).ljust(width)
        case "justify" if len(words) > 1 and not is_last:
            return justify(words, width)
        case _:
            return text.ljust(width)


def justify(words, width):
    gaps = len(words) - 1
    spaces = width - sum(map(len, words))
    size, extra = divmod(spaces, gaps)
    text = words[0]
    for index, word in enumerate(words[1:]):
        text += " " * (size + (index < extra)) + word
    return text


# --- Panes ------------------------------------------------------------------


@dataclass
class Pane:
    title: str
    alignment: str = "left"
    scroll: int = 0
    blocks: list[Block] = field(default_factory=list)

    def render(self, width, height, focused):
        """Return the rows of the pane, border included."""
        inner_width = width - 2
        rows = height - 2
        lines = [
            line
            for block in self.blocks
            for line in block.render(inner_width, self.alignment)
        ]

        total = len(lines)
        position = ""
        if total > rows:
            end = total - min(self.scroll, total - rows)
            start = end - rows
            lines = lines[start:end]
            position = f"{start + 1}-{end}/{total}"
        lines += [" " * inner_width] * (rows - len(lines))

        fill = "=" if focused else "-"
        return [
            border(self.title, width, fill),
            *(f"|{line}|" for line in lines),
            border(position, width, fill),
        ]


def border(text, width, fill):
    """Return a top or bottom row with the text, cut if needed, set in it."""
    return f"+{fill}{text[: width - 4]}".ljust(width - 1, fill) + "+"


# --- Arguments --------------------------------------------------------------


def number_between(low, high):
    def is_valid(word):
        # The length limit keeps absurdly long numbers away from int().
        return (
            re.fullmatch(r"0|[1-9][0-9]{0,8}", word) is not None
            and low <= int(word) <= high
        )

    return is_valid


def one_of(*choices):
    return lambda word: word in choices


def is_pane_name(word):
    return re.fullmatch(r"[a-z]{1,8}", word) is not None


ARGUMENT_CHECKS = {
    "pane": is_pane_name,
    "new pane": is_pane_name,
    "width": number_between(20, 100),
    "height": number_between(6, 40),
    "percent": number_between(10, 90),
    "scroll": number_between(0, 999),
    "direction": one_of("right", "down"),
    "way": one_of("left", "right", "up", "down"),
    "alignment": one_of(*ALIGNMENTS),
}


# --- Commands ---------------------------------------------------------------


class Screen:
    """The screen and its commands.

    A handler returns the lines to print, or None to echo the command.
    """

    def __init__(self):
        self.area = Rect(0, 0, 40, 12)
        self.layout = "main"
        self.panes = {"main": Pane("main")}
        self.focused = "main"
        self.commands = {
            "screen": (self.set_size, ["width", "height"]),
            "split": (self.split, ["pane", "direction", "percent", "new pane"]),
            "close": (self.close, ["pane"]),
            "resize": (self.resize, ["pane", "percent"]),
            "swap": (self.swap, ["pane", "pane"]),
            "focus": (self.focus, ["pane"]),
            "move": (self.move, ["way"]),
            "title": (self.set_title, ["pane", "text"]),
            "align": (self.set_alignment, ["pane", "alignment"]),
            "scroll": (self.set_scroll, ["pane", "scroll"]),
            "write": (self.write, ["pane", "text"]),
            "bullet": (self.bullet, ["pane", "text"]),
            "draw": (self.draw, []),
            "tree": (self.tree, []),
        }

    def execute(self, words):
        """Run one command and return the lines it prints."""
        command, *arguments = words
        if command not in self.commands:
            raise CommandError("usage")
        handler, sorts = self.commands[command]
        if command == "draw" and arguments:
            handler, sorts = self.draw_pane, ["pane"]
        self.check_arguments(arguments, sorts)
        lines = handler(*arguments)
        return [" ".join(words)] if lines is None else lines

    def check_arguments(self, arguments, sorts):
        if sorts[-1:] == ["text"]:  # one or more words, any of them valid
            count_is_right = len(arguments) >= len(sorts)
            sorts = sorts[:-1]
        else:
            count_is_right = len(arguments) == len(sorts)
        if not count_is_right:
            raise CommandError("usage")

        for word, sort in zip(arguments, sorts):
            if not ARGUMENT_CHECKS[sort](word):
                raise CommandError(f"bad {word}")
        for word, sort in zip(arguments, sorts):
            if sort == "pane" and word not in self.panes:
                raise CommandError(f"unknown {word}")

    def arrange(self, layout, area):
        """Adopt a layout and screen area, provided every pane fits."""
        for rect in place(layout, area).values():
            if rect.width < MIN_WIDTH or rect.height < MIN_HEIGHT:
                raise CommandError("too small")
        self.layout = layout
        self.area = area

    def require_split(self):
        if len(self.panes) == 1:
            raise CommandError("last pane")

    def set_size(self, width, height):
        self.arrange(self.layout, Rect(0, 0, int(width), int(height)))

    def split(self, name, direction, percent, new_name):
        if new_name in self.panes:
            raise CommandError(f"duplicate {new_name}")
        halves = Split(direction, int(percent), name, new_name)
        self.arrange(substitute(self.layout, {name: halves}), self.area)
        self.panes[new_name] = Pane(new_name)
        self.focused = new_name

    def close(self, name):
        self.require_split()

        def keep_other_half(split):
            other = split.second if split.first == name else split.first
            if self.focused == name:
                self.focused = pane_names(other)[0]
            return other

        self.layout = change_parent(self.layout, name, keep_other_half)
        del self.panes[name]
        return [f"close {name} focus {self.focused}"]

    def resize(self, name, percent):
        self.require_split()
        share = int(percent)

        def set_share(split):
            first_share = share if split.first == name else 100 - share
            return replace(split, percent=first_share)

        self.arrange(change_parent(self.layout, name, set_share), self.area)

    def swap(self, name, other):
        if name == other:
            raise CommandError("same pane")
        self.layout = substitute(self.layout, {name: other, other: name})

    def focus(self, name):
        self.focused = name

    def move(self, way):
        rects = place(self.layout, self.area)
        here = rects[self.focused]

        def touches(rect):
            match way:
                case "left":
                    return rect.right == here.x
                case "right":
                    return rect.x == here.right
                case "up":
                    return rect.bottom == here.y
                case "down":
                    return rect.y == here.bottom

        def shared_length(rect):
            if way in ("left", "right"):
                return min(rect.bottom, here.bottom) - max(rect.y, here.y)
            return min(rect.right, here.right) - max(rect.x, here.x)

        candidates = [
            (-shared_length(rect), rect.y, rect.x, name)
            for name, rect in rects.items()
            if touches(rect) and shared_length(rect) >= 1
        ]
        if not candidates:
            raise CommandError("no pane there")
        self.focused = min(candidates)[-1]
        return [f"focus {self.focused}"]

    def set_title(self, name, *words):
        self.panes[name].title = " ".join(words)

    def set_alignment(self, name, alignment):
        self.panes[name].alignment = alignment

    def set_scroll(self, name, count):
        self.panes[name].scroll = int(count)

    def write(self, name, *words):
        self.panes[name].blocks.append(Block(list(words), is_bullet=False))

    def bullet(self, name, *words):
        self.panes[name].blocks.append(Block(list(words), is_bullet=True))

    def draw(self):
        return self.render(self.layout)

    def draw_pane(self, name):
        return self.render(name)

    def render(self, layout):
        """Draw a layout as if it filled the screen."""
        canvas = [[" "] * self.area.width for _ in range(self.area.height)]
        for name, rect in place(layout, self.area).items():
            focused = name == self.focused
            rows = self.panes[name].render(rect.width, rect.height, focused)
            for y, row in enumerate(rows, start=rect.y):
                canvas[y][rect.x : rect.right] = row
        return ["".join(row) for row in canvas]

    def tree(self):
        return self.describe(self.layout, indent="")

    def describe(self, layout, indent):
        if isinstance(layout, str):
            marker = " *" if layout == self.focused else ""
            return [f"{indent}{layout}{marker}"]
        return [
            f"{indent}{layout.direction} {layout.percent}",
            *self.describe(layout.first, indent + "  "),
            *self.describe(layout.second, indent + "  "),
        ]


def main():
    screen = Screen()
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print("\n".join(screen.execute(words)))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
