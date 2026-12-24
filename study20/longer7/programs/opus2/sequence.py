"""Draw a message sequence chart in text."""

import re
import sys
from dataclasses import dataclass, field


class ChartError(Exception):
    """A problem with one input line; the text is the message to print."""


# --- Statements -------------------------------------------------------------
# Actors are referred to by index, in declaration order.

@dataclass(frozen=True)
class Message:
    sender: int
    receiver: int
    text: str
    dashed: bool

    @property
    def to_self(self):
        return self.sender == self.receiver


@dataclass(frozen=True)
class Note:
    first: int      # first <= last
    last: int
    text: str

    @property
    def single(self):
        return self.first == self.last


@dataclass(frozen=True)
class Activity:
    actor: int
    change: int


@dataclass(frozen=True)
class FrameTitle:
    """The top of a frame, or an else row inside it."""
    text: str
    depth: int
    opens: bool


@dataclass(frozen=True)
class FrameEnd:
    depth: int


@dataclass(frozen=True)
class Gap:
    pass


@dataclass
class Chart:
    labels: list = field(default_factory=list)
    statements: list = field(default_factory=list)

    def of_type(self, kind):
        return [item for item in self.statements if isinstance(item, kind)]


# --- Parsing ----------------------------------------------------------------

def split_word(text):
    """Split into the first word and the rest without outer spaces."""
    word, _, rest = text.strip(" ").partition(" ")
    return word, rest.strip(" ")


def require(condition):
    if not condition:
        raise ChartError("bad syntax")


def parse_name(word):
    require(re.fullmatch(r"[A-Za-z0-9]{1,10}", word))
    return word


class Parser:
    ARROWS = {"->": False, "-->": True}

    def __init__(self):
        self.chart = Chart()
        self.errors = []
        self.actors = {}        # name -> index
        self.activity = []      # count per actor
        self.open_frames = []   # line numbers of the opening lines
        self.line_number = 0
        self.handlers = {
            "actor": self.do_actor,
            "note": self.do_note,
            "on": self.do_on,
            "off": self.do_off,
            "frame": self.do_frame,
            "else": self.do_else,
            "end": self.do_end,
            "gap": self.do_gap,
        }

    def parse(self, text):
        for self.line_number, raw in enumerate(text.split("\n"), 1):
            line = raw.strip(" ")
            if not line or line.startswith("#"):
                continue
            try:
                self.statement(line)
            except ChartError as error:
                self.report(self.line_number, error)
        for opened in self.open_frames:
            self.report(opened, "frame not closed")

    def report(self, line_number, message):
        self.errors.append(f"line {line_number}: {message}")

    def add(self, statement):
        self.chart.statements.append(statement)

    def find(self, name):
        if name not in self.actors:
            raise ChartError(f"unknown actor {name}")
        return self.actors[name]

    def need_frame(self):
        if not self.open_frames:
            raise ChartError("no open frame")

    def statement(self, line):
        first, rest = split_word(line)
        if first in self.handlers:
            self.handlers[first](rest)
            return
        arrow, rest = split_word(rest)
        if arrow not in self.ARROWS:
            raise ChartError("unknown statement")
        self.do_message(first, self.ARROWS[arrow], rest)

    def do_message(self, sender, dashed, rest):
        receiver, text = split_word(rest)
        names = parse_name(sender), parse_name(receiver)
        source, target = [self.find(name) for name in names]
        self.add(Message(source, target, text, dashed))

    def do_actor(self, rest):
        word, label = split_word(rest)
        name = parse_name(word)
        if name in self.actors:
            raise ChartError(f"duplicate actor {name}")
        self.actors[name] = len(self.actors)
        self.activity.append(0)
        self.chart.labels.append(label or name)

    def do_note(self, rest):
        target, text = split_word(rest)
        names = [parse_name(word) for word in target.split(",")]
        require(len(names) <= 2 and text)
        places = [self.find(name) for name in names]
        self.add(Note(min(places), max(places), text))

    def do_on(self, rest):
        actor = self.find(parse_name(rest))
        self.change_activity(actor, 1)

    def do_off(self, rest):
        actor = self.find(parse_name(rest))
        if not self.activity[actor]:
            raise ChartError(f"{rest} is not active")
        self.change_activity(actor, -1)

    def change_activity(self, actor, change):
        self.activity[actor] += change
        self.add(Activity(actor, change))

    def do_frame(self, rest):
        require(rest)
        self.open_frames.append(self.line_number)
        self.add(FrameTitle(rest, len(self.open_frames), opens=True))

    def do_else(self, rest):
        require(rest)
        self.need_frame()
        self.add(FrameTitle(rest, len(self.open_frames), opens=False))

    def do_end(self, rest):
        require(not rest)
        self.need_frame()
        self.add(FrameEnd(len(self.open_frames)))
        self.open_frames.pop()

    def do_gap(self, rest):
        require(not rest)
        self.add(Gap())


# --- Layout -----------------------------------------------------------------

def box_reach(text):
    """How far a box centred on a column reaches left and right of it."""
    width = len(text) + 4
    return width // 2, width - 1 - width // 2


class Layout:
    """Works out actor columns and frame borders for a chart with actors."""

    def __init__(self, chart):
        titles = chart.of_type(FrameTitle)
        self.depth = max((title.depth for title in titles), default=0)
        self.columns = self._place_actors(chart)
        self.edge = self._find_edge(chart, titles)

    def frame_borders(self, depth):
        return 2 * (depth - 1), self.edge + 2 * (self.depth - depth + 1)

    def _place_actors(self, chart):
        count = len(chart.labels)
        reaches = [[box_reach(label)] for label in chart.labels]
        # gaps[j]: (i, distance) pairs; column j is at least column i + distance
        gaps = [[] for _ in range(count + 1)]
        for note in chart.of_type(Note):
            if note.single:
                reaches[note.first].append(box_reach(note.text))
            else:
                gaps[note.last].append((note.first, len(note.text) - 1))
        for message in chart.of_type(Message):
            left, right = sorted((message.sender, message.receiver))
            if message.to_self:
                gaps[left + 1].append((left, len(message.text) + 7))
            else:
                gaps[right].append((left, len(message.text) + 3))
        lefts = [max(left for left, _ in boxes) for boxes in reaches]
        self.rights = [max(right for _, right in boxes) for boxes in reaches]

        columns = [2 * self.depth + lefts[0]]
        for j in range(1, count):
            gaps[j].append((j - 1, self.rights[j - 1] + lefts[j] + 2))
            columns.append(max(columns[i] + distance for i, distance in gaps[j]))
        return columns

    def _find_edge(self, chart, titles):
        last = len(self.columns) - 1
        edges = [self.columns[last] + self.rights[last]]
        for message in chart.of_type(Message):
            if message.to_self and message.sender == last:
                edges.append(self.columns[last] + 5 + len(message.text))
        for title in titles:
            left = 2 * (title.depth - 1)
            margin = 2 * (self.depth - title.depth + 1)
            edges.append(left + len(title.text) + 5 - margin)
        return max(edges)


# --- Drawing ----------------------------------------------------------------

def put(row, column, text):
    """Overwrite cells of a row (a list of characters), extending it if needed."""
    end = column + len(text)
    row.extend(" " * (end - len(row)))
    row[column:end] = text


class Renderer:
    def __init__(self, chart):
        self.chart = chart
        self.layout = Layout(chart)
        self.activity = [0] * len(chart.labels)
        self.open_depth = 0
        self.rows = []
        self.drawers = {
            Message: self.draw_message,
            Note: self.draw_note,
            Activity: self.change_activity,
            FrameTitle: self.draw_title,
            FrameEnd: self.draw_end,
            Gap: self.draw_gap,
        }

    def render(self):
        self.draw_labels()
        for statement in self.chart.statements:
            self.drawers[type(statement)](statement)
        self.base_row()
        return ["".join(row).rstrip(" ") for row in self.rows]

    def base_row(self):
        """Add a row of lifelines and open frame borders, and return it."""
        row = []
        for depth in range(1, self.open_depth + 1):
            for border in self.layout.frame_borders(depth):
                put(row, border, "|")
        for column, count in zip(self.layout.columns, self.activity):
            put(row, column, "#" if count else "|")
        self.rows.append(row)
        return row

    @staticmethod
    def draw_box(rows, left, text, inner_width):
        edge = "+" + "-" * (inner_width + 2) + "+"
        for row, line in zip(rows, (edge, f"| {text.ljust(inner_width)} |", edge)):
            put(row, left, line)

    def draw_centred_box(self, rows, actor, text):
        left = self.layout.columns[actor] - box_reach(text)[0]
        self.draw_box(rows, left, text, len(text))

    def draw_labels(self):
        rows = [[], [], []]
        for actor, label in enumerate(self.chart.labels):
            self.draw_centred_box(rows, actor, label)
        self.rows += rows

    def draw_message(self, message):
        line = "." if message.dashed else "-"
        source = self.layout.columns[message.sender]
        target = self.layout.columns[message.receiver]
        if message.to_self:
            put(self.base_row(), source + 1, line * 3 + "+")
            put(self.base_row(), source + 1, "   | " + message.text)
            put(self.base_row(), source + 1, "<" + line * 2 + "+")
            return
        left, right = sorted((source, target))
        if message.text:
            put(self.base_row(), left + 2, message.text)
        shaft = line * (right - left - 2)
        arrow = shaft + ">" if source < target else "<" + shaft
        put(self.base_row(), left + 1, arrow)

    def draw_note(self, note):
        rows = [self.base_row() for _ in range(3)]
        if note.single:
            self.draw_centred_box(rows, note.first, note.text)
        else:
            left = self.layout.columns[note.first]
            right = self.layout.columns[note.last]
            self.draw_box(rows, left - 2, note.text, right - left + 1)

    def change_activity(self, activity):
        self.activity[activity.actor] += activity.change

    def draw_frame_line(self, depth, start):
        """Add a row with a line across the frame that begins with start."""
        left, right = self.layout.frame_borders(depth)
        put(self.base_row(), left, start.ljust(right - left, "-") + "+")

    def draw_title(self, title):
        if title.opens:
            self.open_depth += 1
        self.draw_frame_line(title.depth, f"+- {title.text} ")

    def draw_end(self, end):
        self.draw_frame_line(end.depth, "+")
        self.open_depth -= 1

    def draw_gap(self, _gap):
        self.base_row()


def run(text):
    parser = Parser()
    parser.parse(text)
    if parser.errors:
        return parser.errors
    if not parser.chart.labels:
        return ["empty diagram"]
    return Renderer(parser.chart).render()


def main():
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
