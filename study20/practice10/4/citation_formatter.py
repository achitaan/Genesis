"""Format citations and bibliographies from plain-text reference records.

A record starts with "@kind key" and continues with "field: value" lines up to
a line holding only "end". Kinds are book, article, chapter and web. Authors
are written "Family, Given" and separated by ";"; a name without a comma is
taken as an organisation.

Outside records:

    style authordate|numeric
    cite KEY [PAGES] [; KEY [PAGES] ...]
    bibliography [cited|all]
    width N

PAGES is a number or a range such as 12-15. Lines starting with "%" are
comments. Titles are italicised with *asterisks*.
"""

from __future__ import annotations

import re
import sys
import textwrap
import unicodedata
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from string import ascii_lowercase
from typing import ClassVar


class CitationError(Exception):
    """A record or command that cannot be used."""


@dataclass(frozen=True)
class Author:
    family: str
    given: str = ""

    @classmethod
    def parse(cls, text: str) -> Author:
        family, comma, given = (part.strip() for part in text.partition(","))
        if not family or (comma and not given):
            raise CitationError(f"bad author name {text.strip()!r}")
        return cls(family, given)

    @property
    def initials(self) -> str:
        """'Mary-Jane Q.' becomes 'M.-J. Q.'."""
        return " ".join(
            "-".join(f"{piece[0]}." for piece in word.split("-") if piece)
            for word in self.given.split()
        )

    @property
    def inverted(self) -> str:
        return f"{self.family}, {self.initials}" if self.given else self.family


def join_names(names: list[str], last: str = "and") -> str:
    if len(names) <= 2:
        return f" {last} ".join(names)
    return f"{', '.join(names[:-1])}, {last} {names[-1]}"


def sentence(text: str) -> str:
    """End with a full stop unless punctuation is already there."""
    return text if text.rstrip("*\"").endswith((".", "?", "!")) else f"{text}."


class Source(ABC):
    kind: ClassVar[str]
    required: ClassVar[tuple[str, ...]]
    optional: ClassVar[tuple[str, ...]] = ("doi",)
    registry: ClassVar[dict[str, type[Source]]] = {}

    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        cls.registry[cls.kind] = cls

    def __init__(self, key: str, fields: dict[str, str]) -> None:
        missing = [name for name in ("author", "title", *self.required)
                   if name not in fields]
        if missing:
            raise CitationError(f"{key} is missing {join_names(missing)}")
        allowed = {"author", "title", "year", *self.required, *self.optional}
        extra = [name for name in fields if name not in allowed]
        if extra:
            raise CitationError(f"{key}: a {self.kind} has no {extra[0]!r}")
        year = fields.get("year")
        if year is not None and not re.fullmatch(r"[0-9]{4}", year):
            raise CitationError(f"{key}: bad year {year!r}")
        self.key = key
        self.fields = fields
        self.year = year or "n.d."
        self.authors = [
            Author.parse(part) for part in fields["author"].split(";") if part.strip()
        ]
        if not self.authors:
            raise CitationError(f"{key} has no authors")

    @property
    def title(self) -> str:
        return self.fields["title"]

    @property
    def short_names(self) -> str:
        families = [author.family for author in self.authors]
        if len(families) > 2:
            return f"{families[0]} et al."
        return " and ".join(families)

    @property
    def sort_key(self) -> tuple[list[tuple[str, str]], str, str]:
        names = [(fold(a.family), fold(a.given)) for a in self.authors]
        return names, self.year, fold(self.title)

    @property
    def author_list(self) -> str:
        return join_names([a.inverted for a in self.authors], last="&")

    def reference(self, suffix: str = "") -> str:
        head = f"{self.author_list} ({self.year}{suffix})."
        text = f"{head} {self.body()}"
        if "doi" in self.fields:
            text += f" doi:{self.fields['doi']}"
        return text

    @abstractmethod
    def body(self) -> str:
        """Everything after the date."""


class Book(Source):
    kind = "book"
    required = ("publisher",)
    optional = ("doi", "edition", "place")

    def body(self) -> str:
        title = f"*{self.title}*"
        if edition := self.fields.get("edition"):
            title += f" ({edition} ed.)"
        publisher = self.fields["publisher"]
        if place := self.fields.get("place"):
            publisher = f"{place}: {publisher}"
        return f"{sentence(title)} {sentence(publisher)}"


class Article(Source):
    kind = "article"
    required = ("journal", "volume", "pages")
    optional = ("doi", "issue")

    def body(self) -> str:
        volume = f"*{self.fields['volume']}*"
        if issue := self.fields.get("issue"):
            volume += f"({issue})"
        pages = page_range(self.fields["pages"])
        return (
            f"{sentence(self.title)} *{self.fields['journal']}*, {volume}, "
            f"{pages}."
        )


class Chapter(Source):
    kind = "chapter"
    required = ("book", "editor", "publisher", "pages")

    def body(self) -> str:
        editors = [Author.parse(p) for p in self.fields["editor"].split(";")]
        names = join_names(
            [f"{e.initials} {e.family}".strip() for e in editors], last="&"
        )
        label = "Eds." if len(editors) > 1 else "Ed."
        pages = page_range(self.fields["pages"])
        return (
            f"{sentence(self.title)} In {names} ({label}), "
            f"*{self.fields['book']}* (pp. {pages}). "
            f"{sentence(self.fields['publisher'])}"
        )


class Web(Source):
    kind = "web"
    required = ("url", "accessed")
    optional = ()

    def body(self) -> str:
        return (
            f"{sentence(self.title)} Retrieved {self.fields['accessed']} "
            f"from <{self.fields['url']}>"
        )


def fold(text: str) -> str:
    """Case- and accent-insensitive form used for ordering."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def page_range(text: str) -> str:
    found = re.fullmatch(r"([0-9]+)(?:\s*-\s*([0-9]+))?", text)
    if not found:
        raise CitationError(f"bad page range {text!r}")
    first, last = found.groups()
    if last is None:
        return first
    if int(last) <= int(first):
        raise CitationError(f"page range {text!r} runs backwards")
    return f"{first}\u2013{last}"


class Document:
    def __init__(self) -> None:
        self.sources: dict[str, Source] = {}
        self.cited: list[str] = []  # keys in order of first citation
        self.style = "authordate"
        self.width = 72

    def add(self, source: Source) -> None:
        if source.key in self.sources:
            raise CitationError(f"key {source.key} is already used")
        source.body()  # fail now on unprintable fields, not at the bibliography
        self.sources[source.key] = source

    def suffixes(self) -> dict[str, str]:
        """Letters that tell apart same-author, same-year sources."""
        clashes: dict[tuple[str, str], list[Source]] = {}
        for source in sorted(self.sources.values(), key=lambda s: s.sort_key):
            names = "|".join(a.inverted for a in source.authors)
            clashes.setdefault((names, source.year), []).append(source)
        return {
            source.key: letter
            for group in clashes.values()
            if len(group) > 1
            for source, letter in zip(group, ascii_lowercase)
        }

    def number(self, key: str) -> int:
        return self.cited.index(key) + 1

    def cite(self, argument: str) -> str:
        requests: list[tuple[Source, str]] = []
        for item in argument.split(";"):
            key, _, pages = item.strip().partition(" ")
            if key not in self.sources:
                raise CitationError(f"unknown key {key!r}" if key else "empty citation")
            pages = page_range(pages.strip()) if pages else ""
            requests.append((self.sources[key], pages))
        for source, _ in requests:
            if source.key not in self.cited:
                self.cited.append(source.key)

        suffixes = self.suffixes()
        parts = []
        for source, pages in requests:
            if self.style == "numeric":
                label = str(self.number(source.key))
            else:
                year = source.year + suffixes.get(source.key, "")
                label = f"{source.short_names}, {year}"
            if pages:
                prefix = "pp." if "\u2013" in pages else "p."
                label += f", {prefix} {pages}"
            parts.append(label)
        opening, closing = ("[", "]") if self.style == "numeric" else ("(", ")")
        return f"{opening}{'; '.join(parts)}{closing}"

    def bibliography(self, which: str) -> Iterable[str]:
        if which not in ("cited", "all"):
            raise CitationError("expected 'cited' or 'all'")
        chosen = [s for s in self.sources.values()
                  if which == "all" or s.key in self.cited]
        if not chosen:
            yield "(nothing to list)"
            return
        suffixes = self.suffixes()
        if self.style == "numeric":
            # Cited sources keep their numbers; the rest follow alphabetically.
            chosen.sort(key=lambda s: (
                s.key not in self.cited,
                self.number(s.key) if s.key in self.cited else 0,
                s.sort_key,
            ))
        else:
            chosen.sort(key=lambda s: s.sort_key)
        for position, source in enumerate(chosen, 1):
            if self.style == "numeric":
                marker = f"[{position}] "
                text = source.reference()
            else:
                marker = ""
                text = source.reference(suffixes.get(source.key, ""))
            yield textwrap.fill(
                text,
                width=self.width,
                initial_indent=marker,
                subsequent_indent=" " * (len(marker) or 4),
                break_long_words=False,
                break_on_hyphens=False,
            )

    def command(self, verb: str, argument: str) -> None:
        match verb:
            case "style" if argument in ("authordate", "numeric"):
                self.style = argument
            case "style":
                raise CitationError(f"unknown style {argument!r}")
            case "width" if argument.isdecimal() and 30 <= int(argument) <= 120:
                self.width = int(argument)
            case "width":
                raise CitationError("width must be from 30 to 120")
            case "cite":
                print(self.cite(argument))
            case "bibliography":
                print("\nReferences")
                print("----------")
                for entry in self.bibliography(argument or "cited"):
                    print(entry)
                print()
            case _:
                raise CitationError(f"unknown command {verb!r}")


@dataclass
class Draft:
    """A record still being read."""

    line_no: int
    kind: str
    key: str
    fields: dict[str, str]
    broken: bool = False

    def read(self, text: str) -> None:
        name, colon, value = (part.strip() for part in text.partition(":"))
        if not colon or not name or not value:
            raise CitationError("expected 'field: value'")
        if name.lower() in self.fields:
            raise CitationError(f"field {name.lower()!r} given twice")
        self.fields[name.lower()] = value

    def build(self) -> Source:
        if self.kind not in Source.registry:
            raise CitationError(f"unknown kind {self.kind!r}")
        if not self.key:
            raise CitationError("record has no key")
        return Source.registry[self.kind](self.key, self.fields)


def process(lines: Iterable[str]) -> None:
    document = Document()
    draft: Draft | None = None

    def report(line_no: int, error: Exception) -> None:
        print(f"line {line_no}: {error}")

    for line_no, raw in enumerate(lines, 1):
        text = raw.strip()
        if not text or text.startswith("%"):
            continue
        try:
            if draft is None:
                if text.startswith("@"):
                    kind, _, key = text[1:].partition(" ")
                    draft = Draft(line_no, kind.lower(), key.strip(), {})
                else:
                    verb, _, argument = text.partition(" ")
                    document.command(verb, argument.strip())
            elif text == "end":
                finished, draft = draft, None
                # A record with a bad line is dropped as a whole.
                if not finished.broken:
                    document.add(finished.build())
            else:
                draft.read(text)
        except CitationError as error:
            if draft is not None:
                draft.broken = True
            report(line_no, error)
    if draft is not None:
        report(draft.line_no, CitationError("record is never closed with 'end'"))


def main() -> None:
    process(sys.stdin)


if __name__ == "__main__":
    main()
