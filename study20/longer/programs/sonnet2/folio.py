#!/usr/bin/env python3
"""folio: typeset a marked-up document as plain text, or audit it.

Pipeline: split into blocks of numbered lines, parse them into a Document
(collecting errors), check references, then render or audit.
"""
import re
import sys
from dataclasses import dataclass, field

DEFAULT_WIDTH = 60
MIN_WIDTH, MAX_WIDTH = 30, 100
DIRECTIVES = ("@width", "@contents", "@section", "@table", "@note")
LABEL_PATTERN = re.compile(r"[a-z0-9-]+")
REFERENCE_PATTERN = re.compile(r"\{([a-z0-9-]+)\}")
NUMBER_PATTERN = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def collapse(text):
    return " ".join(text.split())


# ---------------------------------------------------------------- model

@dataclass
class Paragraph:
    lines: list  # (line number, text)


@dataclass
class ItemList:
    items: list  # each item is a list of (line number, text)


@dataclass
class Contents:
    pass


@dataclass
class Section:
    title: str
    number: int = 0
    kind = "section"


@dataclass
class Table:
    caption: str
    rows: list  # lists of cells, header first
    number: int = 0
    kind = "table"


@dataclass
class Note:
    text: str
    line: int
    number: int = 0  # set by the first reference
    kind = "note"


@dataclass
class Document:
    width: int = DEFAULT_WIDTH
    blocks: list = field(default_factory=list)  # printable blocks, in order
    labels: dict = field(default_factory=dict)  # label -> Section/Table/Note
    uses: dict = field(default_factory=dict)  # label -> reference count
    errors: list = field(default_factory=list)  # (line number, message)

    def of_type(self, block_type):
        return [b for b in self.blocks if isinstance(b, block_type)]

    def notes(self):
        notes = [t for t in self.labels.values() if isinstance(t, Note)]
        return sorted(notes, key=lambda note: note.number)


# ---------------------------------------------------------------- parsing

def split_blocks(lines, first_number):
    """Group trimmed lines into blocks of (line number, text)."""
    blocks, current = [], []
    for number, line in enumerate(lines, start=first_number):
        text = line.strip()
        if text:
            current.append((number, text))
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return blocks


class Parser:
    def __init__(self):
        self.document = Document()
        self.counts = {Section: 0, Table: 0}

    def parse(self, blocks):
        for position, block in enumerate(blocks):
            first = block[0][1]
            if first.startswith("@"):
                self.directive(block, is_first=position == 0)
            elif first.startswith("* "):
                self.item_list(block)
            else:
                self.document.blocks.append(Paragraph(block))
        self.check_references()
        self.document.errors.sort(key=lambda error: error[0])
        return self.document

    def error(self, line, message):
        self.document.errors.append((line, message))

    def item_list(self, block):
        items = []
        for number, text in block:
            if text.startswith("* "):
                items.append([(number, text[2:])])
            else:
                items[-1].append((number, text))
        self.document.blocks.append(ItemList(items))

    def directive(self, block, is_first):
        line, text = block[0]
        name = text.split()[0]
        if name not in DIRECTIVES:
            self.error(line, f"unknown directive {name}")
            return
        if name in ("@width", "@contents", "@section") and len(block) > 1:
            self.error(block[1][0], "extra lines")
        if name == "@width":
            self.width(line, text, is_first)
        elif name == "@contents":
            self.document.blocks.append(Contents())
        else:
            self.labelled(name, block)

    def width(self, line, text, is_first):
        args = text.split()[1:]
        if not is_first:
            self.error(line, "misplaced width")
        elif (len(args) != 1 or not re.fullmatch("[0-9]+", args[0])
              or not MIN_WIDTH <= int(args[0]) <= MAX_WIDTH):
            self.error(line, "bad width")
        else:
            self.document.width = int(args[0])

    def labelled(self, name, block):
        """Handle @section, @table and @note."""
        line, text = block[0]
        words = text.split()
        label = words[1] if len(words) > 1 else ""
        body = " ".join(words[2:])
        if name == "@note":
            body = collapse(" ".join([body] + [t for _, t in block[1:]]))

        if name == "@section":
            target = Section(body)
        elif name == "@table":
            target = Table(body, self.table_rows(block[1:]))
        else:
            target = Note(body, line)

        if not LABEL_PATTERN.fullmatch(label):
            self.error(line, f"bad label {label}".rstrip())
            return
        if label in self.document.labels:
            self.error(line, f"duplicate label {label}")
            return
        if not body:
            self.error(line, "missing text")
        elif name == "@table" and not target.rows:
            self.error(line, "empty table")

        self.document.labels[label] = target
        self.document.uses[label] = 0
        if not isinstance(target, Note):
            self.counts[type(target)] += 1
            target.number = self.counts[type(target)]
            self.document.blocks.append(target)

    def table_rows(self, lines):
        rows = []
        for number, text in lines:
            cells = [collapse(cell) for cell in text.split("|")]
            if rows and len(cells) != len(rows[0]):
                self.error(number, f"row has {len(cells)} cells, "
                                   f"expected {len(rows[0])}")
            rows.append(cells)
        return rows

    def check_references(self):
        """Count references, number notes and report unknown/unused labels."""
        document = self.document
        note_count = 0
        for block in document.blocks:
            if isinstance(block, Paragraph):
                lines = block.lines
            elif isinstance(block, ItemList):
                lines = [line for item in block.items for line in item]
            else:
                continue
            for number, text in lines:
                for label in REFERENCE_PATTERN.findall(text):
                    target = document.labels.get(label)
                    if target is None:
                        self.error(number, f"unknown label {label}")
                        continue
                    document.uses[label] += 1
                    if isinstance(target, Note) and not target.number:
                        note_count += 1
                        target.number = note_count
        for label, target in document.labels.items():
            if isinstance(target, Note) and not document.uses[label]:
                self.error(target.line, f"unused note {label}")


# ---------------------------------------------------------------- rendering

def wrap(text, width, first_prefix="", rest_prefix=""):
    lines, current, has_word = [], first_prefix, False
    for word in text.split():
        if not has_word:
            current += word
            has_word = True
        elif len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(current)
            current = rest_prefix + word
    lines.append(current.rstrip())
    return lines


class Renderer:
    def __init__(self, document):
        self.document = document

    def render(self):
        output = [getattr(self, "render_" + type(b).__name__)(b)
                  for b in self.document.blocks]
        notes = self.document.notes()
        if notes:
            output.append(self.footnotes(notes))
        return "\n\n".join("\n".join(lines) for lines in output)

    def reference(self, match):
        target = self.document.labels[match.group(1)]
        if isinstance(target, Note):
            return f"[{target.number}]"
        return f"{target.kind} {target.number}"

    def resolve(self, lines):
        return " ".join(REFERENCE_PATTERN.sub(self.reference, text)
                        for _, text in lines)

    def render_Paragraph(self, block):
        return wrap(self.resolve(block.lines), self.document.width)

    def render_ItemList(self, block):
        return [line for item in block.items
                for line in wrap(self.resolve(item), self.document.width,
                                 "- ", "  ")]

    def section_title(self, section):
        return f"{section.number}. {section.title}"

    def table_title(self, table):
        return f"Table {table.number}: {table.caption}"

    def render_Section(self, section):
        title = self.section_title(section)
        return [title, "-" * len(title)]

    def render_Contents(self, block):
        return (["Contents"]
                + [self.section_title(s)
                   for s in self.document.of_type(Section)]
                + [self.table_title(t) for t in self.document.of_type(Table)])

    def render_Table(self, table):
        header, *body = table.rows
        columns = list(zip(*table.rows))
        widths = [max(map(len, column)) for column in columns]
        numeric = [bool(body) and all(NUMBER_PATTERN.fullmatch(cell)
                                      for cell in column[1:])
                   for column in columns]

        def row(cells):
            return "  ".join(
                cell.rjust(width) if right else cell.ljust(width)
                for cell, width, right in zip(cells, widths, numeric)).rstrip()

        rule = "  ".join("-" * width for width in widths).rstrip()
        return ([self.table_title(table), row(header), rule]
                + [row(cells) for cells in body])

    def footnotes(self, notes):
        lines = ["-" * 10]
        for note in notes:
            marker = f"[{note.number}] "
            lines += wrap(note.text, self.document.width,
                          marker, " " * len(marker))
        return lines


def audit(document):
    paragraphs = len(document.of_type(Paragraph))
    items = sum(len(b.items) for b in document.of_type(ItemList))
    lines = [f"paragraphs {paragraphs}, items {items}, "
             f"sections {len(document.of_type(Section))}, "
             f"tables {len(document.of_type(Table))}, "
             f"notes {len(document.notes())}"]
    for label in sorted(document.labels):
        target = document.labels[label]
        lines.append(f"{label} {target.kind} {target.number} "
                     f"uses {document.uses[label]}")
    return "\n".join(lines)


def main():
    lines = sys.stdin.read().split("\n")
    mode = lines[0].strip()
    if mode not in ("render", "audit"):
        print("bad mode")
        return
    document = Parser().parse(split_blocks(lines[1:], first_number=2))
    if document.errors:
        output = "\n".join(f"line {line}: {message}"
                           for line, message in document.errors)
    elif mode == "render":
        output = Renderer(document).render()
    else:
        output = audit(document)
    if output:
        print(output)


if __name__ == "__main__":
    main()
