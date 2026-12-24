"""Split-pane text screen: reads one command per line from standard input."""

import re
import sys
from dataclasses import dataclass, field

MIN_WIDTH = 6
MIN_HEIGHT = 3


class CommandError(Exception):
    pass


@dataclass(eq=False)
class Pane:
    name: str
    title: str
    alignment: str = "left"
    scroll: int = 0
    blocks: list = field(default_factory=list)  # (is_bullet, words)


@dataclass(eq=False)
class Split:
    direction: str  # "right" or "down"
    percent: int
    first: object
    second: object


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int


def layout_rects(node, rect):
    """Yield (pane, rect) for every pane, in tree order."""
    if isinstance(node, Pane):
        yield node, rect
        return
    x, y, width, height = rect.x, rect.y, rect.width, rect.height
    if node.direction == "right":
        size = width * node.percent // 100
        first = Rect(x, y, size, height)
        second = Rect(x + size, y, width - size, height)
    else:
        size = height * node.percent // 100
        first = Rect(x, y, width, size)
        second = Rect(x, y + size, width, height - size)
    yield from layout_rects(node.first, first)
    yield from layout_rects(node.second, second)


def wrap(words, width):
    """Greedily fill lines; return a list of lists of words."""
    pieces = [word[i:i + width] for word in words for i in range(0, len(word), width)]
    lines = []
    length = 0
    for piece in pieces:
        if lines and length + 1 + len(piece) <= width:
            lines[-1].append(piece)
            length += 1 + len(piece)
        else:
            lines.append([piece])
            length = len(piece)
    return lines


def align(words, width, alignment, is_last):
    text = " ".join(words)
    spare = width - len(text)
    if alignment == "right":
        return text.rjust(width)
    if alignment == "center":
        return (" " * (spare // 2) + text).ljust(width)
    if alignment == "justify" and not is_last and len(words) > 1:
        gaps = len(words) - 1
        each, extra = divmod(spare, gaps)
        text = words[0]
        for i, word in enumerate(words[1:]):
            text += " " * (1 + each + (i < extra)) + word
    return text.ljust(width)


def content_lines(pane, inner_width):
    result = []
    for is_bullet, words in pane.blocks:
        width = inner_width - 2 if is_bullet else inner_width
        lines = wrap(words, width)
        for i, line in enumerate(lines):
            text = align(line, width, pane.alignment, i == len(lines) - 1)
            if is_bullet:
                text = ("* " if i == 0 else "  ") + text
            result.append(text)
    return result


def border(text, width, dash):
    text = text[:width - 4]
    return "+" + dash + text + dash * (width - 3 - len(text)) + "+"


def render(pane, width, height, focused):
    """Return the rows of a pane, border included, at the given size."""
    inner_width, rows = width - 2, height - 2
    lines = content_lines(pane, inner_width)
    total = len(lines)
    footer = ""
    if total > rows:
        last = total - min(pane.scroll, total - rows)
        lines = lines[last - rows:last]
        footer = f"{last - rows + 1}-{last}/{total}"
    lines += [" " * inner_width] * (rows - len(lines))
    dash = "=" if focused else "-"
    return [border(pane.title, width, dash),
            *(f"|{line}|" for line in lines),
            border(footer, width, dash)]


class Screen:
    def __init__(self):
        self.width = 40
        self.height = 12
        self.root = Pane("main", "main")
        self.focused = self.root

    def rects(self):
        return list(layout_rects(self.root, Rect(0, 0, self.width, self.height)))

    def fits(self):
        return all(r.width >= MIN_WIDTH and r.height >= MIN_HEIGHT
                   for _, r in self.rects())

    def panes(self):
        return {pane.name: pane for pane, _ in self.rects()}

    def find(self, name):
        panes = self.panes()
        if name not in panes:
            raise CommandError(f"unknown {name}")
        return panes[name]

    def parent_of(self, target, node=None):
        """Return the split directly holding target, or None for the root."""
        node = node or self.root
        if isinstance(node, Pane):
            return None
        if target is node.first or target is node.second:
            return node
        return (self.parent_of(target, node.first)
                or self.parent_of(target, node.second))

    def replace(self, old, new):
        parent = self.parent_of(old)
        if parent is None:
            self.root = new
        elif parent.first is old:
            parent.first = new
        else:
            parent.second = new

    # Commands. Each returns the text to print, or None to echo the command.

    def resize_screen(self, width, height):
        old = self.width, self.height
        self.width, self.height = width, height
        if not self.fits():
            self.width, self.height = old
            raise CommandError("too small")

    def split(self, name, direction, percent, new_name):
        pane = self.find(name)
        if new_name in self.panes():
            raise CommandError(f"duplicate {new_name}")
        new_pane = Pane(new_name, new_name)
        node = Split(direction, percent, pane, new_pane)
        self.replace(pane, node)
        if not self.fits():
            self.replace(node, pane)
            raise CommandError("too small")
        self.focused = new_pane

    def close(self, name):
        pane = self.find(name)
        parent = self.parent_of(pane)
        if parent is None:
            raise CommandError("last pane")
        other = parent.second if parent.first is pane else parent.first
        self.replace(parent, other)
        if self.focused is pane:
            while isinstance(other, Split):
                other = other.first
            self.focused = other
        return f"close {name} focus {self.focused.name}"

    def resize(self, name, percent):
        pane = self.find(name)
        parent = self.parent_of(pane)
        if parent is None:
            raise CommandError("last pane")
        old = parent.percent
        parent.percent = percent if parent.first is pane else 100 - percent
        if not self.fits():
            parent.percent = old
            raise CommandError("too small")

    def swap(self, first_name, second_name):
        first = self.find(first_name)
        second = self.find(second_name)
        if first is second:
            raise CommandError("same pane")
        # Locate both slots before changing either of them.
        slots = []
        for pane in (first, second):
            parent = self.parent_of(pane)
            slots.append((parent, "first" if parent.first is pane else "second"))
        for (parent, side), pane in zip(slots, (second, first)):
            setattr(parent, side, pane)

    def focus(self, name):
        self.focused = self.find(name)

    def move(self, way):
        rects = self.rects()
        here = next(rect for pane, rect in rects if pane is self.focused)
        candidates = []
        for pane, rect in rects:
            touches = {
                "left": rect.x + rect.width == here.x,
                "right": rect.x == here.x + here.width,
                "up": rect.y + rect.height == here.y,
                "down": rect.y == here.y + here.height,
            }[way]
            if way in ("left", "right"):
                shared = (min(rect.y + rect.height, here.y + here.height)
                          - max(rect.y, here.y))
            else:
                shared = (min(rect.x + rect.width, here.x + here.width)
                          - max(rect.x, here.x))
            if touches and shared > 0:
                candidates.append(((-shared, rect.y, rect.x), pane))
        if not candidates:
            raise CommandError("no pane there")
        self.focused = min(candidates, key=lambda candidate: candidate[0])[1]
        return f"focus {self.focused.name}"

    def set_title(self, name, words):
        self.find(name).title = " ".join(words)

    def set_alignment(self, name, alignment):
        self.find(name).alignment = alignment

    def set_scroll(self, name, amount):
        self.find(name).scroll = amount

    def write(self, name, words):
        self.find(name).blocks.append((False, words))

    def bullet(self, name, words):
        self.find(name).blocks.append((True, words))

    def draw(self, name=None):
        if name is not None:
            pane = self.find(name)
            return "\n".join(render(pane, self.width, self.height,
                                    pane is self.focused))
        canvas = [[" "] * self.width for _ in range(self.height)]
        for pane, rect in self.rects():
            rows = render(pane, rect.width, rect.height, pane is self.focused)
            for offset, row in enumerate(rows):
                canvas[rect.y + offset][rect.x:rect.x + rect.width] = row
        return "\n".join("".join(row) for row in canvas)

    def tree(self):
        lines = []

        def visit(node, indent):
            if isinstance(node, Pane):
                mark = " *" if node is self.focused else ""
                lines.append(f"{indent}{node.name}{mark}")
            else:
                lines.append(f"{indent}{node.direction} {node.percent}")
                visit(node.first, indent + "  ")
                visit(node.second, indent + "  ")

        visit(self.root, "")
        return "\n".join(lines)


# Argument parsers: each returns the parsed value, or None if malformed.

def number(low, high):
    def parse(word):
        if re.fullmatch(r"0|[1-9][0-9]*", word) and low <= int(word) <= high:
            return int(word)
        return None
    return parse


def one_of(*choices):
    return lambda word: word if word in choices else None


def pane_name(word):
    return word if re.fullmatch(r"[a-z]{1,8}", word) else None


PERCENT = number(10, 90)
TEXT = "text"  # marks a final argument taking one or more words

COMMANDS = {
    "screen": (Screen.resize_screen, [number(20, 100), number(6, 40)]),
    "split": (Screen.split, [pane_name, one_of("right", "down"), PERCENT, pane_name]),
    "close": (Screen.close, [pane_name]),
    "resize": (Screen.resize, [pane_name, PERCENT]),
    "swap": (Screen.swap, [pane_name, pane_name]),
    "focus": (Screen.focus, [pane_name]),
    "move": (Screen.move, [one_of("left", "right", "up", "down")]),
    "title": (Screen.set_title, [pane_name, TEXT]),
    "align": (Screen.set_alignment,
              [pane_name, one_of("left", "right", "center", "justify")]),
    "scroll": (Screen.set_scroll, [pane_name, number(0, 999)]),
    "write": (Screen.write, [pane_name, TEXT]),
    "bullet": (Screen.bullet, [pane_name, TEXT]),
    "draw": (Screen.draw, []),
    "tree": (Screen.tree, []),
}


def execute(screen, words):
    name, arguments = words[0], words[1:]
    if name not in COMMANDS:
        raise CommandError("usage")
    handler, parsers = COMMANDS[name]
    if name == "draw" and len(arguments) == 1:
        parsers = [pane_name]
    takes_text = bool(parsers) and parsers[-1] == TEXT
    if takes_text:
        fixed = parsers[:-1]
        if len(arguments) <= len(fixed):
            raise CommandError("usage")
    else:
        fixed = parsers
        if len(arguments) != len(fixed):
            raise CommandError("usage")

    values = []
    for parse, word in zip(fixed, arguments):
        value = parse(word)
        if value is None:
            raise CommandError(f"bad {word}")
        values.append(value)
    if takes_text:
        values.append(arguments[len(fixed):])

    output = handler(screen, *values)
    return " ".join(words) if output is None else output


def main():
    screen = Screen()
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print(execute(screen, words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
