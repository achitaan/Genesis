"""Folio: typesets a marked-up document as plain text, or audits it.

The first line of stdin is the mode ("render" or "audit"); the rest is the
document. Pipeline: split_blocks -> Parser -> resolve_references -> output.
"""

import re
import sys
from dataclasses import dataclass, field

FIRST_DOCUMENT_LINE = 2
DEFAULT_WIDTH = 60
MIN_WIDTH, MAX_WIDTH = 30, 100
ITEM_MARKER = "* "
COLUMN_GAP = "  "
NOTES_RULE = "-" * 10

LABEL_PATTERN = re.compile(r"[a-z0-9-]+")
REFERENCE_PATTERN = re.compile(r"\{([a-z0-9-]+)\}")
WHOLE_NUMBER_PATTERN = re.compile(r"[0-9]+")
NUMBER_PATTERN = re.compile(r"-?[0-9]+(\.[0-9]+)?")


# --- Document model -------------------------------------------------------


@dataclass(frozen=True)
class Line:
    number: int
    text: str


@dataclass
class Definition:
    """A labelled thing. Notes get their number when first referenced."""

    kind = ""  # set by subclasses

    label: str
    text: str  # title, caption or note text
    line_number: int
    number: int | None = None
    uses: int = 0

    @property
    def reference_text(self):
        return f"{self.kind} {self.number}"


class Section(Definition):
    kind = "section"

    @property
    def heading(self):
        return f"{self.number}. {self.text}"


@dataclass
class Table(Definition):
    kind = "table"

    rows: list = field(default_factory=list)  # lists of cells, header first

    @property
    def heading(self):
        return f"Table {self.number}: {self.text}"


class Note(Definition):
    kind = "note"

    @property
    def reference_text(self):
        return f"[{self.number}]"


@dataclass
class Paragraph:
    lines: list


@dataclass
class ItemList:
    items: list  # each item is a list of Lines


class Contents:
    """Marks the place of a contents list."""


@dataclass
class Document:
    width: int = DEFAULT_WIDTH
    blocks: list = field(default_factory=list)  # everything rendered in place
    definitions: dict = field(default_factory=dict)  # by label

    def blocks_of(self, block_type):
        return [block for block in self.blocks if isinstance(block, block_type)]

    def notes(self):
        """Return the notes in number order; all must have been referenced."""
        notes = [d for d in self.definitions.values() if isinstance(d, Note)]
        return sorted(notes, key=lambda note: note.number)

    def text_runs(self):
        """Yield the lines of each paragraph and item, in document order."""
        for block in self.blocks:
            if isinstance(block, Paragraph):
                yield block.lines
            elif isinstance(block, ItemList):
                yield from block.items


class ErrorLog:
    def __init__(self):
        self.entries = []

    def add(self, line_number, message):
        self.entries.append((line_number, message))

    def messages(self):
        """Return messages by line; those of one line stay in added order."""
        ordered = sorted(self.entries, key=lambda entry: entry[0])
        return [f"line {number}: {message}" for number, message in ordered]


# --- Parsing --------------------------------------------------------------


class DirectiveError(Exception):
    """The first problem of a directive line."""


def normalize(text):
    return " ".join(text.split())


def split_first_word(text):
    word, *rest = text.split(maxsplit=1)
    return word, "".join(rest)


def split_blocks(text):
    """Return the blocks of the document as lists of trimmed Lines."""
    blocks = [[]]
    for number, raw in enumerate(text.split("\n"), start=FIRST_DOCUMENT_LINE):
        line = raw.strip()
        if line:
            blocks[-1].append(Line(number, line))
        elif blocks[-1]:
            blocks.append([])
    return [block for block in blocks if block]


class Parser:
    def __init__(self, errors):
        self.errors = errors
        self.document = Document()
        self.directives = {
            "@width": self.parse_width,
            "@contents": self.parse_contents,
            "@section": self.parse_section,
            "@table": self.parse_table,
            "@note": self.parse_note,
        }

    def parse(self, blocks):
        for index, lines in enumerate(blocks):
            first = lines[0].text
            if first.startswith("@"):
                self.parse_directive(lines, is_first=index == 0)
            elif first.startswith(ITEM_MARKER):
                self.document.blocks.append(self.parse_list(lines))
            else:
                self.document.blocks.append(Paragraph(lines))
        return self.document

    @staticmethod
    def parse_list(lines):
        items = []
        for line in lines:
            if line.text.startswith(ITEM_MARKER):
                items.append([Line(line.number, line.text[len(ITEM_MARKER) :])])
            else:
                items[-1].append(line)
        return ItemList(items)

    def parse_directive(self, lines, is_first):
        head, *body = lines
        name, arguments = split_first_word(head.text)
        try:
            if name not in self.directives:
                raise DirectiveError(f"unknown directive {name}")
            if name == "@width" and not is_first:
                self.reject_extra_lines(body)
                raise DirectiveError("misplaced width")
            self.directives[name](head.number, arguments, body)
        except DirectiveError as error:
            self.errors.add(head.number, str(error))

    # Directive parsers. Each reports problems of its body lines itself, then
    # raises DirectiveError for the first problem of the directive line.

    def parse_width(self, line_number, arguments, body):
        self.reject_extra_lines(body)
        if not WHOLE_NUMBER_PATTERN.fullmatch(arguments):
            raise DirectiveError("bad width")
        width = int(arguments)
        if not MIN_WIDTH <= width <= MAX_WIDTH:
            raise DirectiveError("bad width")
        self.document.width = width

    def parse_contents(self, line_number, arguments, body):
        self.reject_extra_lines(body)
        self.document.blocks.append(Contents())

    def parse_section(self, line_number, arguments, body):
        self.reject_extra_lines(body)
        label, title = self.parse_label(arguments)
        self.define(Section(label, normalize(title), line_number))

    def parse_table(self, line_number, arguments, body):
        rows = [[normalize(cell) for cell in line.text.split("|")] for line in body]
        for line, row in zip(body, rows):
            if len(row) != len(rows[0]):
                self.errors.add(
                    line.number, f"row has {len(row)} cells, expected {len(rows[0])}"
                )
        label, caption = self.parse_label(arguments)
        self.define(Table(label, normalize(caption), line_number, rows=rows))
        if not rows:
            raise DirectiveError("empty table")

    def parse_note(self, line_number, arguments, body):
        label, text = self.parse_label(arguments)
        text = " ".join([text, *(line.text for line in body)])
        self.define(Note(label, normalize(text), line_number))

    def reject_extra_lines(self, body):
        if body:
            self.errors.add(body[0].number, "extra lines")

    def parse_label(self, arguments):
        """Split off a well-formed, new label; return it and the rest."""
        if not arguments:
            raise DirectiveError("bad label")
        label, rest = split_first_word(arguments)
        if not LABEL_PATTERN.fullmatch(label):
            raise DirectiveError(f"bad label {label}")
        if label in self.document.definitions:
            raise DirectiveError(f"duplicate label {label}")
        return label, rest

    def define(self, definition):
        """Register a definition, even if it then proves to lack text."""
        self.document.definitions[definition.label] = definition
        if not isinstance(definition, Note):
            self.document.blocks.append(definition)
            definition.number = len(self.document.blocks_of(type(definition)))
        if not definition.text:
            raise DirectiveError("missing text")


def resolve_references(document, errors):
    """Count uses, number the notes and report unknown and unused labels."""
    note_count = 0
    for lines in document.text_runs():
        for line in lines:
            for label in REFERENCE_PATTERN.findall(line.text):
                definition = document.definitions.get(label)
                if definition is None:
                    errors.add(line.number, f"unknown label {label}")
                    continue
                definition.uses += 1
                if definition.number is None:
                    note_count += 1
                    definition.number = note_count
    for definition in document.definitions.values():
        if isinstance(definition, Note) and not definition.uses:
            errors.add(definition.line_number, f"unused note {definition.label}")


# --- Rendering ------------------------------------------------------------


def wrap(text, width, marker=""):
    """Fill lines with words; lines after the first align with the marker."""
    lines = []
    current = marker
    is_line_empty = True
    for word in text.split():
        if is_line_empty:
            current += word
        elif len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(current)
            current = " " * len(marker) + word
        is_line_empty = False
    lines.append(current)
    return lines


def render_table(table):
    header, *body = table.rows
    widths = [max(map(len, column)) for column in zip(*table.rows)]
    right_aligned = [
        bool(body) and all(NUMBER_PATTERN.fullmatch(row[index]) for row in body)
        for index in range(len(header))
    ]

    def render_row(cells):
        padded = [
            cell.rjust(width) if is_right else cell.ljust(width)
            for cell, width, is_right in zip(cells, widths, right_aligned)
        ]
        return COLUMN_GAP.join(padded).rstrip()

    rule = render_row(["-" * width for width in widths])
    return [table.heading, render_row(header), rule, *map(render_row, body)]


class Renderer:
    def __init__(self, document):
        self.document = document

    def render(self):
        """Return the lines of the whole document."""
        blocks = [self.render_block(block) for block in self.document.blocks]
        notes = self.document.notes()
        if notes:
            blocks.append(self.render_notes(notes))
        lines = []
        for block in blocks:
            if lines:
                lines.append("")
            lines += block
        return lines

    def render_block(self, block):
        if isinstance(block, Section):
            return [block.heading, "-" * len(block.heading)]
        if isinstance(block, Table):
            return render_table(block)
        if isinstance(block, Contents):
            return self.render_contents()
        if isinstance(block, ItemList):
            return [line for item in block.items for line in self.fill(item, "- ")]
        return self.fill(block.lines)

    def render_contents(self):
        entries = self.document.blocks_of(Section) + self.document.blocks_of(Table)
        return ["Contents", *(entry.heading for entry in entries)]

    def render_notes(self, notes):
        lines = [NOTES_RULE]
        for note in notes:
            lines += wrap(note.text, self.document.width, f"{note.reference_text} ")
        return lines

    def fill(self, lines, marker=""):
        """Replace the references in a paragraph or item, then wrap it."""
        text = REFERENCE_PATTERN.sub(
            lambda match: self.document.definitions[match[1]].reference_text,
            " ".join(line.text for line in lines),
        )
        return wrap(text, self.document.width, marker)


def render(document):
    return Renderer(document).render()


# --- Audit ----------------------------------------------------------------


def audit(document):
    """Return the lines of the audit."""
    counts = {
        "paragraphs": len(document.blocks_of(Paragraph)),
        "items": sum(len(block.items) for block in document.blocks_of(ItemList)),
        "sections": len(document.blocks_of(Section)),
        "tables": len(document.blocks_of(Table)),
        "notes": len(document.notes()),
    }
    lines = [", ".join(f"{name} {count}" for name, count in counts.items())]
    for label, definition in sorted(document.definitions.items()):
        lines.append(
            f"{label} {definition.kind} {definition.number} uses {definition.uses}"
        )
    return lines


# --- Command line ---------------------------------------------------------

MODES = {"render": render, "audit": audit}


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.set_int_max_str_digits(0)  # an oversized @width is only a bad width

    mode, _, text = sys.stdin.read().partition("\n")
    produce_output = MODES.get(mode.strip())
    if produce_output is None:
        print("bad mode")
        return
    errors = ErrorLog()
    document = Parser(errors).parse(split_blocks(text))
    resolve_references(document, errors)
    for line in errors.messages() or produce_output(document):
        print(line)


if __name__ == "__main__":
    main()
