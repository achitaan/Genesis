"""Render a practical subset of Markdown as wrapped plain text.

Input is a Markdown document on stdin.  Lines of the form ``%key value`` are
renderer directives: ``%width N``, ``%links inline|notes`` and
``%toc on|off``.  Problems never stop the rendering; they are collected and
listed after the document.
"""

from __future__ import annotations

import re
import sys
import textwrap
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterator

MIN_WIDTH = 20
MAX_WIDTH = 200


class LinkStyle(Enum):
    INLINE = "inline"
    NOTES = "notes"


class Align(Enum):
    LEFT = "<"
    RIGHT = ">"
    CENTER = "^"


@dataclass
class Options:
    width: int = 60
    links: LinkStyle = LinkStyle.NOTES
    toc: bool = False


@dataclass
class Context:
    """State shared by all blocks while one document is rendered."""

    options: Options
    references: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def note_number(self, url: str) -> int:
        if url not in self.notes:
            self.notes.append(url)
        return self.notes.index(url) + 1

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)


# --------------------------------------------------------------------------
# Inline markup


class InlineRenderer:
    """Translates spans such as emphasis, code and links to plain text."""

    TOKEN = re.compile(
        r"\\(?P<escape>[\\`*_\[\]()#!|])"
        r"|`(?P<code>[^`]+)`"
        r"|(?P<image>!)?\[(?P<label>[^\]]*)\]"
        r"(?:\((?P<url>[^)\s]*)\)|\[(?P<ref>[^\]]*)\])"
        r"|\*\*(?P<strong>.+?)\*\*"
        r"|\*(?P<star>[^*\s](?:[^*]*[^*\s])?)\*"
        r"|\b_(?P<under>[^_\s](?:[^_]*[^_\s])?)_\b"
    )

    def __init__(self, context: Context) -> None:
        self.context = context

    def render(self, text: str) -> str:
        return self.TOKEN.sub(self._replace, text)

    def _replace(self, match: re.Match[str]) -> str:
        kind = match.lastgroup
        if kind == "escape":
            return match["escape"]
        if kind == "code":
            return f"'{match['code']}'"
        if kind == "strong":
            return self.render(match["strong"]).upper()
        if kind in ("star", "under"):
            return f"_{self.render(match[kind])}_"
        return self._link(match)

    def _link(self, match: re.Match[str]) -> str:
        label = self.render(match["label"])
        url = match["url"]
        if url is None:
            key = (match["ref"] or match["label"]).lower()
            url = self.context.references.get(key)
            if url is None:
                self.context.warn(f"undefined link reference '{key}'")
                return label
        if not url:
            self.context.warn(f"empty link target for '{label}'")
            return label
        if match["image"]:
            return f"[image: {label or url}]"
        match self.context.options.links:
            case LinkStyle.INLINE:
                return f"{label} <{url}>"
            case LinkStyle.NOTES:
                return f"{label} [{self.context.note_number(url)}]"


# --------------------------------------------------------------------------
# Blocks


class Block(ABC):
    """One vertical piece of the document."""

    @abstractmethod
    def render(self, inline: InlineRenderer, width: int) -> list[str]:
        """Return the finished lines, none of which has a line ending."""


@dataclass
class Heading(Block):
    level: int
    text: str
    number: str = ""

    def render(self, inline: InlineRenderer, width: int) -> list[str]:
        title = inline.render(self.text)
        if self.number:
            title = f"{self.number} {title}"
        if self.level == 1:
            return [title.upper().center(width).rstrip(), "=" * width]
        lines = textwrap.wrap(title, width) or [""]
        if self.level == 2:
            lines.append("-" * max(map(len, lines)))
        return lines


@dataclass
class Paragraph(Block):
    text: str

    def render(self, inline: InlineRenderer, width: int) -> list[str]:
        lines: list[str] = []
        for part in self.text.split("\n"):  # hard breaks survive parsing
            lines += textwrap.wrap(inline.render(part), width)
        return lines


@dataclass
class CodeBlock(Block):
    language: str
    lines: list[str]

    def render(self, inline: InlineRenderer, width: int) -> list[str]:
        caption = [f"    ({self.language})"] if self.language else []
        return caption + [f"    | {line}".rstrip() for line in self.lines]


class Rule(Block):
    def render(self, inline: InlineRenderer, width: int) -> list[str]:
        return ["* * *".center(width).rstrip()]


@dataclass
class Quote(Block):
    children: list[Block]

    def render(self, inline: InlineRenderer, width: int) -> list[str]:
        inner = render_blocks(self.children, inline, max(width - 2, MIN_WIDTH // 2))
        return [f"> {line}".rstrip() for line in inner]


@dataclass
class ListItem:
    marker: str
    text: str
    depth: int


@dataclass
class ListBlock(Block):
    items: list[ListItem]

    BULLETS = "*-+"

    def render(self, inline: InlineRenderer, width: int) -> list[str]:
        lines: list[str] = []
        counters: dict[int, int] = {}
        for item in self.items:
            for deeper in [d for d in counters if d > item.depth]:
                del counters[deeper]
            if item.marker.isdigit():
                counters[item.depth] = counters.get(item.depth, int(item.marker) - 1) + 1
                label = f"{counters[item.depth]}."
            else:
                label = self.BULLETS[item.depth % len(self.BULLETS)]
            text = item.text
            if task := re.match(r"\[([ xX])\]\s+(.*)", text):
                label += " [done]" if task[1] in "xX" else " [todo]"
                text = task[2]
            lead = "  " * item.depth + label + " "
            lines += textwrap.wrap(
                inline.render(text), max(width, len(lead) + 10),
                initial_indent=lead, subsequent_indent=" " * len(lead),
            ) or [lead.rstrip()]
        return lines


@dataclass
class Table(Block):
    header: list[str]
    aligns: list[Align]
    rows: list[list[str]]

    def render(self, inline: InlineRenderer, width: int) -> list[str]:
        columns = len(self.header)
        grid = [[inline.render(cell) for cell in self.header]]
        for number, row in enumerate(self.rows, start=1):
            if len(row) != columns:
                inline.context.warn(
                    f"table row {number} has {len(row)} cells, expected {columns}")
            padded = (row + [""] * columns)[:columns]
            grid.append([inline.render(cell) for cell in padded])
        sizes = [max(map(len, column)) for column in zip(*grid)]

        def layout(row: list[str]) -> str:
            cells = (f"{c:{a.value}{s}}" for c, a, s in zip(row, self.aligns, sizes))
            return " | ".join(cells).rstrip()

        separator = "-+-".join("-" * size for size in sizes)
        return [layout(grid[0]), separator, *map(layout, grid[1:])]


def render_blocks(blocks: list[Block], inline: InlineRenderer, width: int) -> list[str]:
    lines: list[str] = []
    for index, block in enumerate(blocks):
        if index:
            lines.append("")
        lines += block.render(inline, width)
    return lines


# --------------------------------------------------------------------------
# Parsing


class BlockParser:
    """Splits lines into blocks; quotes are parsed recursively."""

    FENCE = re.compile(r"```\s*(\S*)\s*$")
    HEADING = re.compile(r"(#{1,6})\s+(.*?)\s*#*$")
    RULE = re.compile(r"\s*([-*_])(?:\s*\1){2,}\s*$")
    ITEM = re.compile(r"(\s*)(?:[-*+]|(\d+)[.)])\s+(.*)$")
    TABLE_RULE = re.compile(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")

    def __init__(self, lines: list[str], context: Context) -> None:
        self.lines = lines
        self.context = context
        self.position = 0

    def parse(self) -> list[Block]:
        return list(self._blocks())

    def _peek(self) -> str | None:
        return self.lines[self.position] if self.position < len(self.lines) else None

    def _take_while(self, accept: Callable[[str], bool]) -> list[str]:
        start = self.position
        while (line := self._peek()) is not None and accept(line):
            self.position += 1
        return self.lines[start:self.position]

    def _blocks(self) -> Iterator[Block]:
        while (line := self._peek()) is not None:
            if not line.strip():
                self.position += 1
            elif fence := self.FENCE.match(line):
                yield self._code(fence[1])
            elif heading := self.HEADING.match(line):
                self.position += 1
                yield Heading(len(heading[1]), heading[2])
            elif self.RULE.match(line):
                self.position += 1
                yield Rule()
            elif line.startswith(">"):
                quoted = self._take_while(lambda text: text.startswith(">"))
                inner = [re.sub(r"^> ?", "", text) for text in quoted]
                yield Quote(BlockParser(inner, self.context).parse())
            elif self.ITEM.match(line):
                yield self._list()
            elif self._at_table():
                yield self._table()
            else:
                yield self._paragraph()

    def _code(self, language: str) -> CodeBlock:
        self.position += 1
        body = self._take_while(lambda text: not text.startswith("```"))
        if self._peek() is None:
            self.context.warn("code block is never closed")
        self.position += 1
        return CodeBlock(language, body)

    def _list(self) -> ListBlock:
        items: list[ListItem] = []
        while (line := self._peek()) is not None and line.strip():
            if match := self.ITEM.match(line):
                depth = len(match[1].expandtabs(4)) // 2
                limit = items[-1].depth + 1 if items else 0
                items.append(ListItem(match[2] or "-", match[3], min(depth, limit)))
            elif line.startswith(" "):
                items[-1].text += " " + line.strip()
            else:
                break
            self.position += 1
        return ListBlock(items)

    def _at_table(self) -> bool:
        following = self.lines[self.position + 1:self.position + 2]
        return ("|" in self.lines[self.position] and bool(following)
                and "|" in following[0] and bool(self.TABLE_RULE.match(following[0])))

    @staticmethod
    def _cells(line: str) -> list[str]:
        return [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]

    def _table(self) -> Table:
        header, rule, *rows = map(self._cells, self._take_while(lambda text: "|" in text))
        aligns = []
        for cell in rule:
            if cell.endswith(":"):
                aligns.append(Align.CENTER if cell.startswith(":") else Align.RIGHT)
            else:
                aligns.append(Align.LEFT)
        if len(aligns) != len(header):
            self.context.warn("table separator does not match its header")
            aligns = (aligns + [Align.LEFT] * len(header))[:len(header)]
        return Table(header, aligns, rows)

    def _paragraph(self) -> Paragraph:
        def continues(text: str) -> bool:
            return bool(text.strip()) and not (
                text.startswith((">", "```")) or self.HEADING.match(text)
                or self.RULE.match(text) or self.ITEM.match(text))

        first = self.position
        self.position += 1
        self._take_while(continues)
        text = ""
        for line in self.lines[first:self.position]:
            hard_break = line.endswith(("  ", "\\"))
            text += line.rstrip("\\ ").lstrip() + ("\n" if hard_break else " ")
        return Paragraph(text.strip())


# --------------------------------------------------------------------------
# Document level


def apply_directive(line: str, context: Context) -> None:
    key, _, value = line[1:].partition(" ")
    value = value.strip()
    options = context.options
    try:
        match key:
            case "width":
                width = int(value)
                if not MIN_WIDTH <= width <= MAX_WIDTH:
                    raise ValueError(value)
                options.width = width
            case "links":
                options.links = LinkStyle(value)
            case "toc":
                options.toc = {"on": True, "off": False}[value]
            case _:
                context.warn(f"unknown directive '%{key}'")
    except (ValueError, KeyError):
        context.warn(f"bad value '{value}' for directive '%{key}'")


def extract_metadata(lines: list[str], context: Context) -> list[str]:
    """Remove directives and link definitions, which may appear anywhere."""
    definition = re.compile(r"\[([^\]]+)\]:\s*(\S+)\s*$")
    body: list[str] = []
    fenced = False
    for line in lines:
        fenced ^= line.startswith("```")
        if not fenced and re.match(r"%[a-z]", line):
            apply_directive(line, context)
        elif not fenced and (match := definition.match(line)):
            if match[1].lower() in context.references:
                context.warn(f"link reference '{match[1].lower()}' defined twice")
            context.references.setdefault(match[1].lower(), match[2])
        else:
            body.append(line)
    return body


def number_headings(blocks: list[Block]) -> list[Heading]:
    """Number every heading below level one and return them in order."""
    counters: list[int] = []
    numbered = []
    for block in blocks:
        if isinstance(block, Heading) and block.level > 1:
            depth = block.level - 1
            counters = (counters + [0] * depth)[:depth]
            counters[-1] += 1
            block.number = ".".join(map(str, counters))
            numbered.append(block)
    return numbered


def render_document(source: str) -> str:
    context = Context(Options())
    blocks = BlockParser(extract_metadata(source.splitlines(), context), context).parse()
    inline = InlineRenderer(context)
    width = context.options.width
    output: list[str] = []
    if context.options.toc and (headings := number_headings(blocks)):
        output.append("Contents")
        for heading in headings:
            indent = "  " * (heading.level - 1)
            output.append(f"{indent}{heading.number} {inline.render(heading.text)}")
        output.append("")
    output += render_blocks(blocks, inline, width)
    if context.notes:
        output += ["", "Links"]
        output += [f"  [{n}] {url}" for n, url in enumerate(context.notes, start=1)]
    if context.warnings:
        output += ["", "Warnings"]
        output += [f"  - {warning}" for warning in context.warnings]
    return "\n".join(output)


def main() -> None:
    print(render_document(sys.stdin.read()))


if __name__ == "__main__":
    main()
