"""Carry out keystrokes on a text, the way an editor for the terminal does.

Reads commands from standard input and prints their results.

The text is one string with "\\n" between its lines, and a place in it (the
cursor or a mark) is the number of characters in front of it. A line of keys is
first parsed completely (KeyParser) and then carried out (KeyRunner).
"""

import re
import sys
from bisect import bisect_left
from dataclasses import dataclass, field

MAX_STEPS = 5000
MAX_TEXT = 200000
SHIFT = "  "
COMMON_REGISTER = "&"
LETTERS = "abcdefghijklmnopqrstuvwxyz"
WORD_CHARACTERS = frozenset(LETTERS + LETTERS.upper() + "0123456789_")
BRACKETS = {"(": ")", "[": "]", "{": "}"}
ESCAPES = {"n": "\n", "\\": "\\", '"': '"'}

COUNTED_MOTIONS = "hljkwbeGft/?n"
PLAIN_MOTIONS = "0$^g`"
LINE_MOTIONS = "jkgG"
TARGET_KEYS = "dycUL><"
REGISTER_TARGET_KEYS = "dyc"
CHANGE_KEYS = "dcUL><ipP"


class CommandError(Exception):
    """A command cannot be carried out; the text is the message to print."""


class KeyFailure(Exception):
    """A key cannot be carried out; its column is added by the caller."""


# ---------------------------------------------------------------------------
# What the parser produces

@dataclass(frozen=True)
class Motion:
    name: str
    count: int | None = None    # None if it is missing
    argument: str = ""          # character, STRING or mark


@dataclass(frozen=True)
class LineCount:
    """The target of a doubled key: a number of lines from the cursor on."""
    count: int


@dataclass(frozen=True)
class TextObject:
    """A target with i or a: a word, or what stands between brackets or quotes."""
    around: bool
    kind: str


@dataclass(frozen=True)
class Key:
    name: str
    column: int
    count: int | None = None
    register: str = COMMON_REGISTER
    motion: Motion | None = None    # for keys that only move the cursor
    target: Motion | LineCount | TextObject | None = None
    argument: str = ""              # STRING, mark or macro


class KeyParser:
    """Reads the parts of a keys, macro or replace line from left to right."""

    def __init__(self, line, start):
        self.line = line.rstrip(" ")
        self.position = start

    def fail(self):
        raise CommandError(f"column {self.position + 1}: syntax error")

    def peek(self):
        """The next character that is no space, or "" at the end of the line."""
        while self.line.startswith(" ", self.position):
            self.position += 1
        return self.line[self.position:self.position + 1]

    def take(self, allowed):
        """The next character that is no space; it must be one of those allowed."""
        character = self.peek()
        if not character or character not in allowed:
            self.fail()
        self.position += 1
        return character

    def take_any(self):
        """The very next character, even if it is a space."""
        if self.position >= len(self.line):
            self.fail()
        self.position += 1
        return self.line[self.position - 1]

    def take_count(self):
        self.peek()
        match = re.compile("[1-9][0-9]{0,2}").match(self.line, self.position)
        if not match:
            return None
        self.position = match.end()
        return int(match.group())

    def take_string(self, may_be_empty=True):
        self.take('"')
        characters = []
        while (character := self.take_any()) != '"':
            if character == "\\":
                if self.line[self.position:self.position + 1] not in ESCAPES:
                    self.fail()
                character = ESCAPES[self.take_any()]
            characters.append(character)
        if not characters and not may_be_empty:
            self.position -= 1
            self.fail()
        return "".join(characters)

    def expect_end(self):
        if self.peek():
            self.fail()

    def parse_keys(self):
        keys = [self.parse_key()]
        while self.peek():
            keys.append(self.parse_key())
        return keys

    def parse_key(self):
        self.peek()
        column = self.position + 1
        if self.peek() == COMMON_REGISTER:
            self.position += 1
            register = self.take(LETTERS)
            count = self.take_count()
            name = self.take("pP" if count else REGISTER_TARGET_KEYS + "pP")
        else:
            register = COMMON_REGISTER
            count = self.take_count()
            allowed = COUNTED_MOTIONS + "pP.@"
            if count is None:
                allowed += PLAIN_MOTIONS + TARGET_KEYS + "im"
            name = self.take(allowed)

        if name in COUNTED_MOTIONS or name in PLAIN_MOTIONS:
            return Key(name, column, motion=self.finish_motion(name, count))
        target = self.parse_target(name) if name in TARGET_KEYS else None
        argument = ""
        if name in "ci":
            argument = self.take_string()
        elif name in "m@":
            argument = self.take(LETTERS)
        return Key(name, column, count, register, target=target, argument=argument)

    def finish_motion(self, name, count):
        """The motion whose COUNT and letter have been read."""
        argument = ""
        if name in "ft":
            argument = self.take_any()
        elif name in "/?":
            argument = self.take_string(may_be_empty=False)
        elif name == "`":
            argument = self.take(LETTERS)
        return Motion(name, count, argument)

    def parse_target(self, key):
        count = self.take_count()
        if count is not None:
            name = self.take(COUNTED_MOTIONS + key)
        else:
            name = self.take(COUNTED_MOTIONS + PLAIN_MOTIONS + key + "ia")
        if name == key:
            return LineCount(count or 1)
        if name in "ia":
            return TextObject(name == "a", self.take('w([{"'))
        return self.finish_motion(name, count)


def quote(text):
    """The text as a STRING."""
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{text}"'


# ---------------------------------------------------------------------------
# The text

@dataclass(frozen=True)
class Edit:
    """The characters from start to end are deleted and new ones inserted."""
    start: int
    end: int
    inserted: str = ""


@dataclass(frozen=True)
class Span:
    """The characters from start to end, or the lines from start to end.

    For lines, start is the start of the first one and end is the end of the
    last one, in front of its line end.
    """
    start: int
    end: int
    is_lines: bool = False


@dataclass(frozen=True)
class Register:
    text: str
    is_lines: bool


@dataclass
class Document:
    """The text with the cursor and the marks."""
    text: str = ""
    cursor: int = 0
    marks: dict[str, int] = field(default_factory=dict)

    def copy(self):
        return Document(self.text, self.cursor, dict(self.marks))

    def line_start(self, place):
        return self.text.rfind("\n", 0, place) + 1

    def line_end(self, place):
        end = self.text.find("\n", place)
        return len(self.text) if end < 0 else end

    def line_count(self):
        return self.text.count("\n") + 1

    def location(self, place):
        """Line and column of a place, as they are printed."""
        line = self.text.count("\n", 0, place) + 1
        return f"{line},{place - self.line_start(place) + 1}"

    def is_word_at(self, index):
        return 0 <= index < len(self.text) and self.text[index] in WORD_CHARACTERS

    def apply(self, edits, cursor=None):
        """Carry out edits that are in order and do not overlap.

        The cursor goes to the given place of the new text; without one, it
        moves with the text like a mark.
        """
        if not edits:
            if cursor is not None:
                self.cursor = cursor
            return
        parts = []
        shifts = [0]    # how far the text behind each edit moves
        done = 0
        for edit in edits:
            parts += (self.text[done:edit.start], edit.inserted)
            done = edit.end
            shifts.append(shifts[-1] + len(edit.inserted) - (edit.end - edit.start))
        parts.append(self.text[done:])
        if shifts[-1] + len(self.text) > MAX_TEXT:
            raise KeyFailure("text too long")
        ends = [edit.end for edit in edits]

        def moved(place):
            # A place in deleted text, or directly behind it, comes to lie in
            # front of what is inserted there.
            index = bisect_left(ends, place)
            if index < len(edits):
                place = min(place, edits[index].start)
            return place + shifts[index]

        self.marks = {name: moved(place) for name, place in self.marks.items()}
        self.cursor = moved(self.cursor) if cursor is None else cursor
        self.text = "".join(parts)


# ---------------------------------------------------------------------------
# Motions and targets

@dataclass(frozen=True)
class Search:
    forwards: bool
    string: str


def lines_moved(document, count):
    """The place count lines below the cursor, or above it if negative."""
    text = document.text
    start = document.line_start(document.cursor)
    column = document.cursor - start
    for _ in range(abs(count)):
        if count > 0:
            start = document.line_end(start) + 1
            if start > len(text):
                raise KeyFailure("cannot move")
        else:
            if start == 0:
                raise KeyFailure("cannot move")
            start = document.line_start(start - 1)
    return min(start + column, document.line_end(start))


def start_of_line(document, number):
    """The start of a line, or of the last one if number is None."""
    if number is None:
        return document.line_start(len(document.text))
    start = 0
    for _ in range(number - 1):
        start = document.line_end(start) + 1
        if start > len(document.text):
            raise KeyFailure("cannot move")
    return start


def word_moved(document, count, step, before, behind):
    """The count-th place in direction step at which a word begins or ends.

    before and behind say whether the character on that side of the place has to
    belong to a word.
    """
    place = document.cursor
    while count:
        place += step
        if not 0 <= place <= len(document.text):
            raise KeyFailure("cannot move")
        if (document.is_word_at(place - 1) == before
                and document.is_word_at(place) == behind):
            count -= 1
    return place


def character_place(document, count, character, first):
    """The index of the count-th such character of the line from first on."""
    end = document.line_end(document.cursor)
    index = first - 1
    for _ in range(count):
        index = document.text.find(character, index + 1, end)
        if index < 0:
            raise KeyFailure("not found")
    return index


def search_place(document, count, search):
    place = document.cursor
    for _ in range(count):
        if search.forwards:
            place = document.text.find(search.string, place + 1)
        else:
            last_end = place - 1 + len(search.string)
            place = document.text.rfind(search.string, 0, last_end) if place else -1
        if place < 0:
            raise KeyFailure("not found")
    return place


def word_span(document, around):
    start = end = document.cursor
    while document.is_word_at(start - 1):
        start -= 1
    while document.is_word_at(end):
        end += 1
    if start == end:
        raise KeyFailure("no word here")
    if around:
        while document.text.startswith(" ", end):
            end += 1
    return Span(start, end)


def find_partnerless(text, indexes, wanted, partner):
    """The first index with a wanted bracket that has no partner on the way."""
    depth = 0
    for index in indexes:
        if text[index] == partner:
            depth += 1
        elif text[index] == wanted:
            if depth == 0:
                return index
            depth -= 1
    raise KeyFailure("no brackets here")


def bracket_span(document, around, opening):
    text, cursor = document.text, document.cursor
    closing = BRACKETS[opening]
    left = find_partnerless(text, range(cursor - 1, -1, -1), opening, closing)
    right = find_partnerless(text, range(cursor, len(text)), closing, opening)
    return Span(left, right + 1) if around else Span(left + 1, right)


def quote_span(document, around):
    start = document.line_start(document.cursor)
    line = document.text[start:document.line_end(start)]
    quotes = [start + match.start() for match in re.finditer('"', line)]
    for left, right in zip(quotes[::2], quotes[1::2]):
        if left < document.cursor <= right:
            return Span(left, right + 1) if around else Span(left + 1, right)
    raise KeyFailure("no quotes here")


# ---------------------------------------------------------------------------
# The editor

class Editor:
    """All that keys can work on, and the keys themselves."""

    def __init__(self):
        self.document = Document()
        self.registers = {}
        self.macros = {}
        self.last_search = None
        self.last_change = None

    def snapshot(self):
        return (self.document.copy(), dict(self.registers),
                self.last_search, self.last_change)

    def restore(self, snapshot):
        (self.document, self.registers,
         self.last_search, self.last_change) = snapshot

    # Motions and targets

    def motion_end(self, motion):
        """The place where a motion from the cursor ends."""
        document = self.document
        cursor = document.cursor
        count = motion.count or 1
        match motion.name:
            case "h" | "l":
                place = cursor + (count if motion.name == "l" else -count)
                if not 0 <= place <= len(document.text):
                    raise KeyFailure("cannot move")
                return place
            case "j":
                return lines_moved(document, count)
            case "k":
                return lines_moved(document, -count)
            case "w":
                return word_moved(document, count, 1, before=False, behind=True)
            case "b":
                return word_moved(document, count, -1, before=False, behind=True)
            case "e":
                return word_moved(document, count, 1, before=True, behind=False)
            case "0":
                return document.line_start(cursor)
            case "$":
                return document.line_end(cursor)
            case "^":
                place = document.line_start(cursor)
                while document.text.startswith(" ", place):
                    place += 1
                return place
            case "g":
                return 0
            case "G":
                return start_of_line(document, motion.count)
            case "f":
                return character_place(document, count, motion.argument, cursor + 1)
            case "t":
                return character_place(document, count, motion.argument, cursor) + 1
            case "/" | "?":
                search = Search(motion.name == "/", motion.argument)
                place = search_place(document, count, search)
                self.last_search = search
                return place
            case "n":
                if self.last_search is None:
                    raise KeyFailure("nothing to repeat")
                return search_place(document, count, self.last_search)
            case "`":
                if motion.argument not in document.marks:
                    raise KeyFailure(f"no mark {motion.argument}")
                return document.marks[motion.argument]
        raise AssertionError(f"motion {motion.name}")

    def target_span(self, target):
        document = self.document
        if isinstance(target, TextObject):
            if target.kind == "w":
                return word_span(document, target.around)
            if target.kind == '"':
                return quote_span(document, target.around)
            return bracket_span(document, target.around, target.kind)
        if isinstance(target, LineCount):
            end = document.line_end(document.cursor)
            for _ in range(target.count - 1):
                if end == len(document.text):
                    raise KeyFailure("not enough lines")
                end = document.line_end(end + 1)
            return Span(document.line_start(document.cursor), end, is_lines=True)
        place = self.motion_end(target)
        start, end = sorted((document.cursor, place))
        if target.name in LINE_MOTIONS:
            return Span(document.line_start(start), document.line_end(end),
                        is_lines=True)
        return Span(start, end)

    # Keys

    def press(self, key):
        """Carry out any key but . and @."""
        if key.motion:
            self.document.cursor = self.motion_end(key.motion)
        elif key.name == "m":
            self.document.marks[key.argument] = self.document.cursor
        elif key.name == "i":
            self.insert(self.document.cursor, key.argument)
        elif key.name in "pP":
            self.put(key)
        else:
            self.press_with_target(key, self.target_span(key.target))
        if len(self.document.text) > MAX_TEXT:
            raise KeyFailure("text too long")
        if key.name in CHANGE_KEYS:
            self.last_change = key

    def press_with_target(self, key, span):
        document = self.document
        content = document.text[span.start:span.end]
        if key.name in REGISTER_TARGET_KEYS:
            self.registers[key.register] = Register(content, span.is_lines)
        match key.name:
            case "d":
                self.delete(span)
            case "y":
                document.cursor = span.start
            case "c":
                document.apply([Edit(span.start, span.end, key.argument)],
                               cursor=span.start + len(key.argument))
            case "U" | "L":
                changed = content.upper() if key.name == "U" else content.lower()
                document.text = (document.text[:span.start] + changed
                                 + document.text[span.end:])
                document.cursor = span.start
            case ">" | "<":
                self.shift_lines(span, to_right=key.name == ">")

    def insert(self, place, string):
        """Insert a string and put the cursor behind it."""
        self.document.apply([Edit(place, place, string)], cursor=place + len(string))

    def delete(self, span):
        document = self.document
        if not span.is_lines:
            document.apply([Edit(span.start, span.end)], cursor=span.start)
        elif span.end < len(document.text):
            document.apply([Edit(span.start, span.end + 1)], cursor=span.start)
        else:
            # No line follows: the line end in front of the lines goes instead.
            start = max(span.start - 1, 0)
            document.apply([Edit(start, span.end)], cursor=document.line_start(start))

    def shift_lines(self, span, to_right):
        document = self.document
        first = start = document.line_start(span.start)
        last_end = document.line_end(span.end)
        edits = []
        while start <= last_end:
            end = document.line_end(start)
            if to_right:
                if end > start:
                    edits.append(Edit(start, start, SHIFT))
            else:
                line = document.text[start:min(end, start + len(SHIFT))]
                spaces = len(line) - len(line.lstrip(" "))
                if spaces:
                    edits.append(Edit(start, start + spaces))
            start = end + 1
        document.apply(edits, cursor=first)

    def put(self, key):
        document = self.document
        register = self.registers.get(key.register)
        if register is None:
            raise KeyFailure(f"register {key.register} is not set")
        count = key.count or 1
        if len(document.text) + len(register.text) * count > MAX_TEXT:
            raise KeyFailure("text too long")
        behind = key.name == "p"
        if not register.is_lines:
            place = document.cursor
            self.insert(place, register.text * count)
            if not behind:
                document.cursor = place
            return
        lines = "\n".join([register.text] * count)
        if behind:
            place = document.line_end(document.cursor)
            document.apply([Edit(place, place, "\n" + lines)], cursor=place + 1)
        else:
            place = document.line_start(document.cursor)
            document.apply([Edit(place, place, lines + "\n")], cursor=place)


class KeyRunner:
    """Carries out the keys of one line, with . and @, and counts them."""

    def __init__(self, editor):
        self.editor = editor
        self.steps = 0
        self.running = []   # the macros that are being carried out

    def run_line(self, keys):
        """Carry out all keys, or none of them if one fails."""
        before = self.editor.snapshot()
        for key in keys:
            try:
                self.run(key)
            except KeyFailure as error:
                self.editor.restore(before)
                raise CommandError(f"column {key.column}: {error}") from None

    def run(self, key):
        if key.name == ".":
            change = self.editor.last_change
            if change is None:
                raise KeyFailure("nothing to repeat")
            for _ in range(key.count or 1):
                self.press(change)
        elif key.name == "@":
            self.run_macro(key.argument, key.count or 1)
        else:
            self.press(key)

    def press(self, key):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise KeyFailure("too many steps")
        self.editor.press(key)

    def run_macro(self, name, count):
        if name not in self.editor.macros:
            raise KeyFailure(f"no macro {name}")
        if name in self.running:
            raise KeyFailure(f"macro {name} is running")
        self.running.append(name)
        for _ in range(count):
            for key in self.editor.macros[name]:
                self.run(key)
        self.running.pop()


# ---------------------------------------------------------------------------
# Commands

class Session:
    """Reads the lines of the input and carries out the commands."""

    def __init__(self, lines):
        self.lines = [(number, line) for number, line in enumerate(lines, 1)
                      if line.strip(" ") and not line.lstrip(" ").startswith("#")]
        self.next_line = 0
        self.editor = Editor()
        self.undo_steps = []    # (document before, document after) of a line
        self.redo_steps = []
        self.key_commands = {
            "keys": self.keys,
            "macro": self.macro,
            "replace": self.replace,
        }
        self.field_commands = {
            "text": self.text,
            "undo": self.undo,
            "redo": self.redo,
            "show": self.show,
            "state": self.state,
        }

    def take_line(self):
        self.next_line += 1
        return self.lines[self.next_line - 1]

    def run(self):
        """Carry out all commands; yields the lines to print."""
        while self.next_line < len(self.lines):
            number, line = self.take_line()
            try:
                yield from self.execute(line)
            except CommandError as error:
                yield f"line {number}: {error}"

    def execute(self, line):
        word, *fields = line.split()
        if word in self.key_commands:
            parser = KeyParser(line, line.index(word) + len(word))
            return self.key_commands[word](parser) or []
        if word in self.field_commands:
            return self.field_commands[word](fields) or []
        raise CommandError(f"unknown command {word}")

    # Commands that are read by a KeyParser

    def keys(self, parser):
        keys = parser.parse_keys()
        before = self.editor.document.copy()
        KeyRunner(self.editor).run_line(keys)
        self.remember_change(before)

    def macro(self, parser):
        name = parser.take(LETTERS)
        self.editor.macros[name] = parser.parse_keys()

    def replace(self, parser):
        old = parser.take_string(may_be_empty=False)
        new = parser.take_string()
        parser.expect_end()
        document = self.editor.document
        before = document.copy()
        edits = [Edit(match.start(), match.end(), new)
                 for match in re.finditer(re.escape(old), document.text)]
        if not edits:
            raise CommandError("not found")
        try:
            document.apply(edits)
        except KeyFailure as error:
            raise CommandError(str(error)) from None
        self.remember_change(before)
        return [f"{len(edits)} replaced"]

    def remember_change(self, before):
        """Make a line that is done available for undo if it changed the text."""
        document = self.editor.document
        if document.text != before.text:
            self.undo_steps.append((before, document.copy()))
            self.redo_steps.clear()

    # Commands with fields

    def text(self, fields):
        block = []
        ended = False
        while self.next_line < len(self.lines) and not ended:
            number, line = self.take_line()
            line = line.strip(" ")
            ended = line == "end"
            if not ended:
                block.append((number, line))
        if fields:
            raise CommandError("wrong number of fields")
        if not ended:
            raise CommandError("missing end")
        for number, line in block:
            if len(line) < 2 or line[0] != '"' or line[-1] != '"':
                return [f"line {number}: malformed line"]
        self.editor.document = Document("\n".join(line[1:-1] for _, line in block))
        self.undo_steps.clear()
        self.redo_steps.clear()

    def undo(self, fields):
        if fields:
            raise CommandError("wrong number of fields")
        if not self.undo_steps:
            raise CommandError("nothing to undo")
        step = self.undo_steps.pop()
        self.redo_steps.append(step)
        self.editor.document = step[0].copy()

    def redo(self, fields):
        if fields:
            raise CommandError("wrong number of fields")
        if not self.redo_steps:
            raise CommandError("nothing to redo")
        step = self.redo_steps.pop()
        self.undo_steps.append(step)
        self.editor.document = step[1].copy()

    def show(self, fields):
        if len(fields) not in (0, 2):
            raise CommandError("wrong number of fields")
        for text in fields:
            if not re.fullmatch("[0-9]+", text):
                raise CommandError(f"bad field {text}")
        lines = self.editor.document.text.split("\n")
        first, last = map(int, fields) if fields else (1, len(lines))
        if not 1 <= first <= last <= len(lines):
            raise CommandError("no such lines")
        return [f'{number} "{lines[number - 1]}"' for number in range(first, last + 1)]

    def state(self, fields):
        if fields:
            raise CommandError("wrong number of fields")
        document = self.editor.document
        output = [f"cursor {document.location(document.cursor)}"
                  f" of {document.line_count()} lines"]
        # The common register "&" sorts before the letters.
        for name, register in sorted(self.editor.registers.items()):
            kind = "lines" if register.is_lines else "chars"
            output.append(f"register {name}: {kind} {quote(register.text)}")
        for name, place in sorted(document.marks.items()):
            output.append(f"mark {name}: {document.location(place)}")
        return output


def main():
    sys.set_int_max_str_digits(0)   # numbers may have any number of digits
    for text in Session(sys.stdin.read().split("\n")).run():
        print(text)


if __name__ == "__main__":
    main()
