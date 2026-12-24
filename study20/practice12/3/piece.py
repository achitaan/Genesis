#!/usr/bin/env python3
"""A piece-table text buffer driven by editor commands.

Positions are zero-based character offsets; negative offsets count from the
end. Text arguments are quoted and may use \\n and \\t escapes.

    load "TEXT"                 replace the buffer and clear history
    insert POS "TEXT"
    append "TEXT"
    delete POS LENGTH
    replace POS LENGTH "TEXT"
    move POS LENGTH DEST        DEST is measured after removal
    find "PATTERN"              list match offsets
    subst "OLD" "NEW"           replace every occurrence as one edit
    undo [N] / redo [N]
    mark NAME POS               a mark follows the text around it
    begin / commit / rollback   group edits
    print [FIRST [LAST]]        show numbered lines
    where POS                   convert an offset to line and column
    stats | pieces
"""

from __future__ import annotations

import enum
import re
import shlex
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass


class EditError(Exception):
    """An invalid editing request."""


class Source(enum.Enum):
    ORIGINAL = "orig"
    ADDED = "add"


@dataclass(frozen=True)
class Piece:
    source: Source
    start: int
    length: int

    def slice(self, begin: int, end: int) -> Piece:
        return Piece(self.source, self.start + begin, end - begin)


class PieceTable:
    """Immutable source buffers plus a list of spans describing the text."""

    def __init__(self, original: str = "") -> None:
        self._buffers = {Source.ORIGINAL: original, Source.ADDED: ""}
        self.pieces: tuple[Piece, ...] = ()
        if original:
            self.pieces = (Piece(Source.ORIGINAL, 0, len(original)),)

    def __len__(self) -> int:
        return sum(p.length for p in self.pieces)

    def read(self, piece: Piece) -> str:
        return self._buffers[piece.source][piece.start:piece.start + piece.length]

    def text(self) -> str:
        return "".join(map(self.read, self.pieces))

    @staticmethod
    def _split(pieces: tuple[Piece, ...] | list[Piece],
               position: int) -> tuple[list[Piece], list[Piece]]:
        left: list[Piece] = []
        right: list[Piece] = []
        offset = 0
        for piece in pieces:
            end = offset + piece.length
            if end <= position:
                left.append(piece)
            elif offset >= position:
                right.append(piece)
            else:
                cut = position - offset
                left.append(piece.slice(0, cut))
                right.append(piece.slice(cut, piece.length))
            offset = end
        return left, right

    def splice(self, position: int, length: int, text: str) -> None:
        """Replace length characters at position with text."""
        left, rest = self._split(self.pieces, position)
        _, right = self._split(rest, length)
        if text:
            start = len(self._buffers[Source.ADDED])
            self._buffers[Source.ADDED] += text
            left.append(Piece(Source.ADDED, start, len(text)))
        self.pieces = tuple(self._coalesce(left + right))

    @staticmethod
    def _coalesce(pieces: list[Piece]) -> Iterator[Piece]:
        pending: Piece | None = None
        for piece in pieces:
            if (pending and pending.source is piece.source
                    and pending.start + pending.length == piece.start):
                pending = Piece(piece.source, pending.start,
                                pending.length + piece.length)
                continue
            if pending:
                yield pending
            pending = piece
        if pending:
            yield pending


@dataclass(frozen=True)
class Snapshot:
    pieces: tuple[Piece, ...]
    marks: tuple[tuple[str, int], ...]


class Document:
    """A piece table with marks, undo history and transactions."""

    def __init__(self, text: str = "") -> None:
        self.table = PieceTable(text)
        self.marks: dict[str, int] = {}
        self.undo_stack: list[Snapshot] = []
        self.redo_stack: list[Snapshot] = []
        self._transaction: Snapshot | None = None

    @property
    def in_transaction(self) -> bool:
        return self._transaction is not None

    def snapshot(self) -> Snapshot:
        return Snapshot(self.table.pieces, tuple(self.marks.items()))

    def restore(self, snapshot: Snapshot) -> None:
        self.table.pieces = snapshot.pieces
        self.marks = dict(snapshot.marks)

    @contextmanager
    def edit(self) -> Iterator[None]:
        """Record one undo step unless a transaction is collecting edits."""
        before = self.snapshot()
        yield
        if not self.in_transaction:
            self.undo_stack.append(before)
            self.redo_stack.clear()

    def position(self, text: str, extra: int = 1) -> int:
        """Parse an offset; extra=1 allows the end-of-buffer position."""
        value = parse_int(text)
        size = len(self.table)
        if value < 0:
            value += size
        if not 0 <= value < size + extra:
            raise EditError(f"position {text} out of range (length {size})")
        return value

    def span(self, position: str, length: str) -> tuple[int, int]:
        start = self.position(position)
        count = parse_int(length)
        if count < 0 or start + count > len(self.table):
            raise EditError(f"length {length} runs past the buffer")
        return start, count

    def splice(self, position: int, length: int, text: str) -> None:
        self.table.splice(position, length, text)
        for name, mark in self.marks.items():
            if mark >= position + length:
                self.marks[name] = mark - length + len(text)
            elif mark > position:
                self.marks[name] = position

    def line_column(self, position: int) -> tuple[int, int]:
        before = self.table.text()[:position]
        return before.count("\n") + 1, position - before.rfind("\n")

    def step(self, source: list[Snapshot], target: list[Snapshot]) -> bool:
        if not source:
            return False
        target.append(self.snapshot())
        self.restore(source.pop())
        return True

    def begin(self) -> None:
        if self.in_transaction:
            raise EditError("a transaction is already open")
        self._transaction = self.snapshot()

    def end(self, keep: bool) -> None:
        if self._transaction is None:
            raise EditError("no transaction is open")
        before, self._transaction = self._transaction, None
        if not keep:
            self.restore(before)
        elif before != self.snapshot():
            self.undo_stack.append(before)
            self.redo_stack.clear()


def parse_int(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise EditError(f"not an integer: {text!r}") from None


def unescape(text: str) -> str:
    escapes = {"n": "\n", "t": "\t", "\\": "\\"}
    return re.sub(r"\\(.)", lambda m: escapes.get(m[1], m[0]), text)


class Editor:
    def __init__(self) -> None:
        self.document = Document()

    def execute(self, command: str, args: list[str]) -> None:
        doc = self.document
        match command, args:
            case "load", [text]:
                self.document = Document(unescape(text))
                print(f"loaded {len(self.document.table)} chars")
            case "insert", [position, text]:
                self.change(doc.position(position), 0, unescape(text))
            case "append", [text]:
                self.change(len(doc.table), 0, unescape(text))
            case "delete", [position, length]:
                self.change(*doc.span(position, length), "")
            case "replace", [position, length, text]:
                self.change(*doc.span(position, length), unescape(text))
            case "move", [position, length, destination]:
                self.move(position, length, destination)
            case "find", [pattern]:
                found = self.occurrences(unescape(pattern))
                print(f"find {pattern!r}: {found or 'no matches'}")
            case "subst", [old, new]:
                self.substitute(unescape(old), unescape(new))
            case ("undo" | "redo"), [] | [_]:
                self.history(command, parse_int(args[0]) if args else 1)
            case "mark", [name, position]:
                with doc.edit():
                    doc.marks[name] = doc.position(position)
                print(f"mark {name} at {doc.marks[name]}")
            case "begin", []:
                doc.begin()
                print("transaction open")
            case ("commit" | "rollback"), []:
                doc.end(keep=command == "commit")
                print(f"{command} done, length {len(doc.table)}")
            case "print", [] | [_] | [_, _]:
                self.show(*map(parse_int, args))
            case "where", [position]:
                offset = doc.position(position)
                line, column = doc.line_column(offset)
                print(f"offset {offset} is line {line}, column {column}")
            case "stats", []:
                self.stats()
            case "pieces", []:
                for index, piece in enumerate(doc.table.pieces):
                    print(f"  #{index} {piece.source.value:<4} {piece.start:>3}"
                          f"+{piece.length:<3} {doc.table.read(piece)!r}")
            case _:
                raise EditError(f"bad command or arguments: {command}")

    def change(self, position: int, length: int, text: str) -> None:
        with self.document.edit():
            self.document.splice(position, length, text)
        print(f"ok: -{length} +{len(text)} at {position}")

    def move(self, position: str, length: str, destination: str) -> None:
        doc = self.document
        start, count = doc.span(position, length)
        chunk = doc.table.text()[start:start + count]
        remaining = len(doc.table) - count
        target = parse_int(destination)
        if not 0 <= target <= remaining:
            raise EditError(f"destination {destination} out of range")
        with doc.edit():
            inside = {n: m - start for n, m in doc.marks.items()
                      if start <= m < start + count}
            doc.splice(start, count, "")
            doc.splice(target, 0, chunk)
            doc.marks.update({n: target + off for n, off in inside.items()})
        print(f"moved {chunk!r} to {target}")

    def occurrences(self, pattern: str) -> list[int]:
        if not pattern:
            raise EditError("empty pattern")
        matches = re.finditer(re.escape(pattern), self.document.table.text())
        return [m.start() for m in matches]

    def substitute(self, old: str, new: str) -> None:
        found = self.occurrences(old)
        if found:
            with self.document.edit():
                for position in reversed(found):
                    self.document.splice(position, len(old), new)
        print(f"substituted {len(found)} occurrence(s)")

    def history(self, command: str, count: int) -> None:
        doc = self.document
        if doc.in_transaction:
            raise EditError(f"cannot {command} inside a transaction")
        if count < 1:
            raise EditError("count must be positive")
        stacks = (doc.undo_stack, doc.redo_stack)
        if command == "redo":
            stacks = stacks[::-1]
        done = 0
        while done < count and doc.step(*stacks):
            done += 1
        print(f"{command}: {done} step(s)")

    def show(self, first: int = 1, last: int | None = None) -> None:
        lines = self.document.table.text().split("\n")
        last = len(lines) if last is None else last
        if not 1 <= first <= last <= len(lines):
            raise EditError(f"line range must be within 1..{len(lines)}")
        for number in range(first, last + 1):
            print(f"{number:>4} | {lines[number - 1]}")

    def stats(self) -> None:
        doc = self.document
        text = doc.table.text()
        print(f"chars={len(text)} lines={text.count(chr(10)) + 1} "
              f"words={len(text.split())} pieces={len(doc.table.pieces)} "
              f"undo={len(doc.undo_stack)} redo={len(doc.redo_stack)}")
        for name, position in sorted(doc.marks.items()):
            print(f"  mark {name}: {position} {text[position:position + 8]!r}")


def main() -> None:
    editor = Editor()
    for number, line in enumerate(sys.stdin, start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            lexer = shlex.shlex(line, posix=True)
            lexer.whitespace_split = True
            lexer.commenters = ""
            lexer.escape = ""
            command, *args = lexer
            editor.execute(command, args)
        except (EditError, ValueError) as error:
            print(f"error (line {number}): {error}")


if __name__ == "__main__":
    main()
