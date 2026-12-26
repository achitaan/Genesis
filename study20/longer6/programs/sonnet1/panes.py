"""Text panes on a character screen: reads commands on stdin, writes results."""

import re
import sys
from dataclasses import dataclass, field

MIN_WIDTH = 6
MIN_HEIGHT = 3
ALIGNMENTS = ("left", "right", "center", "justify")
WAYS = ("left", "right", "up", "down")


class CommandError(Exception):
    pass


@dataclass(eq=False)
class Pane:
    name: str
    title: str
    align: str = "left"
    scroll: int = 0
    texts: list = field(default_factory=list)  # (is_bullet, words)


@dataclass(eq=False)
class Split:
    direction: str  # "right" or "down"
    percent: int
    first: object
    second: object


@dataclass
class Rect:
    x: int
    y: int
    width: int
    height: int


# ---------------------------------------------------------------- Layout tree

def place(node, rect):
    """Yield (pane, rectangle) for every pane under node, in tree order."""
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
    yield from place(node.first, first)
    yield from place(node.second, second)


def panes_in(node):
    if isinstance(node, Pane):
        return [node]
    return panes_in(node.first) + panes_in(node.second)


def rebuild(node, change):
    """Copy of the tree where change(node) replaces a node unless it gives None."""
    replacement = change(node)
    if replacement is not None:
        return replacement
    if isinstance(node, Pane):
        return node
    return Split(node.direction, node.percent,
                 rebuild(node.first, change), rebuild(node.second, change))


def parent_of(node, pane):
    if isinstance(node, Pane):
        return None
    if pane is node.first or pane is node.second:
        return node
    return parent_of(node.first, pane) or parent_of(node.second, pane)


# ---------------------------------------------------------------- Rendering

def wrap(words, width):
    """Group words into lines, first cutting words longer than the width."""
    pieces = [word[i:i + width] for word in words for i in range(0, len(word), width)]
    lines = [[pieces[0]]]
    for piece in pieces[1:]:
        if len(" ".join(lines[-1] + [piece])) <= width:
            lines[-1].append(piece)
        else:
            lines.append([piece])
    return lines


def align_line(words, width, how, is_last):
    text = " ".join(words)
    spare = width - len(text)
    if how == "right":
        return text.rjust(width)
    if how == "center":
        return (" " * (spare // 2) + text).ljust(width)
    if how == "justify" and len(words) > 1 and not is_last:
        gaps = len(words) - 1
        each, extra = divmod(spare, gaps)
        text = words[0]
        for i, word in enumerate(words[1:]):
            text += " " * (1 + each + (i < extra)) + word
        return text
    return text.ljust(width)


def content_lines(pane, inner_width):
    result = []
    for is_bullet, words in pane.texts:
        width = inner_width - 2 if is_bullet else inner_width
        lines = wrap(words, width)
        for i, line in enumerate(lines):
            text = align_line(line, width, pane.align, i == len(lines) - 1)
            if is_bullet:
                text = ("* " if i == 0 else "  ") + text
            result.append(text)
    return result


def border(text, width, dash):
    text = text[:width - 4]
    return "+" + dash + text + dash * (width - 3 - len(text)) + "+"


def render(pane, width, height, focused):
    """The rows of one pane drawn at the given size."""
    lines = content_lines(pane, width - 2)
    total, visible = len(lines), height - 2
    footer = ""
    start = 0
    if total > visible:
        start = total - visible - min(pane.scroll, total - visible)
        footer = f"{start + 1}-{start + visible}/{total}"
    shown = lines[start:start + visible]
    shown += [" " * (width - 2)] * (visible - len(shown))
    dash = "=" if focused else "-"
    return ([border(pane.title, width, dash)]
            + [f"|{line}|" for line in shown]
            + [border(footer, width, dash)])


# ---------------------------------------------------------------- Argument forms
# Each parser returns the value of a word, or None if the word is malformed.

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

# Argument parsers per command; TEXT commands take any words after the pane.
COMMANDS = {
    "screen": [number(20, 100), number(6, 40)],
    "split": [pane_name, one_of("right", "down"), PERCENT, pane_name],
    "close": [pane_name],
    "resize": [pane_name, PERCENT],
    "swap": [pane_name, pane_name],
    "focus": [pane_name],
    "move": [one_of(*WAYS)],
    "title": [pane_name],
    "align": [pane_name, one_of(*ALIGNMENTS)],
    "scroll": [pane_name, number(0, 999)],
    "write": [pane_name],
    "bullet": [pane_name],
    "tree": [],
}
TEXT_COMMANDS = {"title", "write", "bullet"}


# ---------------------------------------------------------------- Screen

class Screen:
    def __init__(self):
        self.width = 40
        self.height = 12
        self.layout = Pane("main", "main")
        self.focused = self.layout

    def pane(self, name):
        for pane in panes_in(self.layout):
            if pane.name == name:
                return pane
        raise CommandError(f"unknown {name}")

    def rects(self):
        return dict(place(self.layout, Rect(0, 0, self.width, self.height)))

    def set_layout(self, layout, width, height):
        """Adopt a layout and screen size, unless some pane would be too small."""
        for _, rect in place(layout, Rect(0, 0, width, height)):
            if rect.width < MIN_WIDTH or rect.height < MIN_HEIGHT:
                raise CommandError("too small")
        self.layout, self.width, self.height = layout, width, height

    def cmd_screen(self, width, height):
        self.set_layout(self.layout, width, height)

    def cmd_split(self, name, direction, percent, new_name):
        pane = self.pane(name)
        if any(p.name == new_name for p in panes_in(self.layout)):
            raise CommandError(f"duplicate {new_name}")
        new = Pane(new_name, new_name)
        split = Split(direction, percent, pane, new)
        layout = rebuild(self.layout, lambda n: split if n is pane else None)
        self.set_layout(layout, self.width, self.height)
        self.focused = new

    def cmd_close(self, name):
        pane = self.pane(name)
        parent = parent_of(self.layout, pane)
        if parent is None:
            raise CommandError("last pane")
        other = parent.second if parent.first is pane else parent.first
        self.layout = rebuild(self.layout, lambda n: other if n is parent else None)
        if self.focused is pane:
            self.focused = panes_in(other)[0]
        return f"close {name} focus {self.focused.name}"

    def cmd_resize(self, name, percent):
        pane = self.pane(name)
        parent = parent_of(self.layout, pane)
        if parent is None:
            raise CommandError("last pane")
        new_percent = percent if parent.first is pane else 100 - percent
        resized = Split(parent.direction, new_percent, parent.first, parent.second)
        layout = rebuild(self.layout, lambda n: resized if n is parent else None)
        self.set_layout(layout, self.width, self.height)

    def cmd_swap(self, first_name, second_name):
        first = self.pane(first_name)
        second = self.pane(second_name)
        if first is second:
            raise CommandError("same pane")
        places = {first: second, second: first}
        self.layout = rebuild(self.layout, places.get)

    def cmd_focus(self, name):
        self.focused = self.pane(name)

    def cmd_move(self, way):
        rects = self.rects()
        here = rects[self.focused]

        def touches(r):
            return {"left": r.x + r.width == here.x,
                    "right": r.x == here.x + here.width,
                    "up": r.y + r.height == here.y,
                    "down": r.y == here.y + here.height}[way]

        def shared(r):
            if way in ("left", "right"):
                return (min(r.y + r.height, here.y + here.height) - max(r.y, here.y))
            return min(r.x + r.width, here.x + here.width) - max(r.x, here.x)

        candidates = [(-shared(r), r.y, r.x, pane) for pane, r in rects.items()
                      if touches(r) and shared(r) > 0]
        if not candidates:
            raise CommandError("no pane there")
        self.focused = min(candidates, key=lambda c: c[:3])[3]
        return f"focus {self.focused.name}"

    def cmd_title(self, name, words):
        self.pane(name).title = " ".join(words)

    def cmd_align(self, name, how):
        self.pane(name).align = how

    def cmd_scroll(self, name, amount):
        self.pane(name).scroll = amount

    def cmd_write(self, name, words):
        self.pane(name).texts.append((False, words))

    def cmd_bullet(self, name, words):
        self.pane(name).texts.append((True, words))

    def cmd_tree(self):
        lines = []

        def walk(node, depth):
            indent = "  " * depth
            if isinstance(node, Pane):
                mark = " *" if node is self.focused else ""
                lines.append(f"{indent}{node.name}{mark}")
            else:
                lines.append(f"{indent}{node.direction} {node.percent}")
                walk(node.first, depth + 1)
                walk(node.second, depth + 1)

        walk(self.layout, 0)
        return "\n".join(lines)

    def draw(self, args):
        if len(args) > 1:
            raise CommandError("usage")
        if args:
            if pane_name(args[0]) is None:
                raise CommandError(f"bad {args[0]}")
            pane = self.pane(args[0])
            rows = render(pane, self.width, self.height, pane is self.focused)
            return "\n".join(rows)
        canvas = [[" "] * self.width for _ in range(self.height)]
        for pane, rect in self.rects().items():
            rows = render(pane, rect.width, rect.height, pane is self.focused)
            for offset, row in enumerate(rows):
                canvas[rect.y + offset][rect.x:rect.x + rect.width] = row
        return "\n".join("".join(row) for row in canvas)

    def run(self, words):
        command, *args = words
        if command == "draw":
            return self.draw(args)
        parsers = COMMANDS.get(command)
        takes_text = command in TEXT_COMMANDS
        if parsers is None or (len(args) <= len(parsers) if takes_text
                               else len(args) != len(parsers)):
            raise CommandError("usage")
        values = []
        for parser, word in zip(parsers, args):
            value = parser(word)
            if value is None:
                raise CommandError(f"bad {word}")
            values.append(value)
        if takes_text:
            values.append(args[len(parsers):])
        output = getattr(self, "cmd_" + command)(*values)
        # Commands that return nothing are acknowledged by echoing them.
        return " ".join(words) if output is None else output


def main():
    screen = Screen()
    for line in sys.stdin.read().split("\n"):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print(screen.run(words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
