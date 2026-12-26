"""Draw a message sequence chart in text."""

import re
import sys
from dataclasses import dataclass, field

NAME = r"[A-Za-z0-9]{1,10}"
NAME_RE = re.compile(NAME)
NOTE_TARGET_RE = re.compile(rf"({NAME})(?:,({NAME}))?")
ARROWS = {"->": False, "-->": True}  # arrow: whether it is dashed


class ChartError(Exception):
    """A failure to be reported against the current line."""


# --- The chart --------------------------------------------------------------
# Actors are referred to by index, in declaration order.


@dataclass(frozen=True)
class Message:
    sender: int
    receiver: int
    text: str
    dashed: bool

    @property
    def is_self(self):
        return self.sender == self.receiver


@dataclass(frozen=True)
class Note:
    first: int  # leftmost actor
    last: int
    text: str

    @property
    def is_single(self):
        return self.first == self.last


@dataclass(frozen=True)
class Activity:
    actor: int
    change: int


@dataclass(frozen=True)
class FrameOpen:
    title: str
    depth: int


@dataclass(frozen=True)
class FrameElse:
    title: str
    depth: int


@dataclass(frozen=True)
class FrameClose:
    depth: int


@dataclass(frozen=True)
class Gap:
    pass


@dataclass
class Chart:
    labels: list = field(default_factory=list)
    statements: list = field(default_factory=list)

    def of_type(self, *types):
        return [item for item in self.statements if isinstance(item, types)]


# --- Parsing ----------------------------------------------------------------


def split_word(text):
    """Split off the first word; the rest loses its outer spaces."""
    word, _, rest = text.strip(" ").partition(" ")
    return word, rest.strip(" ")


def require(condition):
    if not condition:
        raise ChartError("bad syntax")


class ChartParser:
    """Builds a chart from source text, collecting error lines."""

    def __init__(self):
        self.chart = Chart()
        self.errors = []
        self.actors = {}  # name: index
        self.active = []  # activity count per actor
        self.open_frames = []  # line numbers
        self.line_number = 0
        self.keywords = {
            "actor": self.parse_actor,
            "note": self.parse_note,
            "on": self.parse_on,
            "off": self.parse_off,
            "frame": self.parse_frame,
            "else": self.parse_else,
            "end": self.parse_end,
            "gap": self.parse_gap,
        }

    def parse(self, text):
        for self.line_number, raw in enumerate(text.split("\n"), 1):
            line = raw.strip(" ")
            if not line or line.startswith("#"):
                continue
            try:
                self.parse_statement(line)
            except ChartError as error:
                self.report(self.line_number, error)
        for number in self.open_frames:
            self.report(number, "frame not closed")
        return self.chart

    def report(self, number, message):
        self.errors.append(f"line {number}: {message}")

    def parse_statement(self, line):
        word, rest = split_word(line)
        if word in self.keywords:
            self.keywords[word](rest)
            return
        arrow, rest = split_word(rest)
        if arrow not in ARROWS:
            raise ChartError("unknown statement")
        self.parse_message(word, ARROWS[arrow], rest)

    def add(self, statement):
        self.chart.statements.append(statement)

    def actor(self, name):
        if name not in self.actors:
            raise ChartError(f"unknown actor {name}")
        return self.actors[name]

    def innermost_depth(self):
        if not self.open_frames:
            raise ChartError("no open frame")
        return len(self.open_frames)

    def parse_actor(self, rest):
        name, label = split_word(rest)
        require(NAME_RE.fullmatch(name))
        if name in self.actors:
            raise ChartError(f"duplicate actor {name}")
        self.actors[name] = len(self.actors)
        self.active.append(0)
        self.chart.labels.append(label or name)

    def parse_note(self, rest):
        target, text = split_word(rest)
        match = NOTE_TARGET_RE.fullmatch(target)
        require(match and text)
        indexes = [self.actor(name) for name in match.groups() if name is not None]
        self.add(Note(min(indexes), max(indexes), text))

    def parse_on(self, rest):
        require(NAME_RE.fullmatch(rest))
        self.change_activity(self.actor(rest), 1)

    def parse_off(self, rest):
        require(NAME_RE.fullmatch(rest))
        actor = self.actor(rest)
        if self.active[actor] == 0:
            raise ChartError(f"{rest} is not active")
        self.change_activity(actor, -1)

    def change_activity(self, actor, change):
        self.active[actor] += change
        self.add(Activity(actor, change))

    def parse_frame(self, rest):
        require(rest)
        self.open_frames.append(self.line_number)
        self.add(FrameOpen(rest, len(self.open_frames)))

    def parse_else(self, rest):
        require(rest)
        self.add(FrameElse(rest, self.innermost_depth()))

    def parse_end(self, rest):
        require(not rest)
        self.add(FrameClose(self.innermost_depth()))
        self.open_frames.pop()

    def parse_gap(self, rest):
        require(not rest)
        self.add(Gap())

    def parse_message(self, sender, dashed, rest):
        receiver, text = split_word(rest)
        require(NAME_RE.fullmatch(sender) and NAME_RE.fullmatch(receiver))
        self.add(Message(self.actor(sender), self.actor(receiver), text, dashed))


# --- Layout -----------------------------------------------------------------


def box_width(text):
    return len(text) + 4


class Layout:
    """Column positions of the actors and frame borders."""

    def __init__(self, chart):
        self.depth = max((f.depth for f in chart.of_type(FrameOpen)), default=0)
        self.columns = self._place_actors(chart)
        self.edge = self._place_edge(chart)

    def frame_borders(self, depth):
        return 2 * (depth - 1), self.edge + 2 * (self.depth - depth + 1)

    def _place_actors(self, chart):
        widths = [box_width(label) for label in chart.labels]
        gaps = [[] for _ in chart.labels]  # (earlier actor, least distance)
        self_reach = [0] * len(chart.labels)  # right end of self-messages
        for note in chart.of_type(Note):
            if note.is_single:
                widths[note.first] = max(widths[note.first], box_width(note.text))
            else:
                gaps[note.last].append((note.first, len(note.text) - 1))
        for message in chart.of_type(Message):
            length = len(message.text)
            if message.is_self:
                actor = message.sender
                self_reach[actor] = max(self_reach[actor], length + 5)
            else:
                left, right = sorted((message.sender, message.receiver))
                gaps[right].append((left, length + 3))

        left_reach = [width // 2 for width in widths]
        right_reach = [width - 1 - width // 2 for width in widths]
        columns = [2 * self.depth + left_reach[0]]
        for actor in range(1, len(widths)):
            before = actor - 1
            distance = right_reach[before] + left_reach[actor] + 2
            if self_reach[before]:
                distance = max(distance, self_reach[before] + 2)
            column = columns[before] + distance
            for earlier, least in gaps[actor]:
                column = max(column, columns[earlier] + least)
            columns.append(column)
        self.least_edge = columns[-1] + max(right_reach[-1], self_reach[-1])
        return columns

    def _place_edge(self, chart):
        edge = self.least_edge
        for frame in chart.of_type(FrameOpen, FrameElse):
            outside = 2 * (self.depth - frame.depth + 1) - 2 * (frame.depth - 1)
            edge = max(edge, len(frame.title) + 5 - outside)
        return edge


# --- Drawing ----------------------------------------------------------------


def box_rows(text, inner_width):
    border = "+" + "-" * (inner_width + 2) + "+"
    return [border, f"| {text.ljust(inner_width)} |", border]


class Row:
    """A line of cells that can be overwritten at any column."""

    def __init__(self):
        self.cells = []

    def write(self, column, text):
        end = column + len(text)
        self.cells.extend(" " * (end - len(self.cells)))
        self.cells[column:end] = text

    def __str__(self):
        return "".join(self.cells).rstrip(" ")


class Painter:
    """Draws a chart row by row, following the state of its lifelines."""

    def __init__(self, chart):
        self.chart = chart
        self.layout = Layout(chart)
        self.columns = self.layout.columns
        self.active = [0] * len(chart.labels)
        self.open_depth = 0
        self.rows = []
        self.painters = {
            Message: self.paint_message,
            Note: self.paint_note,
            Activity: self.paint_activity,
            FrameOpen: self.paint_frame_open,
            FrameElse: self.paint_frame_else,
            FrameClose: self.paint_frame_close,
            Gap: self.paint_gap,
        }

    def paint(self):
        self.paint_labels()
        for statement in self.chart.statements:
            self.painters[type(statement)](statement)
        self.add_base_row()
        return [str(row) for row in self.rows]

    def add_base_row(self):
        row = Row()
        for depth in range(1, self.open_depth + 1):
            for column in self.layout.frame_borders(depth):
                row.write(column, "|")
        for column, count in zip(self.columns, self.active):
            row.write(column, "#" if count else "|")
        self.rows.append(row)
        return row

    def paint_labels(self):
        rows = [Row() for _ in range(3)]
        for column, label in zip(self.columns, self.chart.labels):
            left = column - box_width(label) // 2
            for row, text in zip(rows, box_rows(label, len(label))):
                row.write(left, text)
        self.rows.extend(rows)

    def paint_message(self, message):
        if message.is_self:
            self.paint_self_message(message)
            return
        line = "." if message.dashed else "-"
        start, end = self.columns[message.sender], self.columns[message.receiver]
        left, right = min(start, end), max(start, end)
        shaft = line * (right - left - 2)
        if message.text:
            self.add_base_row().write(left + 2, message.text)
        self.add_base_row().write(left + 1, shaft + ">" if start < end else "<" + shaft)

    def paint_self_message(self, message):
        line = "." if message.dashed else "-"
        column = self.columns[message.sender] + 1
        for text in (line * 3 + "+", "   | " + message.text, "<" + line * 2 + "+"):
            self.add_base_row().write(column, text)

    def paint_note(self, note):
        left, right = self.columns[note.first], self.columns[note.last]
        if note.is_single:
            left -= box_width(note.text) // 2
            inner_width = len(note.text)
        else:
            inner_width = right - left + 1
            left -= 2
        for text in box_rows(note.text, inner_width):
            self.add_base_row().write(left, text)

    def paint_activity(self, activity):
        self.active[activity.actor] += activity.change

    def paint_frame_open(self, frame):
        self.open_depth = frame.depth
        self.paint_frame_line(frame.depth, f"- {frame.title} ")

    def paint_frame_else(self, frame):
        self.paint_frame_line(frame.depth, f"- {frame.title} ")

    def paint_frame_close(self, frame):
        self.paint_frame_line(frame.depth, "")
        self.open_depth = frame.depth - 1

    def paint_frame_line(self, depth, heading):
        left, right = self.layout.frame_borders(depth)
        line = "+" + heading.ljust(right - left - 1, "-") + "+"
        self.add_base_row().write(left, line)

    def paint_gap(self, _gap):
        self.add_base_row()


def run(text):
    """Return the output lines for a whole input."""
    parser = ChartParser()
    chart = parser.parse(text)
    if parser.errors:
        return parser.errors
    if not chart.labels:
        return ["empty diagram"]
    return Painter(chart).paint()


def main():
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
