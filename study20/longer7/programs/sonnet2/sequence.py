#!/usr/bin/env python3
"""Draw a message sequence chart in text.

The work is in three stages: parse the statements, lay out the columns,
then draw the rows.
"""
import re
import sys
from dataclasses import dataclass

NAME = re.compile(r"[A-Za-z0-9]{1,10}")


class ChartError(Exception):
    """A failure that is reported for the current input line."""


# ---------------------------------------------------------------- statements

@dataclass
class Message:
    source: int  # actor indexes
    target: int
    text: str
    dashed: bool


@dataclass
class Note:
    first: int  # leftmost actor; equals `last` for a single-actor note
    last: int
    text: str


@dataclass
class Activity:
    actor: int
    change: int


@dataclass
class Frame:
    title: str
    depth: int  # outermost frame is 1


@dataclass
class Else:
    title: str
    depth: int


@dataclass
class End:
    depth: int


@dataclass
class Gap:
    pass


# ---------------------------------------------------------------- parsing

def split_word(text):
    """Split off the first space-separated word."""
    word, _, rest = text.partition(" ")
    return word, rest.strip(" ")


def require(condition):
    if not condition:
        raise ChartError("bad syntax")


class Script:
    def __init__(self):
        self.labels = []
        self.index = {}  # actor name -> column number
        self.activity = []
        self.open_frames = []  # line numbers
        self.statements = []
        self.depth = 0
        self.keywords = {
            "actor": self.parse_actor, "note": self.parse_note,
            "on": self.parse_on, "off": self.parse_off,
            "frame": self.parse_frame, "else": self.parse_else,
            "end": self.parse_end, "gap": self.parse_gap,
        }

    def add_line(self, line, number):
        word, rest = split_word(line)
        if word in self.keywords:
            self.keywords[word](rest, number)
        else:
            self.parse_message(word, rest)

    def actor(self, name):
        if name not in self.index:
            raise ChartError(f"unknown actor {name}")
        return self.index[name]

    def parse_actor(self, rest, number):
        name, label = split_word(rest)
        require(NAME.fullmatch(name))
        if name in self.index:
            raise ChartError(f"duplicate actor {name}")
        self.index[name] = len(self.labels)
        self.labels.append(label or name)
        self.activity.append(0)

    def parse_note(self, rest, number):
        target, text = split_word(rest)
        names = target.split(",")
        require(len(names) <= 2 and all(NAME.fullmatch(n) for n in names)
                and text)
        actors = [self.actor(n) for n in names]
        self.statements.append(Note(min(actors), max(actors), text))

    def change_activity(self, rest, change):
        require(NAME.fullmatch(rest))
        actor = self.actor(rest)
        if self.activity[actor] + change < 0:
            raise ChartError(f"{rest} is not active")
        self.activity[actor] += change
        self.statements.append(Activity(actor, change))

    def parse_on(self, rest, number):
        self.change_activity(rest, 1)

    def parse_off(self, rest, number):
        self.change_activity(rest, -1)

    def parse_frame(self, rest, number):
        require(rest)
        self.open_frames.append(number)
        self.depth = max(self.depth, len(self.open_frames))
        self.statements.append(Frame(rest, len(self.open_frames)))

    def require_frame(self):
        if not self.open_frames:
            raise ChartError("no open frame")

    def parse_else(self, rest, number):
        require(rest)
        self.require_frame()
        self.statements.append(Else(rest, len(self.open_frames)))

    def parse_end(self, rest, number):
        require(not rest)
        self.require_frame()
        self.statements.append(End(len(self.open_frames)))
        self.open_frames.pop()

    def parse_gap(self, rest, number):
        require(not rest)
        self.statements.append(Gap())

    def parse_message(self, source, rest):
        arrow, rest = split_word(rest)
        if arrow not in ("->", "-->"):
            raise ChartError("unknown statement")
        target, text = split_word(rest)
        require(NAME.fullmatch(source) and NAME.fullmatch(target))
        first, second = self.actor(source), self.actor(target)
        self.statements.append(Message(first, second, text, arrow == "-->"))


# ---------------------------------------------------------------- layout

def box_reach(text):
    """How far a box centred on a column reaches to its left and right."""
    width = len(text) + 4
    return width // 2, width - 1 - width // 2


@dataclass
class Layout:
    columns: list
    edge: int  # "E" of the specification
    depth: int

    def borders(self, depth):
        return 2 * (depth - 1), self.edge + 2 * (self.depth - depth + 1)


def lay_out(script):
    count = len(script.labels)
    left, right = [0] * count, [0] * count

    def widen(actor, text):
        reach_left, reach_right = box_reach(text)
        left[actor] = max(left[actor], reach_left)
        right[actor] = max(right[actor], reach_right)

    for actor, label in enumerate(script.labels):
        widen(actor, label)

    # gaps[j] holds (i, d): column j must be at least column i + d.
    gaps = [[] for _ in range(count)]
    self_texts = [0] * count  # end of the widest self-message, past the column
    for statement in script.statements:
        if isinstance(statement, Note):
            if statement.first == statement.last:
                widen(statement.first, statement.text)
            else:
                gaps[statement.last].append(
                    (statement.first, len(statement.text) - 1))
        elif isinstance(statement, Message):
            low, high = sorted((statement.source, statement.target))
            length = len(statement.text)
            if low == high:
                self_texts[low] = max(self_texts[low], length + 5)
                if low + 1 < count:
                    gaps[low + 1].append((low, length + 7))
            else:
                gaps[high].append((low, length + 3))

    columns = [2 * script.depth + left[0]]
    for j in range(1, count):
        needed = columns[j - 1] + right[j - 1] + left[j] + 2
        columns.append(max([needed] + [columns[i] + d for i, d in gaps[j]]))

    edge = columns[-1] + max(right[-1], self_texts[-1])
    layout = Layout(columns, edge, script.depth)
    for statement in script.statements:
        if isinstance(statement, (Frame, Else)):
            start, stop = layout.borders(statement.depth)
            shortfall = len(statement.title) + 5 - (stop - start)
            layout.edge += max(0, shortfall)
    return layout


# ---------------------------------------------------------------- drawing

def put(row, column, text):
    """Overwrite cells of a row, extending it as needed."""
    if len(row) < column + len(text):
        row.extend(" " * (column + len(text) - len(row)))
    row[column:column + len(text)] = text


class Canvas:
    def __init__(self, layout, count):
        self.layout = layout
        self.activity = [0] * count
        self.depth = 0  # number of open frames
        self.rows = []

    def base_row(self):
        row = []
        for column, active in zip(self.layout.columns, self.activity):
            put(row, column, "#" if active else "|")
        for depth in range(1, self.depth + 1):
            for column in self.layout.borders(depth):
                put(row, column, "|")
        return row

    def add(self, *writes):
        """Append a base row with the given (column, text) writes."""
        row = self.base_row()
        for column, text in writes:
            put(row, column, text)
        self.rows.append("".join(row).rstrip(" "))

    def header(self, labels):
        rows = [[], [], []]
        for column, label in zip(self.layout.columns, labels):
            start = column - box_reach(label)[0]
            border = "+" + "-" * (len(label) + 2) + "+"
            for row, text in zip(rows, (border, f"| {label} |", border)):
                put(row, start, text)
        self.rows.extend("".join(row).rstrip(" ") for row in rows)

    def message(self, message):
        columns = self.layout.columns
        line = "." if message.dashed else "-"
        if message.source == message.target:
            x = columns[message.source]
            self.add((x + 1, line * 3 + "+"))
            self.add((x + 1, "   | " + message.text))
            self.add((x + 1, "<" + line * 2 + "+"))
            return
        l, r = sorted((columns[message.source], columns[message.target]))
        if message.text:
            self.add((l + 2, message.text))
        shaft = line * (r - l - 2)
        forward = message.target > message.source
        self.add((l + 1, shaft + ">" if forward else "<" + shaft))

    def note(self, note):
        columns = self.layout.columns
        if note.first == note.last:
            start = columns[note.first] - box_reach(note.text)[0]
            inner = len(note.text)
        else:
            start = columns[note.first] - 2
            inner = columns[note.last] - columns[note.first] + 1
        border = "+" + "-" * (inner + 2) + "+"
        self.add((start, border))
        self.add((start, f"| {note.text.ljust(inner)} |"))
        self.add((start, border))

    def rule(self, depth, title=None):
        """A horizontal frame line, optionally carrying a title."""
        start, stop = self.layout.borders(depth)
        head = "" if title is None else f"- {title} "
        self.add((start, "+" + head.ljust(stop - start - 1, "-") + "+"))

    def draw(self, statement):
        if isinstance(statement, Message):
            self.message(statement)
        elif isinstance(statement, Note):
            self.note(statement)
        elif isinstance(statement, Activity):
            self.activity[statement.actor] += statement.change
        elif isinstance(statement, Frame):
            self.depth = statement.depth
            self.rule(statement.depth, statement.title)
        elif isinstance(statement, Else):
            self.rule(statement.depth, statement.title)
        elif isinstance(statement, End):
            self.rule(statement.depth)
            self.depth = statement.depth - 1
        elif isinstance(statement, Gap):
            self.add()


def render(script):
    canvas = Canvas(lay_out(script), len(script.labels))
    canvas.header(script.labels)
    for statement in script.statements:
        canvas.draw(statement)
    canvas.add()
    return canvas.rows


def main():
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    script, errors = Script(), []
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip("\r").strip(" ")
        if not line or line.startswith("#"):
            continue
        try:
            script.add_line(line, number)
        except ChartError as error:
            errors.append(f"line {number}: {error}")
    errors.extend(f"line {number}: frame not closed"
                  for number in script.open_frames)
    if errors:
        output = errors
    elif not script.labels:
        output = ["empty diagram"]
    else:
        output = render(script)
    print("\n".join(output))


if __name__ == "__main__":
    main()
