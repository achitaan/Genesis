"""Draw a message sequence chart in text.

Processing happens in three stages: Parser validates the lines and produces a
list of events, Layout chooses the columns, and Renderer draws the rows.
"""
import re
import sys
from dataclasses import dataclass


class LineError(Exception):
    """A bad line; the text is the message to print."""


def bad_syntax():
    return LineError("bad syntax")


def split_word(text):
    """Split off the first space-separated word; trim the remainder."""
    word, _, rest = text.partition(" ")
    return word, rest.strip(" ")


def check_name(word):
    if not re.fullmatch(r"[A-Za-z0-9]{1,10}", word):
        raise bad_syntax()
    return word


# ------------------------------------------------------------------ events
# Actors are referred to by their column index.

@dataclass
class Message:
    source: int
    target: int
    text: str
    dashed: bool


@dataclass
class Note:
    left: int
    right: int
    text: str


@dataclass
class Activity:
    actor: int
    change: int


@dataclass
class Title:
    """A `frame` (opens=True) or `else` line at the given nesting depth."""
    text: str
    depth: int
    opens: bool


class End:
    pass


class Gap:
    pass


# ----------------------------------------------------------------- parsing

class Parser:
    def __init__(self):
        self.labels = []
        self.indexes = {}
        self.activity = []
        self.open_frames = []      # line numbers, outermost first
        self.events = []
        self.errors = []
        self.max_depth = 0
        self.keywords = {
            "actor": self.actor, "note": self.note, "on": self.on,
            "off": self.off, "frame": self.frame, "else": self.else_,
            "end": self.end, "gap": self.gap,
        }

    def parse(self, lines):
        for number, raw in enumerate(lines, 1):
            line = raw.rstrip("\r").strip(" ")
            if not line or line.startswith("#"):
                continue
            try:
                self.statement(number, line)
            except LineError as error:
                self.errors.append(f"line {number}: {error}")
        self.errors += [f"line {number}: frame not closed"
                        for number in self.open_frames]

    def statement(self, number, line):
        word, rest = split_word(line)
        if word in self.keywords:
            self.keywords[word](number, rest)
        elif split_word(rest)[0] in ("->", "-->"):
            self.message(word, rest)
        else:
            raise LineError("unknown statement")

    def lookup(self, name):
        if name not in self.indexes:
            raise LineError(f"unknown actor {name}")
        return self.indexes[name]

    def actor(self, number, rest):
        name, label = split_word(rest)
        check_name(name)
        if name in self.indexes:
            raise LineError(f"duplicate actor {name}")
        self.indexes[name] = len(self.labels)
        self.labels.append(label or name)
        self.activity.append(0)

    def message(self, source, rest):
        arrow, rest = split_word(rest)
        target, text = split_word(rest)
        check_name(source)
        check_name(target)
        ends = self.lookup(source), self.lookup(target)
        self.events.append(Message(*ends, text, arrow == "-->"))

    def note(self, number, rest):
        names, text = split_word(rest)
        parts = names.split(",")
        if len(parts) > 2 or not text:
            raise bad_syntax()
        for part in parts:
            check_name(part)
        actors = [self.lookup(part) for part in parts]
        self.events.append(Note(min(actors), max(actors), text))

    def change_activity(self, rest, change):
        name = check_name(rest)
        actor = self.lookup(name)
        if self.activity[actor] + change < 0:
            raise LineError(f"{name} is not active")
        self.activity[actor] += change
        self.events.append(Activity(actor, change))

    def on(self, number, rest):
        self.change_activity(rest, 1)

    def off(self, number, rest):
        self.change_activity(rest, -1)

    def frame(self, number, rest):
        if not rest:
            raise bad_syntax()
        self.open_frames.append(number)
        depth = len(self.open_frames)
        self.max_depth = max(self.max_depth, depth)
        self.events.append(Title(rest, depth, opens=True))

    def else_(self, number, rest):
        if not rest:
            raise bad_syntax()
        self.require_frame()
        self.events.append(Title(rest, len(self.open_frames), opens=False))

    def require_frame(self):
        if not self.open_frames:
            raise LineError("no open frame")

    def end(self, number, rest):
        if rest:
            raise bad_syntax()
        self.require_frame()
        self.open_frames.pop()
        self.events.append(End())

    def gap(self, number, rest):
        if rest:
            raise bad_syntax()
        self.events.append(Gap())


# ------------------------------------------------------------------ layout

def box_reach(text):
    """Distances a box around `text` extends left and right of its centre."""
    width = len(text) + 4
    return width // 2, width - 1 - width // 2


class Layout:
    def __init__(self, labels, events, max_depth):
        self.max_depth = max_depth
        count = len(labels)
        left = [box_reach(label)[0] for label in labels]
        right = [box_reach(label)[1] for label in labels]
        # gaps[j] holds (i, d): column j must be at least column i + d.
        gaps = [[] for _ in range(count)]
        self_texts = [0]           # offsets needed beyond the last actor

        for event in events:
            if isinstance(event, Note):
                if event.left == event.right:
                    reach_left, reach_right = box_reach(event.text)
                    left[event.left] = max(left[event.left], reach_left)
                    right[event.left] = max(right[event.left], reach_right)
                else:
                    gaps[event.right].append(
                        (event.left, len(event.text) - 1))
            elif isinstance(event, Message):
                low, high = sorted((event.source, event.target))
                if low != high:
                    gaps[high].append((low, len(event.text) + 3))
                elif low + 1 < count:
                    gaps[low + 1].append((low, len(event.text) + 7))
                else:
                    self_texts.append(len(event.text) + 5)

        columns = [2 * max_depth + left[0]]
        for j in range(1, count):
            needed = [columns[j - 1] + right[j - 1] + left[j] + 2]
            needed += [columns[i] + d for i, d in gaps[j]]
            columns.append(max(needed))
        self.columns = columns

        edge = max(columns[-1] + right[-1], columns[-1] + max(self_texts))
        for event in events:
            if isinstance(event, Title):
                depth = event.depth
                edge = max(edge, len(event.text) + 5 + self.left_border(depth)
                           - 2 * (max_depth - depth + 1))
        self.edge = edge
        self.width = edge + 2 * max_depth + 1

    def left_border(self, depth):
        return 2 * (depth - 1)

    def right_border(self, depth):
        return self.edge + 2 * (self.max_depth - depth + 1)


# ----------------------------------------------------------------- drawing

def put(row, column, text):
    row[column:column + len(text)] = text


class Renderer:
    def __init__(self, labels, layout):
        self.labels = labels
        self.layout = layout
        self.activity = [0] * len(labels)
        self.depth = 0
        self.rows = []

    def render(self, events):
        self.label_boxes()
        handlers = {
            Message: self.message, Note: self.note, Activity: self.activate,
            Title: self.title, End: self.end, Gap: self.gap,
        }
        for event in events:
            handlers[type(event)](event)
        self.base_row()
        return ["".join(row).rstrip(" ") for row in self.rows]

    def blank_row(self):
        row = [" "] * self.layout.width
        self.rows.append(row)
        return row

    def base_row(self):
        row = self.blank_row()
        for column, count in zip(self.layout.columns, self.activity):
            row[column] = "#" if count else "|"
        for depth in range(1, self.depth + 1):
            row[self.layout.left_border(depth)] = "|"
            row[self.layout.right_border(depth)] = "|"
        return row

    def label_boxes(self):
        top, middle, bottom = (self.blank_row() for _ in range(3))
        for column, label in zip(self.layout.columns, self.labels):
            start = column - box_reach(label)[0]
            border = "+" + "-" * (len(label) + 2) + "+"
            put(top, start, border)
            put(middle, start, f"| {label} |")
            put(bottom, start, border)

    def message(self, event):
        fill = "." if event.dashed else "-"
        source = self.layout.columns[event.source]
        target = self.layout.columns[event.target]
        if event.source == event.target:
            self.self_message(source, event.text, fill)
            return
        low, high = sorted((source, target))
        if event.text:
            put(self.base_row(), low + 2, event.text)
        line = [fill] * (high - low - 1)
        if target > source:
            line[-1] = ">"
        else:
            line[0] = "<"
        put(self.base_row(), low + 1, line)

    def self_message(self, column, text, fill):
        put(self.base_row(), column + 1, fill * 3 + "+")
        put(self.base_row(), column + 1, "   |" + (" " + text if text else ""))
        put(self.base_row(), column + 1, "<" + fill * 2 + "+")

    def note(self, event):
        low = self.layout.columns[event.left]
        high = self.layout.columns[event.right]
        if event.left == event.right:
            start = low - box_reach(event.text)[0]
            inner = len(event.text)
        else:
            start = low - 2
            inner = high - low + 1
        border = "+" + "-" * (inner + 2) + "+"
        put(self.base_row(), start, border)
        put(self.base_row(), start, f"| {event.text.ljust(inner)} |")
        put(self.base_row(), start, border)

    def activate(self, event):
        self.activity[event.actor] += event.change

    def border_row(self, depth, title):
        left = self.layout.left_border(depth)
        width = self.layout.right_border(depth) - left + 1
        head = "+" if title is None else f"+- {title} "
        put(self.base_row(), left,
            head + "-" * (width - len(head) - 1) + "+")

    def title(self, event):
        if event.opens:
            self.depth += 1
        self.border_row(event.depth, event.text)

    def end(self, event):
        self.border_row(self.depth, None)
        self.depth -= 1

    def gap(self, event):
        self.base_row()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    parser = Parser()
    parser.parse(text.split("\n"))
    if parser.errors:
        output = parser.errors
    elif not parser.labels:
        output = ["empty diagram"]
    else:
        layout = Layout(parser.labels, parser.events, parser.max_depth)
        output = Renderer(parser.labels, layout).render(parser.events)
    print("\n".join(output))


if __name__ == "__main__":
    main()
