"""Convert a light Markdown dialect to HTML or wrapped plain text.

A line starting with "!" is a directive:

    !format html|text     output format for the documents that follow
    !width N              wrap width for text output (20 to 120)
    !end                  render the document collected so far

Supported blocks: # headings, paragraphs, - and 1. lists (nested by two-space
indents), > quotes, ``` code fences, | tables | and --- rules.
Inline: *emphasis*, **strong**, `code`, [text](target).
"""

import html
import re
import sys
import textwrap
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field


@dataclass
class Heading:
    level: int
    text: str


@dataclass
class Paragraph:
    text: str


@dataclass
class Item:
    text: str
    children: list["ListBlock"] = field(default_factory=list)


@dataclass
class ListBlock:
    ordered: bool
    items: list[Item] = field(default_factory=list)


@dataclass
class Quote:
    text: str


@dataclass
class Code:
    language: str
    lines: list[str]


@dataclass
class Table:
    header: list[str]
    rows: list[list[str]]


@dataclass
class Rule:
    pass


Block = Heading | Paragraph | ListBlock | Quote | Code | Table | Rule
NumberedLine = tuple[int, str]

HEADING = re.compile(r"(#+)\s*(.*)")
LIST_ITEM = re.compile(r"( *)(-|\d+\.) +(.*)")
INLINE = re.compile(
    r"`(?P<code>[^`]+)`"
    r"|\*\*(?P<strong>.+?)\*\*"
    r"|\*(?P<em>[^*]+)\*"
    r"|\[(?P<label>[^\]]+)\]\((?P<target>[^)\s]*)\)"
)


class BlockParser:
    """Splits lines into blocks, recording problems as (line, message)."""

    def __init__(self, lines: list[NumberedLine]):
        self.lines = lines
        self.position = 0
        self.problems: list[tuple[int, str]] = []

    def parse(self) -> Iterator[Block]:
        while self.position < len(self.lines):
            number, line = self.lines[self.position]
            if not line.strip():
                self.position += 1
            elif line.startswith("```"):
                yield self._code(number, line)
            elif line.strip() == "---":
                self.position += 1
                yield Rule()
            elif match := HEADING.fullmatch(line):
                self.position += 1
                if heading := self._heading(number, *match.groups()):
                    yield heading
            elif line.startswith("|"):
                if table := self._table(number):
                    yield table
            elif line.startswith(">"):
                quoted = self._take_while(lambda text: text.startswith(">"))
                yield Quote(" ".join(text[1:].strip() for _, text in quoted))
            elif LIST_ITEM.fullmatch(line):
                yield from self._lists()
            else:
                yield self._paragraph()

    def _take_while(self, wanted) -> list[NumberedLine]:
        start = self.position
        while self.position < len(self.lines) and wanted(self.lines[self.position][1]):
            self.position += 1
        return self.lines[start:self.position]

    def _problem(self, number: int, message: str) -> None:
        self.problems.append((number, message))

    def _heading(self, number: int, marks: str, text: str) -> Heading | None:
        if len(marks) > 6:
            self._problem(number, f"heading level {len(marks)} is deeper than 6")
            return None
        if not text:
            self._problem(number, "heading has no text")
            return None
        return Heading(len(marks), text)

    def _code(self, number: int, fence: str) -> Code:
        self.position += 1
        body = self._take_while(lambda text: not text.startswith("```"))
        if self.position == len(self.lines):
            self._problem(number, "code fence is never closed")
        self.position += 1
        return Code(fence[3:].strip(), [text for _, text in body])

    def _table(self, number: int) -> Table | None:
        raw = self._take_while(lambda text: text.startswith("|"))
        rows = [
            (line, [cell.strip() for cell in text.strip().strip("|").split("|")])
            for line, text in raw
        ]
        if len(rows) < 2 or not all(re.fullmatch(r"-+", cell) for cell in rows[1][1]):
            self._problem(number, "table needs a |---| line under its header")
            return None
        header = rows[0][1]
        table = Table(header, [])
        for line, cells in rows[2:]:
            if len(cells) == len(header):
                table.rows.append(cells)
            else:
                self._problem(line, f"row has {len(cells)} cells, expected {len(header)}")
        return table

    def _lists(self) -> list[ListBlock]:
        """Parse consecutive item lines, nesting by indentation."""
        top: list[ListBlock] = []
        path: list[Item] = []  # the most recent item at each open depth
        for number, line in self._take_while(LIST_ITEM.fullmatch):
            indent, marker, text = LIST_ITEM.fullmatch(line).groups()
            depth = len(indent) // 2
            if len(indent) % 2 or depth > len(path):
                self._problem(number, f"unexpected list indent of {len(indent)}")
                depth = min(depth, len(path))
            siblings = path[depth - 1].children if depth else top
            ordered = marker != "-"
            if not siblings or siblings[-1].ordered != ordered:
                siblings.append(ListBlock(ordered))
            item = Item(text)
            siblings[-1].items.append(item)
            path[depth:] = [item]
        return top

    def _paragraph(self) -> Paragraph:
        starts = ("```", "|", ">", "#")
        lines = self._take_while(
            lambda text: text.strip() and text.strip() != "---"
            and not text.startswith(starts) and not LIST_ITEM.fullmatch(text)
        )
        return Paragraph(" ".join(text.strip() for _, text in lines))


# HTML output

def inline_html(text: str) -> str:
    pieces = []
    position = 0
    for match in INLINE.finditer(text):
        pieces.append(html.escape(text[position:match.start()]))
        position = match.end()
        if match["code"]:
            pieces.append(f"<code>{html.escape(match['code'])}</code>")
        elif match["strong"]:
            pieces.append(f"<strong>{inline_html(match['strong'])}</strong>")
        elif match["em"]:
            pieces.append(f"<em>{inline_html(match['em'])}</em>")
        else:
            target = html.escape(match["target"])
            pieces.append(f'<a href="{target}">{inline_html(match["label"])}</a>')
    pieces.append(html.escape(text[position:]))
    return "".join(pieces)


def list_html(block: ListBlock, indent: str = "") -> Iterator[str]:
    tag = "ol" if block.ordered else "ul"
    yield f"{indent}<{tag}>"
    for item in block.items:
        text = inline_html(item.text)
        if not item.children:
            yield f"{indent}  <li>{text}</li>"
            continue
        yield f"{indent}  <li>{text}"
        for child in item.children:
            yield from list_html(child, indent + "    ")
        yield f"{indent}  </li>"
    yield f"{indent}</{tag}>"


def table_row_html(cells: list[str], tag: str) -> str:
    return "  <tr>" + "".join(f"<{tag}>{inline_html(c)}</{tag}>" for c in cells) + "</tr>"


def to_html(blocks: Iterable[Block]) -> Iterator[str]:
    for block in blocks:
        match block:
            case Heading(level, text):
                yield f"<h{level}>{inline_html(text)}</h{level}>"
            case Paragraph(text):
                yield f"<p>{inline_html(text)}</p>"
            case Quote(text):
                yield f"<blockquote>{inline_html(text)}</blockquote>"
            case Code(language, lines):
                attribute = f' class="{html.escape(language)}"' if language else ""
                yield f"<pre><code{attribute}>{html.escape('\n'.join(lines))}</code></pre>"
            case ListBlock():
                yield from list_html(block)
            case Table(header, rows):
                yield "<table>"
                yield table_row_html(header, "th")
                yield from (table_row_html(row, "td") for row in rows)
                yield "</table>"
            case Rule():
                yield "<hr>"


# Plain text output

def inline_text(text: str) -> str:
    def plain(match: re.Match) -> str:
        if match["label"]:
            return f"{inline_text(match['label'])} <{match['target']}>"
        if match["code"]:
            return match["code"]
        return inline_text(match["strong"] or match["em"])

    return INLINE.sub(plain, text)


def wrap(text: str, width: int, first: str = "", rest: str = "") -> list[str]:
    return textwrap.wrap(
        inline_text(text), width, initial_indent=first, subsequent_indent=rest
    )


def list_text(block: ListBlock, width: int, indent: str = "") -> Iterator[str]:
    for number, item in enumerate(block.items, start=1):
        marker = f"{number}. " if block.ordered else "* "
        hanging = indent + " " * len(marker)
        yield from wrap(item.text, width, indent + marker, hanging)
        for child in item.children:
            yield from list_text(child, width, hanging)


def table_text(table: Table) -> Iterator[str]:
    rows = [[inline_text(cell) for cell in row] for row in (table.header, *table.rows)]
    widths = [max(map(len, column)) for column in zip(*rows)]
    for index, row in enumerate(rows):
        yield "  ".join(cell.ljust(size) for cell, size in zip(row, widths)).rstrip()
        if index == 0:
            yield "  ".join("-" * size for size in widths)


def block_text(block: Block, width: int) -> list[str]:
    match block:
        case Heading(level, text):
            title = inline_text(text)
            return [title, ("=" if level == 1 else "-") * len(title)]
        case Paragraph(text):
            return wrap(text, width)
        case Quote(text):
            return wrap(text, width, "  | ", "  | ")
        case Code(_, lines):
            return ["    " + line for line in lines]
        case ListBlock():
            return list(list_text(block, width))
        case Table():
            return list(table_text(block))
        case _:
            return ["-" * width]


def to_text(blocks: Iterable[Block], width: int) -> Iterator[str]:
    for index, block in enumerate(blocks):
        if index:
            yield ""
        yield from block_text(block, width)


class Converter:
    def __init__(self):
        self.format = "html"
        self.width = 60
        self.pending: list[NumberedLine] = []
        self.count = 0

    def feed(self, number: int, line: str) -> None:
        if not line.startswith("!"):
            self.pending.append((number, line))
            return
        match line[1:].split():
            case ["format", ("html" | "text") as name]:
                self.format = name
            case ["format", name]:
                report(number, f"unknown format '{name}'")
            case ["width", size] if size.isdecimal() and 20 <= int(size) <= 120:
                self.width = int(size)
            case ["width", *_]:
                report(number, "width must be a number from 20 to 120")
            case ["end"]:
                self.render()
            case _:
                report(number, f"unknown directive '{line}'")

    def render(self) -> None:
        parser = BlockParser(self.pending)
        self.pending = []
        blocks = list(parser.parse())
        for number, message in parser.problems:
            report(number, message)
        if not blocks:
            return
        self.count += 1
        print(f"=== document {self.count} ({self.format}) ===")
        lines = to_html(blocks) if self.format == "html" else to_text(blocks, self.width)
        for line in lines:
            print(line)


def report(number: int, message: str) -> None:
    print(f"line {number}: {message}")


def main() -> None:
    converter = Converter()
    for number, line in enumerate(sys.stdin, start=1):
        converter.feed(number, line.rstrip())
    converter.render()


if __name__ == "__main__":
    main()
