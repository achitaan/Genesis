#!/usr/bin/env python3
"""folio: typeset a marked-up document as plain text.

The pipeline is: split into blocks -> parse (collecting errors) ->
check references -> render or audit.
"""

import re
import sys
from dataclasses import dataclass, field

DEFAULT_WIDTH = 60
MIN_WIDTH, MAX_WIDTH = 30, 100

LABEL = re.compile(r"[a-z0-9-]+")
REFERENCE = re.compile(r"\{([a-z0-9-]+)\}")
NUMERIC_CELL = re.compile(r"-?[0-9]+(\.[0-9]+)?")
ITEM_MARKER = "* "


def squeeze(text):
    """Collapse runs of whitespace to single spaces."""
    return " ".join(text.split())


# ---------------------------------------------------------------- model

@dataclass
class Line:
    number: int
    text: str  # already trimmed


@dataclass
class Paragraph:
    lines: list


@dataclass
class ItemList:
    items: list  # each item is a list of Line


@dataclass
class Section:
    title: str
    number: int = 0


@dataclass
class Table:
    caption: str
    rows: list  # lists of cells; the first is the header
    number: int = 0


@dataclass
class Note:
    text: str
    line: int
    number: int = 0  # assigned at first reference


@dataclass
class Contents:
    pass


@dataclass
class Label:
    target: object  # Section, Table or Note
    uses: int = 0

    @property
    def kind(self):
        return type(self.target).__name__.lower()


@dataclass
class Document:
    width: int = DEFAULT_WIDTH
    blocks: list = field(default_factory=list)
    labels: dict = field(default_factory=dict)

    def of_type(self, cls):
        return [b for b in self.blocks if isinstance(b, cls)]

    def text_runs(self):
        """Every run of lines that may contain references, in order."""
        for block in self.blocks:
            if isinstance(block, Paragraph):
                yield block.lines
            elif isinstance(block, ItemList):
                yield from block.items

    def notes_in_order(self):
        notes = [
            label.target
            for label in self.labels.values()
            if isinstance(label.target, Note)
        ]
        return sorted(notes, key=lambda note: note.number)


# ---------------------------------------------------------------- parsing

def split_blocks(lines, first_number):
    block = []
    for number, raw in enumerate(lines, start=first_number):
        text = raw.strip()
        if text:
            block.append(Line(number, text))
        elif block:
            yield block
            block = []
    if block:
        yield block


class Parser:
    def __init__(self):
        self.document = Document()
        self.errors = []  # (line number, message)
        self.counters = {Section: 0, Table: 0}
        self.directives = {
            "@width": self.width,
            "@contents": self.contents,
            "@section": self.section,
            "@table": self.table,
            "@note": self.note,
        }

    def error(self, line, message):
        self.errors.append((line, message))

    def parse(self, blocks):
        for index, lines in enumerate(blocks):
            first = lines[0].text
            if first.startswith("@"):
                name, *words = first.split()
                handler = self.directives.get(name)
                if handler is None:
                    self.error(lines[0].number, f"unknown directive {name}")
                else:
                    handler(words, lines, index)
            elif first.startswith(ITEM_MARKER):
                self.item_list(lines)
            else:
                self.document.blocks.append(Paragraph(lines))
        self.check_references()
        # Stable sort: errors on one line keep the order they were found in.
        self.errors.sort(key=lambda error: error[0])
        return self.document

    def item_list(self, lines):
        items = []
        for line in lines:
            if line.text.startswith(ITEM_MARKER):
                items.append([Line(line.number, line.text[len(ITEM_MARKER):])])
            else:
                items[-1].append(line)
        self.document.blocks.append(ItemList(items))

    def reject_extra_lines(self, lines):
        if len(lines) > 1:
            self.error(lines[1].number, "extra lines")

    def width(self, words, lines, index):
        number = lines[0].number
        if index != 0:
            self.error(number, "misplaced width")
        elif (
            len(words) == 1
            and re.fullmatch(r"0*[0-9]{1,3}", words[0])
            and MIN_WIDTH <= int(words[0][-3:]) <= MAX_WIDTH
        ):
            self.document.width = int(words[0][-3:])
        else:
            self.error(number, "bad width")
        self.reject_extra_lines(lines)

    def contents(self, words, lines, index):
        self.document.blocks.append(Contents())
        self.reject_extra_lines(lines)

    def claim_label(self, words, line, target):
        """Validate and define a label; return False if it was rejected."""
        label = words[0] if words else ""
        if not LABEL.fullmatch(label):
            self.error(line, f"bad label {label}".rstrip())
        elif label in self.document.labels:
            self.error(line, f"duplicate label {label}")
        else:
            self.document.labels[label] = Label(target)
            return True
        return False

    def add_numbered(self, block):
        self.counters[type(block)] += 1
        block.number = self.counters[type(block)]
        self.document.blocks.append(block)

    def section(self, words, lines, index):
        number = lines[0].number
        section = Section(" ".join(words[1:]))
        if self.claim_label(words, number, section):
            if not section.title:
                self.error(number, "missing text")
            self.add_numbered(section)
        self.reject_extra_lines(lines)

    def table(self, words, lines, index):
        number = lines[0].number
        rows = [
            [squeeze(cell) for cell in line.text.split("|")] for line in lines[1:]
        ]
        table = Table(" ".join(words[1:]), rows)
        if self.claim_label(words, number, table):
            if not table.caption:
                self.error(number, "missing text")
            elif not rows:
                self.error(number, "empty table")
            self.add_numbered(table)
        for line, row in zip(lines[1:], rows):
            if len(row) != len(rows[0]):
                self.error(
                    line.number,
                    f"row has {len(row)} cells, expected {len(rows[0])}",
                )

    def note(self, words, lines, index):
        number = lines[0].number
        text = squeeze(" ".join(words[1:] + [line.text for line in lines[1:]]))
        if self.claim_label(words, number, Note(text, number)) and not text:
            self.error(number, "missing text")

    def check_references(self):
        """Count label uses, number notes and report bad or unused ones."""
        labels = self.document.labels
        note_count = 0
        for run in self.document.text_runs():
            for line in run:
                for name in REFERENCE.findall(line.text):
                    label = labels.get(name)
                    if label is None:
                        self.error(line.number, f"unknown label {name}")
                        continue
                    label.uses += 1
                    if label.kind == "note" and not label.target.number:
                        note_count += 1
                        label.target.number = note_count
        for name, label in labels.items():
            if label.kind == "note" and not label.uses:
                self.error(label.target.line, f"unused note {name}")


# ---------------------------------------------------------------- output

def wrap(text, width, first_prefix="", rest_prefix=""):
    """Greedy wrap; a word that cannot fit gets a line to itself."""
    lines = []
    current, prefix = "", first_prefix
    for word in text.split():
        if not current:
            current = word
        elif len(prefix) + len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(prefix + current)
            current, prefix = word, rest_prefix
    if current:
        lines.append(prefix + current)
    return lines


class Renderer:
    def __init__(self, document):
        self.document = document

    def render(self):
        renderers = {
            Paragraph: self.paragraph,
            ItemList: self.item_list,
            Section: self.section,
            Table: self.table,
            Contents: self.contents,
        }
        chunks = [renderers[type(b)](b) for b in self.document.blocks]
        notes = self.document.notes_in_order()
        if notes:
            chunks.append(self.footnotes(notes))
        return "\n\n".join("\n".join(chunk) for chunk in chunks)

    def resolve(self, lines):
        def replacement(match):
            label = self.document.labels[match.group(1)]
            number = label.target.number
            if label.kind == "note":
                return f"[{number}]"
            return f"{label.kind} {number}"

        return REFERENCE.sub(replacement, " ".join(line.text for line in lines))

    def paragraph(self, block):
        return wrap(self.resolve(block.lines), self.document.width)

    def item_list(self, block):
        output = []
        for item in block.items:
            output += wrap(self.resolve(item), self.document.width, "- ", "  ")
        return output

    def section(self, block):
        heading = f"{block.number}. {block.title}"
        return [heading, "-" * len(heading)]

    def table(self, block):
        header, *body = block.rows
        columns = list(zip(*block.rows))
        widths = [max(map(len, column)) for column in columns]
        numeric = [
            bool(body) and all(NUMERIC_CELL.fullmatch(c) for c in column[1:])
            for column in columns
        ]

        def format_row(row):
            cells = (
                cell.rjust(width) if right else cell.ljust(width)
                for cell, width, right in zip(row, widths, numeric)
            )
            return "  ".join(cells).rstrip()

        return [
            f"Table {block.number}: {block.caption}",
            format_row(header),
            "  ".join("-" * width for width in widths).rstrip(),
            *map(format_row, body),
        ]

    def contents(self, block):
        return [
            "Contents",
            *(f"{s.number}. {s.title}" for s in self.document.of_type(Section)),
            *(
                f"Table {t.number}: {t.caption}"
                for t in self.document.of_type(Table)
            ),
        ]

    def footnotes(self, notes):
        output = ["-" * 10]
        for note in notes:
            marker = f"[{note.number}] "
            output += wrap(
                note.text, self.document.width, marker, " " * len(marker)
            )
        return output


def audit(document):
    items = sum(len(b.items) for b in document.of_type(ItemList))
    lines = [
        f"paragraphs {len(document.of_type(Paragraph))}, items {items}, "
        f"sections {len(document.of_type(Section))}, "
        f"tables {len(document.of_type(Table))}, "
        f"notes {len(document.notes_in_order())}"
    ]
    for name, label in sorted(document.labels.items()):
        lines.append(f"{name} {label.kind} {label.target.number} uses {label.uses}")
    return "\n".join(lines)


def main():
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    mode, *body = sys.stdin.read().split("\n")
    mode = mode.strip()
    if mode not in ("render", "audit"):
        print("bad mode")
        return
    parser = Parser()
    document = parser.parse(split_blocks(body, first_number=2))
    if parser.errors:
        for line, message in parser.errors:
            print(f"line {line}: {message}")
        return
    output = Renderer(document).render() if mode == "render" else audit(document)
    if output:
        print(output)


if __name__ == "__main__":
    main()
