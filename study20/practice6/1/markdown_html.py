"""Convert a practical subset of Markdown to HTML.

The document is read from standard input. Block structure is parsed first into
a small tree, then the inline markup of each block is rendered. Problems that
do not stop the conversion are listed in a trailing HTML comment.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from html import escape

HEADING = re.compile(r"(#{1,6})\s+(.*?)\s*#*\s*$")
RULE = re.compile(r"\s{0,3}([-*_])(\s*\1){2,}\s*$")
FENCE = re.compile(r"(```+|~~~+)\s*([\w+-]*)\s*$")
BULLET = re.compile(r"(\s{0,3})([-*+])\s+(?=\S)")
ORDERED = re.compile(r"(\s{0,3})(\d{1,9})[.)]\s+(?=\S)")
REFERENCE = re.compile(r"\s{0,3}\[([^\]]+)\]:\s*(\S+)(?:\s+\"(.*)\")?\s*$")
TABLE_RULE = re.compile(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
SAFE_URL = re.compile(r"(?:https?:|mailto:|[/#.]|[\w-]+(?:[./#?]|$))", re.IGNORECASE)


@dataclass
class Heading:
    level: int
    text: str


@dataclass
class Paragraph:
    text: str


@dataclass
class Code:
    language: str
    lines: list[str]


@dataclass
class Rule:
    pass


@dataclass
class Quote:
    children: list[Block]


@dataclass
class Item:
    children: list[Block]
    checked: bool | None = None


@dataclass
class ListBlock:
    start: int | None
    items: list[Item] = field(default_factory=list)
    loose: bool = False


@dataclass
class Table:
    aligns: list[str]
    header: list[str]
    rows: list[list[str]]


Block = Heading | Paragraph | Code | Rule | Quote | ListBlock | Table


@dataclass
class Link:
    url: str
    title: str | None = None


class BlockParser:
    """Turns lines into blocks; nested containers recurse with stripped lines."""

    def __init__(self) -> None:
        self.references: dict[str, Link] = {}
        self.warnings: list[str] = []

    def parse(self, lines: list[str]) -> list[Block]:
        blocks: list[Block] = []
        paragraph: list[str] = []

        def flush() -> None:
            if paragraph:
                blocks.append(Paragraph("\n".join(paragraph)))
                paragraph.clear()

        i = 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                flush()
                i += 1
            elif match := FENCE.match(line):
                flush()
                i, code = self.fenced(lines, i, match)
                blocks.append(code)
            elif match := HEADING.match(line):
                flush()
                blocks.append(Heading(len(match[1]), match[2]))
                i += 1
            elif paragraph and re.fullmatch(r"=+|-+", line.strip()):
                level = 1 if line.strip()[0] == "=" else 2
                text = " ".join(paragraph)
                paragraph.clear()
                blocks.append(Heading(level, text))
                i += 1
            elif RULE.match(line):
                flush()
                blocks.append(Rule())
                i += 1
            elif line.lstrip().startswith(">"):
                flush()
                i, quote = self.quote(lines, i)
                blocks.append(quote)
            elif BULLET.match(line) or ORDERED.match(line):
                flush()
                i, items = self.list_block(lines, i)
                blocks.append(items)
            elif not paragraph and (match := REFERENCE.match(line)):
                self.define(match)
                i += 1
            elif "|" in line and i + 1 < len(lines) and self.is_table(line, lines[i + 1]):
                flush()
                i, table = self.table(lines, i)
                blocks.append(table)
            else:
                paragraph.append(line.lstrip())
                i += 1
        flush()
        return blocks

    def define(self, match: re.Match[str]) -> None:
        key = match[1].casefold()
        if key in self.references:
            self.warnings.append(f"reference [{match[1]}] defined twice; first one kept")
        else:
            self.references[key] = Link(match[2], match[3])

    def fenced(self, lines: list[str], i: int, opening: re.Match[str]) -> tuple[int, Code]:
        fence = opening[1]
        body: list[str] = []
        for j in range(i + 1, len(lines)):
            stripped = lines[j].strip()
            if len(stripped) >= len(fence) and set(stripped) == {fence[0]}:
                return j + 1, Code(opening[2], body)
            body.append(lines[j])
        self.warnings.append("code fence is never closed")
        return len(lines), Code(opening[2], body)

    def quote(self, lines: list[str], i: int) -> tuple[int, Quote]:
        body: list[str] = []
        while i < len(lines) and lines[i].lstrip().startswith(">"):
            body.append(re.sub(r"^\s*> ?", "", lines[i]))
            i += 1
        return i, Quote(self.parse(body))

    def list_block(self, lines: list[str], i: int) -> tuple[int, ListBlock]:
        ordered = ORDERED.match(lines[i])
        marker = ORDERED if ordered else BULLET
        result = ListBlock(int(ordered[2]) if ordered else None)
        while i < len(lines) and (match := marker.match(lines[i])) and not RULE.match(lines[i]):
            indent = match.end()
            body = [lines[i][indent:]]
            i += 1
            gap = False
            while i < len(lines):
                line = lines[i]
                if not line.strip():
                    gap = True
                elif len(line) - len(line.lstrip()) >= min(indent, 2):
                    if gap:
                        body.append("")
                        result.loose = True
                        gap = False
                    leading = len(line) - len(line.lstrip())
                    body.append(line[min(leading, indent):])
                else:
                    break
                i += 1
            checked = None
            if task := re.match(r"\[([ xX])\]\s+", body[0]):
                checked = task[1] != " "
                body[0] = body[0][task.end():]
            result.items.append(Item(self.parse(body), checked))
            if gap and i < len(lines) and marker.match(lines[i]):
                result.loose = True
        return i, result

    @staticmethod
    def cells(line: str) -> list[str]:
        text = line.strip().removeprefix("|")
        if text.endswith("|") and not text.endswith(r"\|"):
            text = text[:-1]
        return [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", text)]

    def is_table(self, header: str, rule: str) -> bool:
        return bool(TABLE_RULE.match(rule)) and len(self.cells(header)) == len(self.cells(rule))

    def table(self, lines: list[str], i: int) -> tuple[int, Table]:
        header = self.cells(lines[i])
        aligns = []
        for cell in self.cells(lines[i + 1]):
            match cell.startswith(":"), cell.endswith(":"):
                case True, True:
                    aligns.append("center")
                case False, True:
                    aligns.append("right")
                case _:
                    aligns.append("")
        rows = []
        i += 2
        while i < len(lines) and "|" in lines[i]:
            row = self.cells(lines[i])
            if len(row) != len(header):
                self.warnings.append(
                    f"table row has {len(row)} cells, expected {len(header)}: {lines[i].strip()}")
            rows.append((row + [""] * len(header))[:len(header)])
            i += 1
        return i, Table(aligns, header, rows)


class Renderer:
    INLINE = re.compile(
        r"(?P<escape>\\[\\`*_{}\[\]()#+.!~|>-])"
        r"|(?P<code>(?P<ticks>`+)(?P<body>.+?)(?<!`)(?P=ticks)(?!`))"
        r"|(?P<auto><(?P<href>(?:https?://|mailto:)[^>\s]+)>)"
        r"|(?P<link>(?P<bang>!?)\[(?P<label>[^\[\]]*)\]"
        r"(?:\((?P<url>[^()\s]*)(?:\s+\"(?P<title>[^\"]*)\")?\)|\[(?P<ref>[^\]]*)\]))"
        r"|(?P<strong>(?P<mark>\*\*|__)(?=\S)(?P<strong_text>.+?)(?<=\S)(?P=mark)(?!\*))"
        r"|(?P<em>(?<!\w)(?P<em_mark>[*_])(?=\S)(?P<em_text>.+?)(?<=\S)(?P=em_mark)(?!\w))"
        r"|(?P<strike>~~(?P<struck>.+?)~~)"
        r"|(?P<br> {2,}\n)",
        re.DOTALL,
    )

    def __init__(self, references: dict[str, Link], warnings: list[str]) -> None:
        self.references = references
        self.warnings = warnings
        self.slugs: dict[str, int] = {}
        self.out: list[str] = []

    def render(self, blocks: list[Block], tight: bool = False) -> None:
        for block in blocks:
            match block:
                case Heading(level, text):
                    slug = self.slug(text)
                    self.out.append(f'<h{level} id="{slug}">{self.inline(text)}</h{level}>')
                case Paragraph(text) if tight:
                    self.out.append(self.inline(text))
                case Paragraph(text):
                    self.out.append(f"<p>{self.inline(text)}</p>")
                case Code(language, lines):
                    attribute = f' class="language-{escape(language)}"' if language else ""
                    body = "".join(escape(line, quote=False) + "\n" for line in lines)
                    self.out.append(f"<pre><code{attribute}>{body}</code></pre>")
                case Rule():
                    self.out.append("<hr>")
                case Quote(children):
                    self.out.append("<blockquote>")
                    self.render(children)
                    self.out.append("</blockquote>")
                case ListBlock():
                    self.list_block(block)
                case Table():
                    self.table(block)

    def list_block(self, block: ListBlock) -> None:
        tag = "ul" if block.start is None else "ol"
        start = f' start="{block.start}"' if block.start not in (None, 1) else ""
        self.out.append(f"<{tag}{start}>")
        for item in block.items:
            box = ""
            if item.checked is not None:
                box = f'<input type="checkbox" disabled{" checked" if item.checked else ""}> '
            mark = len(self.out)
            self.render(item.children, tight=not block.loose)
            content = "\n".join(self.out[mark:])
            del self.out[mark:]
            self.out.append(f"<li>{box}{content}</li>")
        self.out.append(f"</{tag}>")

    def table(self, table: Table) -> None:
        def row(tag: str, cells: list[str]) -> str:
            parts = []
            for cell, align in zip(cells, table.aligns):
                style = f' style="text-align: {align}"' if align else ""
                parts.append(f"<{tag}{style}>{self.inline(cell)}</{tag}>")
            return "<tr>" + "".join(parts) + "</tr>"

        self.out += ["<table>", "<thead>", row("th", table.header), "</thead>"]
        if table.rows:
            self.out += ["<tbody>", *(row("td", cells) for cells in table.rows), "</tbody>"]
        self.out.append("</table>")

    def slug(self, text: str) -> str:
        base = "-".join(re.findall(r"\w+", text.lower())) or "section"
        seen = self.slugs.get(base, 0)
        self.slugs[base] = seen + 1
        return f"{base}-{seen}" if seen else base

    def inline(self, text: str) -> str:
        pieces = []
        position = 0
        for match in self.INLINE.finditer(text):
            pieces.append(escape(text[position:match.start()], quote=False))
            pieces.append(self.span(match))
            position = match.end()
        pieces.append(escape(text[position:], quote=False))
        return "".join(pieces)

    def span(self, match: re.Match[str]) -> str:
        if match["escape"]:
            return escape(match["escape"][1], quote=False)
        if match["code"]:
            return f"<code>{escape(match['body'].strip(), quote=False)}</code>"
        if match["auto"]:
            href = escape(match["href"])
            return f'<a href="{href}">{href}</a>'
        if match["link"]:
            return self.link(match)
        if match["strong"]:
            return f"<strong>{self.inline(match['strong_text'])}</strong>"
        if match["em"]:
            return f"<em>{self.inline(match['em_text'])}</em>"
        if match["strike"]:
            return f"<del>{self.inline(match['struck'])}</del>"
        return "<br>\n"

    def link(self, match: re.Match[str]) -> str:
        label = match["label"]
        if match["url"] is not None:
            link = Link(match["url"], match["title"])
        else:
            key = match["ref"] or label
            found = self.references.get(key.casefold())
            if found is None:
                self.warnings.append(f"undefined link reference [{key}]")
                return escape(match["link"], quote=False)
            link = found
        if link.url and not SAFE_URL.match(link.url):
            self.warnings.append(f"unsafe link target dropped: {link.url}")
            return self.inline(label)
        title = f' title="{escape(link.title)}"' if link.title else ""
        if match["bang"]:
            return f'<img src="{escape(link.url)}" alt="{escape(label)}"{title}>'
        return f'<a href="{escape(link.url)}"{title}>{self.inline(label)}</a>'


def main() -> None:
    lines = sys.stdin.read().expandtabs(4).splitlines()
    parser = BlockParser()
    blocks = parser.parse(lines)
    renderer = Renderer(parser.references, parser.warnings)
    renderer.render(blocks)
    print("\n".join(renderer.out))
    if parser.warnings:
        print("<!-- warnings")
        for warning in parser.warnings:
            print("  " + warning.replace("--", "- -"))
        print("-->")


if __name__ == "__main__":
    main()
