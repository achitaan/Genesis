"""A scripted line editor in the tradition of ed.

A command is [RANGE]LETTER[ARGUMENTS]. A range is N, N,M or "%" (every line);
an address may be a number, "." (current line), "$" (last line), /regex/ (next
match), or 'x (a mark), optionally followed by +N or -N.

    a, i, c      append after, insert before, or change lines; text ends with "."
    d            delete                 j            join into one line
    mADDR tADDR  move or copy after     p, n         print, print with numbers
    s/RE/NEW/g   substitute             g/RE/CMD     run CMD on matching lines
    kx           set mark x             y, x         yank lines, put them back
    >  <         indent or outdent      o            sort the lines
    u, r         undo, redo             =            show the line number
A line with only an address moves there and prints the line.
"""

import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace

INDENT = "    "
WHOLE_BUFFER_DEFAULT = frozenset("go")  # act on every line unless given a range
TAKES_TEXT = frozenset("aic")
TAKES_NO_ARGUMENT = frozenset("aicdjpnyx><our=")
ALLOWED_AFTER_G = frozenset("dpns><")
TEXT_COMMAND = re.compile(r"(?:[\d.$%,+-]|'.|/(?:\\.|[^/\\])*/)*[aic]")


class EditError(Exception):
    pass


class NoMatch(EditError):
    def __init__(self, pattern: re.Pattern[str]):
        super().__init__(f"nothing matches /{pattern.pattern}/")


@dataclass(frozen=True)
class Buffer:
    """An immutable version of the text. Lines are numbered from 1; dot is current."""

    lines: tuple[str, ...] = ()
    dot: int = 0
    marks: dict[str, int] = field(default_factory=dict)

    def splice(self, first: int, last: int, new: tuple[str, ...]) -> "Buffer":
        """Replace lines first..last; marks on later lines move, replaced ones go."""
        shift = len(new) - (last - first + 1)
        marks = {
            name: line + shift if line > last else line
            for name, line in self.marks.items()
            if not first <= line <= last
        }
        lines = self.lines[:first - 1] + new + self.lines[last:]
        dot = first + len(new) - 1 if new else min(first, len(lines))
        return Buffer(lines, dot, marks)


class Scanner:
    """Walks over the characters of one command."""

    def __init__(self, text: str):
        self.text = text
        self.position = 0

    def peek(self) -> str:
        return self.text[self.position:self.position + 1]

    def take(self) -> str:
        char = self.peek()
        self.position += 1
        return char

    def number(self) -> int | None:
        match = re.compile(r"[0-9]+").match(self.text, self.position)
        if match is None:
            return None
        self.position = match.end()
        return int(match[0])

    def delimited(self, delimiter: str) -> str:
        """Text up to the delimiter, which a backslash can protect."""
        found = []
        while (char := self.take()) != delimiter:
            if not char:
                raise EditError(f"missing '{delimiter}'")
            if char == "\\" and self.peek():
                escaped = self.take()
                char = escaped if escaped == delimiter else "\\" + escaped
            found.append(char)
        return "".join(found)

    def rest(self) -> str:
        text = self.text[self.position:]
        self.position = len(self.text)
        return text.strip()


def compile_pattern(source: str) -> re.Pattern[str]:
    if not source:
        raise EditError("empty pattern")
    try:
        return re.compile(source)
    except re.error as error:
        raise EditError(f"bad pattern: {error}") from None


def read_address(scanner: Scanner, buffer: Buffer) -> int | None:
    char = scanner.peek()
    number = scanner.number()
    if number is not None:
        line = number
    elif char == ".":
        scanner.take()
        line = buffer.dot
    elif char == "$":
        scanner.take()
        line = len(buffer.lines)
    elif char == "'":
        scanner.take()
        name = scanner.take()
        if name not in buffer.marks:
            raise EditError(f"mark '{name}' is not set")
        line = buffer.marks[name]
    elif char == "/":
        scanner.take()
        line = find_next(buffer, compile_pattern(scanner.delimited("/")))
    elif char and char in "+-":
        line = buffer.dot
    else:
        return None
    while (sign := scanner.peek()) and sign in "+-":
        scanner.take()
        distance = scanner.number()
        amount = 1 if distance is None else distance
        line += amount if sign == "+" else -amount
    if not 0 <= line <= len(buffer.lines):
        raise EditError(f"line {line} does not exist")
    return line


def find_next(buffer: Buffer, pattern: re.Pattern[str]) -> int:
    count = len(buffer.lines)
    for offset in range(count):
        line = (buffer.dot + offset) % count + 1
        if pattern.search(buffer.lines[line - 1]):
            return line
    raise NoMatch(pattern)


def whole(buffer: Buffer) -> tuple[int, int]:
    return min(1, len(buffer.lines)), len(buffer.lines)


def read_range(scanner: Scanner, buffer: Buffer) -> tuple[int, int] | None:
    if scanner.peek() == "%":
        scanner.take()
        return whole(buffer)
    first = read_address(scanner, buffer)
    if first is None:
        return None
    last = first
    if scanner.peek() == ",":
        scanner.take()
        last = read_address(scanner, buffer)
        if last is None:
            raise EditError("a range needs an address after ','")
    if last < first:
        raise EditError(f"range {first},{last} runs backwards")
    return first, last


class Editor:
    def __init__(self, source: Iterator[str]):
        self.source = source  # shared with the main loop, for a/i/c text
        self.buffer = Buffer()
        self.undo: list[Buffer] = []
        self.redo: list[Buffer] = []
        self.yanked: tuple[str, ...] = ()

    def run(self, command: str) -> None:
        """Run one input line as a single undoable step."""
        before = self.buffer
        try:
            self.execute(command)
        except EditError:
            self.buffer = before
            raise
        if self.buffer.lines != before.lines and command.strip() not in ("u", "r"):
            self.undo.append(before)
            self.redo.clear()

    def execute(self, command: str) -> None:
        scanner = Scanner(command.strip())
        try:
            span = read_range(scanner, self.buffer)
            letter = scanner.take()
            if letter in TAKES_NO_ARGUMENT and (extra := scanner.rest()):
                raise EditError(f"unexpected '{extra}' after '{letter}'")
        except EditError:
            # Still consume the text block, so that it is not read as commands.
            if TEXT_COMMAND.fullmatch(command.strip()):
                self.read_text()
            raise

        if letter in ("u", "r"):
            if span:
                raise EditError(f"'{letter}' takes no line range")
            self.travel(letter)
            return
        text = self.read_text() if letter in TAKES_TEXT else ()
        first, last = span or self.default_span(letter)
        if first == 0 and letter not in ("a", "i", "x", "="):
            raise EditError("there is no line to act on")
        self.apply(letter, first, last, text, scanner)

    def default_span(self, letter: str) -> tuple[int, int]:
        if letter in WHOLE_BUFFER_DEFAULT:
            return whole(self.buffer)
        return self.buffer.dot, self.buffer.dot

    def apply(
        self, letter: str, first: int, last: int, text: tuple[str, ...], scanner: Scanner
    ) -> None:
        buffer = self.buffer
        chosen = buffer.lines[first - 1:last] if first else ()
        match letter:
            case "" | "p" | "n":
                for number, line in enumerate(chosen, start=first):
                    print(f"{number:>3}  {line}" if letter == "n" else line)
                self.buffer = replace(buffer, dot=last)
            case "a":
                self.insert_after(last, text)
            case "i":
                self.insert_after(max(first - 1, 0), text)
            case "x":
                self.insert_after(last, self.yanked)
            case "c":
                self.buffer = buffer.splice(first, last, text)
            case "d":
                self.yanked = chosen
                self.buffer = buffer.splice(first, last, ())
            case "y":
                self.yanked = chosen
            case "j":
                joined = " ".join(line.strip() for line in chosen)
                self.buffer = buffer.splice(first, last, (joined,))
            case "o":
                self.rewrite(first, last, sorted)
            case ">":
                self.rewrite(first, last, lambda lines: [INDENT + line for line in lines])
            case "<":
                self.rewrite(first, last, lambda ls: [line.removeprefix(INDENT) for line in ls])
            case "t" | "m":
                self.transfer(letter, first, last, scanner)
            case "s":
                self.substitute(first, last, scanner)
            case "g":
                self.for_matching(first, last, scanner)
            case "k":
                name = scanner.rest()
                if not re.fullmatch("[a-z]", name):
                    raise EditError("a mark is one lower-case letter")
                self.buffer = replace(buffer, marks=buffer.marks | {name: last})
            case "=":
                print(last)
            case _:
                raise EditError(f"unknown command '{letter}'")

    def read_text(self) -> tuple[str, ...]:
        text = []
        for line in self.source:
            if line == ".":
                return tuple(text)
            text.append(line)
        raise EditError("the text has no closing '.'")

    def travel(self, letter: str) -> None:
        source, target = (self.undo, self.redo) if letter == "u" else (self.redo, self.undo)
        if not source:
            raise EditError("nothing to undo" if letter == "u" else "nothing to redo")
        target.append(self.buffer)
        self.buffer = source.pop()

    def insert_after(self, line: int, text: tuple[str, ...]) -> None:
        if text:
            self.buffer = self.buffer.splice(line + 1, line, text)

    def rewrite(self, first: int, last: int, change: Callable) -> None:
        """Change lines without altering their number, so marks stay in place."""
        lines = self.buffer.lines
        new = lines[:first - 1] + tuple(change(lines[first - 1:last])) + lines[last:]
        self.buffer = replace(self.buffer, lines=new, dot=last)

    def transfer(self, letter: str, first: int, last: int, scanner: Scanner) -> None:
        target = read_address(scanner, self.buffer)
        if target is None or scanner.rest():
            raise EditError(f"'{letter}' needs a destination line")
        moved = self.buffer.lines[first - 1:last]
        if letter == "m":
            if first <= target <= last:
                raise EditError("cannot move lines into themselves")
            self.buffer = self.buffer.splice(first, last, ())
            if target > last:
                target -= len(moved)
        self.insert_after(target, moved)

    def substitute(self, first: int, last: int, scanner: Scanner) -> None:
        delimiter = scanner.take()
        if not delimiter or delimiter.isalnum() or delimiter in " \\":
            raise EditError("expected s/pattern/replacement/")
        pattern = compile_pattern(scanner.delimited(delimiter))
        template = scanner.delimited(delimiter)
        flags = scanner.rest()
        if flags not in ("", "g"):
            raise EditError(f"unknown flag '{flags}'")
        lines = list(self.buffer.lines)
        changed = 0
        for index in range(first - 1, last):
            try:
                lines[index], times = pattern.subn(template, lines[index], count=flags != "g")
            except (re.error, IndexError) as error:
                raise EditError(f"bad replacement: {error}") from None
            if times:
                changed = index + 1
        if not changed:
            raise NoMatch(pattern)
        self.buffer = replace(self.buffer, lines=tuple(lines), dot=changed)

    def for_matching(self, first: int, last: int, scanner: Scanner) -> None:
        if scanner.take() != "/":
            raise EditError("expected g/pattern/command")
        pattern = compile_pattern(scanner.delimited("/"))
        command = scanner.rest() or "p"
        if command[0] not in ALLOWED_AFTER_G:
            raise EditError(f"'{command}' cannot be used with g")
        matches = [n for n in range(first, last + 1) if pattern.search(self.buffer.lines[n - 1])]
        if not matches:
            raise NoMatch(pattern)
        # Working upwards keeps the numbers of the lines still to do correct.
        order = matches if command[0] in "pn" else reversed(matches)
        for line in order:
            self.buffer = replace(self.buffer, dot=line)
            try:
                self.execute(command)
            except NoMatch:
                pass  # a substitution need not apply to every line


def main() -> None:
    numbered = enumerate((line.rstrip("\n") for line in sys.stdin), start=1)
    position = 0

    def lines() -> Iterator[str]:
        nonlocal position
        for position, line in numbered:
            yield line

    source = lines()
    editor = Editor(source)
    for command in source:
        number = position
        if not command.strip() or command.startswith("#"):
            continue
        try:
            editor.run(command)
        except EditError as error:
            print(f"line {number}: {command.strip()}: {error}")
    print(f"-- final text, {len(editor.buffer.lines)} lines")
    for line in editor.buffer.lines:
        print(line)


if __name__ == "__main__":
    main()
