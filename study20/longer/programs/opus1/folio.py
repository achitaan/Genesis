"""folio: typeset a marked-up document as plain text, or audit its contents.

The first line of stdin is the mode ("render" or "audit"); the rest is the
document. DocumentParser builds a Document and collects every error; render()
and audit() turn an error-free Document into output lines.
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field

DEFAULT_WIDTH = 60
MIN_WIDTH, MAX_WIDTH = 30, 100

LABEL_PATTERN = re.compile(r"[a-z0-9-]+")
REFERENCE_PATTERN = re.compile(r"\{([a-z0-9-]+)\}")
NUMBER_PATTERN = re.compile(r"-?[0-9]+(\.[0-9]+)?")

ITEM_MARK = "* "
COLUMN_GAP = "  "
NOTES_RULE = "-" * 10


# --------------------------------------------------------------------------
# Document model


@dataclass
class Paragraph:
    text: str


@dataclass
class ItemList:
    items: list


@dataclass
class Contents:
    pass


@dataclass
class Section:
    label: str
    title: str
    number: int = 0

    kind = "section"

    @property
    def reference(self):
        return f"section {self.number}"

    @property
    def heading(self):
        return f"{self.number}. {self.title}"


@dataclass
class Table:
    label: str
    caption: str
    rows: list  # of lists of cells; the first row is the header
    number: int = 0

    kind = "table"

    @property
    def reference(self):
        return f"table {self.number}"

    @property
    def heading(self):
        return f"Table {self.number}: {self.caption}"


@dataclass
class Note:
    label: str
    text: str
    line: int
    number: int = 0

    kind = "note"

    @property
    def reference(self):
        return f"[{self.number}]"


@dataclass
class Document:
    width: int = DEFAULT_WIDTH
    blocks: list = field(default_factory=list)
    labels: dict = field(default_factory=dict)  # label -> Section, Table or Note
    uses: Counter = field(default_factory=Counter)  # label -> reference count

    def of_type(self, block_type):
        return [block for block in self.blocks if isinstance(block, block_type)]

    def notes_in_order(self):
        return sorted(self.of_type(Note), key=lambda note: note.number)


# --------------------------------------------------------------------------
# Parsing


@dataclass(frozen=True)
class Line:
    number: int
    text: str


class DirectiveError(Exception):
    """The one problem reported for a directive line."""


def squeeze(text):
    """Trim, and turn every run of whitespace into one space."""
    return " ".join(text.split())


def join_lines(lines):
    return squeeze(" ".join(line.text for line in lines))


def split_first_word(text):
    """Return the first word (maybe empty) and the squeezed rest."""
    word, _, rest = squeeze(text).partition(" ")
    return word, rest


def split_blocks(lines):
    """Group trimmed lines into blocks separated by blank lines."""
    blocks = []
    in_block = False
    for line in lines:
        if not line.text:
            in_block = False
            continue
        if not in_block:
            blocks.append([])
            in_block = True
        blocks[-1].append(line)
    return blocks


class DocumentParser:
    def __init__(self):
        self.document = Document()
        self.errors = []  # (line number, message)
        self.references = []  # (line number, label), in document order
        self.directives = {
            "@width": self.parse_width,
            "@contents": self.parse_contents,
            "@section": self.parse_section,
            "@table": self.parse_table,
            "@note": self.parse_note,
        }

    def parse(self, lines):
        for position, block in enumerate(split_blocks(lines)):
            if block[0].text.startswith("@"):
                self.parse_directive(block, is_first=position == 0)
            elif block[0].text.startswith(ITEM_MARK):
                self.parse_list(block)
            else:
                self.parse_paragraph(block)
        self.resolve_references()
        self.number_blocks()
        self.errors.sort(key=lambda error: error[0])  # stable within a line
        return self.document

    def error(self, line_number, message):
        self.errors.append((line_number, message))

    # Text blocks

    def parse_paragraph(self, block):
        self.collect_references(block)
        self.document.blocks.append(Paragraph(join_lines(block)))

    def parse_list(self, block):
        self.collect_references(block)
        items = []
        for line in block:
            if line.text.startswith(ITEM_MARK):
                items.append([Line(line.number, line.text[len(ITEM_MARK):])])
            else:
                items[-1].append(line)
        self.document.blocks.append(ItemList([join_lines(item) for item in items]))

    def collect_references(self, block):
        # Labels hold no whitespace, so a reference never spans two lines.
        for line in block:
            for label in REFERENCE_PATTERN.findall(line.text):
                self.references.append((line.number, label))

    # Directives. Each parser reports problems on following lines itself and
    # raises DirectiveError for the first problem of the directive line.

    def parse_directive(self, block, is_first):
        name, arguments = split_first_word(block[0].text)
        try:
            if name not in self.directives:
                raise DirectiveError(f"unknown directive {name}")
            if name == "@width" and not is_first:
                self.reject_extra_lines(block)
                raise DirectiveError("misplaced width")
            self.directives[name](block, arguments)
        except DirectiveError as error:
            self.error(block[0].number, str(error))

    def reject_extra_lines(self, block):
        if len(block) > 1:
            self.error(block[1].number, "extra lines")

    def parse_width(self, block, arguments):
        self.reject_extra_lines(block)
        if not re.fullmatch("[0-9]+", arguments):
            raise DirectiveError("bad width")
        width = int(arguments)
        if not MIN_WIDTH <= width <= MAX_WIDTH:
            raise DirectiveError("bad width")
        self.document.width = width

    def parse_contents(self, block, _arguments):
        self.reject_extra_lines(block)
        self.document.blocks.append(Contents())

    def parse_section(self, block, arguments):
        self.reject_extra_lines(block)
        label, title = split_first_word(arguments)
        self.define(Section(label, title))
        self.require_text(title)

    def parse_table(self, block, arguments):
        label, caption = split_first_word(arguments)
        rows = self.parse_rows(block[1:])
        self.define(Table(label, caption, rows))
        self.require_text(caption)
        if not rows:
            raise DirectiveError("empty table")

    def parse_rows(self, lines):
        rows = [[squeeze(cell) for cell in line.text.split("|")] for line in lines]
        for line, row in zip(lines, rows):
            if len(row) != len(rows[0]):
                self.error(
                    line.number, f"row has {len(row)} cells, expected {len(rows[0])}"
                )
        return rows

    def parse_note(self, block, arguments):
        label, first_text = split_first_word(arguments)
        text = squeeze(f"{first_text} {join_lines(block[1:])}")
        self.define(Note(label, text, block[0].number))
        self.require_text(text)

    def define(self, block):
        """Add a labelled block, provided its label is well formed and new."""
        if not LABEL_PATTERN.fullmatch(block.label):
            raise DirectiveError(f"bad label {block.label}".rstrip())
        if block.label in self.document.labels:
            raise DirectiveError(f"duplicate label {block.label}")
        self.document.labels[block.label] = block
        self.document.blocks.append(block)

    @staticmethod
    def require_text(text):
        if not text:
            raise DirectiveError("missing text")

    # Whole-document steps

    def resolve_references(self):
        document = self.document
        for line_number, label in self.references:
            if label not in document.labels:
                self.error(line_number, f"unknown label {label}")
            document.uses[label] += 1
        for note in document.of_type(Note):
            if not document.uses[note.label]:
                self.error(note.line, f"unused note {note.label}")

    def number_blocks(self):
        document = self.document
        # A Counter keeps first-use order, which is how notes are numbered.
        used = [document.labels.get(label) for label in document.uses]
        notes = [block for block in used if isinstance(block, Note)]
        for group in (document.of_type(Section), document.of_type(Table), notes):
            for number, block in enumerate(group, 1):
                block.number = number


# --------------------------------------------------------------------------
# Rendering


def wrap(text, width, marker=""):
    """Fill lines greedily; the marker starts the first, others are indented."""
    indent = " " * len(marker)
    first, *words = text.split()
    lines = [marker + first]
    for word in words:
        if len(lines[-1]) + 1 + len(word) <= width:
            lines[-1] += " " + word
        else:
            lines.append(indent + word)
    return lines


def render_section(section):
    return [section.heading, "-" * len(section.heading)]


def render_table(table):
    header, *body = table.rows
    widths = [max(map(len, column)) for column in zip(*table.rows)]
    right_aligned = [
        bool(body) and all(NUMBER_PATTERN.fullmatch(row[index]) for row in body)
        for index in range(len(header))
    ]

    def layout(row):
        cells = [
            cell.rjust(width) if right else cell.ljust(width)
            for cell, width, right in zip(row, widths, right_aligned)
        ]
        return COLUMN_GAP.join(cells).rstrip()

    rule = layout(["-" * width for width in widths])
    return [table.heading, layout(header), rule, *map(layout, body)]


def render_contents(document):
    entries = document.of_type(Section) + document.of_type(Table)
    return ["Contents"] + [entry.heading for entry in entries]


def render_notes(notes, width):
    lines = [NOTES_RULE]
    for note in notes:
        lines += wrap(note.text, width, f"{note.reference} ")
    return lines


def render(document):
    def replace_references(text):
        return REFERENCE_PATTERN.sub(
            lambda match: document.labels[match.group(1)].reference, text
        )

    rendered = []  # one list of lines per visible block
    for block in document.blocks:
        match block:
            case Paragraph():
                text = replace_references(block.text)
                rendered.append(wrap(text, document.width))
            case ItemList():
                lines = []
                for item in block.items:
                    lines += wrap(replace_references(item), document.width, "- ")
                rendered.append(lines)
            case Section():
                rendered.append(render_section(block))
            case Table():
                rendered.append(render_table(block))
            case Contents():
                rendered.append(render_contents(document))
    notes = document.notes_in_order()
    if notes:
        rendered.append(render_notes(notes, document.width))

    output = []
    for lines in rendered:
        if output:
            output.append("")
        output += lines
    return output


# --------------------------------------------------------------------------
# Auditing


def audit(document):
    counts = {
        "paragraphs": len(document.of_type(Paragraph)),
        "items": sum(len(block.items) for block in document.of_type(ItemList)),
        "sections": len(document.of_type(Section)),
        "tables": len(document.of_type(Table)),
        "notes": len(document.of_type(Note)),
    }
    lines = [", ".join(f"{name} {count}" for name, count in counts.items())]
    for label, block in sorted(document.labels.items()):
        uses = document.uses[label]
        lines.append(f"{label} {block.kind} {block.number} uses {uses}")
    return lines


MODES = {"render": render, "audit": audit}


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.set_int_max_str_digits(0)
    mode, *texts = sys.stdin.read().split("\n")
    produce = MODES.get(mode.strip())
    if produce is None:
        print("bad mode")
        return
    parser = DocumentParser()
    document = parser.parse(
        [Line(number, text.strip()) for number, text in enumerate(texts, 2)]
    )
    if parser.errors:
        output = [f"line {number}: {message}" for number, message in parser.errors]
    else:
        output = produce(document)
    for line in output:
        print(line)


if __name__ == "__main__":
    main()
