#!/usr/bin/env python3
"""Carry out editor keystrokes on a text (commands are read from stdin)."""

import re
import sys
from bisect import bisect_left
from dataclasses import dataclass
from string import ascii_lowercase

MAX_TEXT = 200000
MAX_STEPS = 5000

COUNTED_MOTIONS = "hjklwbeGft/?n"
PLAIN_MOTIONS = "0$^g`"
LINE_MOTIONS = "jkgG"
OPERATORS = "dycUL><"
OPENING = {"(": ")", "[": "]", "{": "}"}

WORD_CHAR = "[A-Za-z0-9_]"
WORD_START = re.compile(f"(?<!{WORD_CHAR}){WORD_CHAR}")
WORD_LAST = re.compile(f"{WORD_CHAR}(?!{WORD_CHAR})")


class CommandError(Exception):
    """A command that cannot be carried out; the message is what gets printed."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line  # if it is not the line of the command


class KeyFailure(Exception):
    """A key that fails; the column is added by the caller."""


# --------------------------------------------------------------------------
# Parsing.


@dataclass(frozen=True)
class Motion:
    name: str
    count: int | None = None  # None if not typed
    arg: str = ""  # character, search string or mark letter


@dataclass(frozen=True)
class Lines:
    count: int


@dataclass(frozen=True)
class TextObject:
    around: bool
    kind: str  # w ( [ { or "


@dataclass(frozen=True)
class Key:
    column: int
    op: str  # an operator, one of i p P m . @, or "move"
    register: str = "&"
    count: int = 1
    target: object = None  # Motion, Lines or TextObject
    string: str = ""
    name: str = ""  # mark or macro letter


class Scanner:
    """Reads a line from left to right; errors point at the offending place."""

    def __init__(self, line, pos):
        self.line = line
        self.pos = pos

    def fail(self):
        raise CommandError(f"column {self.pos + 1}: syntax error")

    def peek(self):
        """The next character that is no space, or "" at the end."""
        while self.pos < len(self.line) and self.line[self.pos] == " ":
            self.pos += 1
        return self.line[self.pos:self.pos + 1]

    def raw(self):
        """The very next character, which may be a space."""
        if self.pos >= len(self.line):
            self.fail()
        self.pos += 1
        return self.line[self.pos - 1]

    def expect(self, allowed):
        char = self.peek()
        if not char or char not in allowed:
            self.fail()
        self.pos += 1
        return char

    def end(self):
        if self.peek():
            self.fail()

    def count(self):
        """An optional COUNT, or None."""
        first = self.peek()
        if not first or first not in "123456789":
            return None
        start = self.pos
        while (self.pos < len(self.line) and self.pos - start < 3
               and self.line[self.pos] in "0123456789"):
            self.pos += 1
        return int(self.line[start:self.pos])

    def string(self, empty_allowed=True):
        self.expect('"')
        result = []
        while True:
            char = self.raw()
            if char == '"':
                if not result and not empty_allowed:
                    self.pos -= 1
                    self.fail()
                return "".join(result)
            if char == "\\":
                escaped = self.raw()
                if escaped not in 'n\\"':
                    self.pos -= 1
                    self.fail()
                char = "\n" if escaped == "n" else escaped
            result.append(char)

    def motion(self, name, count):
        """The rest of a motion whose letter has been read."""
        arg = ""
        if name in "ft":
            arg = self.raw()
        elif name in "/?":
            arg = self.string(empty_allowed=False)
        elif name == "`":
            arg = self.expect(ascii_lowercase)
        return Motion(name, count, arg)

    def target(self, operator):
        count = self.count()
        allowed = operator + COUNTED_MOTIONS
        if count is None:
            allowed += PLAIN_MOTIONS + "ia"
        char = self.expect(allowed)
        if char == operator:
            return Lines(count or 1)
        if char in "ia":
            return TextObject(char == "a", self.expect('w([{"'))
        return self.motion(char, count)

    def key(self):
        self.peek()
        column = self.pos + 1
        register = "&"
        if self.peek() == "&":
            self.pos += 1
            register = self.expect(ascii_lowercase)
            count = self.count()
            char = self.expect("pP" if count else "dycpP")
        else:
            count = self.count()
            allowed = COUNTED_MOTIONS + "pP.@"
            if count is None:
                allowed += PLAIN_MOTIONS + OPERATORS + "im"
            char = self.expect(allowed)

        times = count or 1
        if char in OPERATORS:
            target = self.target(char)
            string = self.string() if char == "c" else ""
            return Key(column, char, register, target=target, string=string)
        if char == "i":
            return Key(column, char, string=self.string())
        if char in "pP":
            return Key(column, char, register, times)
        if char in "m@":
            return Key(column, char, count=times,
                       name=self.expect(ascii_lowercase))
        if char == ".":
            return Key(column, char, count=times)
        return Key(column, "move", target=self.motion(char, count))

    def keys(self):
        """One or more keys up to the end of the line."""
        result = [self.key()]
        while self.peek():
            result.append(self.key())
        return tuple(result)


# --------------------------------------------------------------------------
# The editor.


def is_word(char):
    return char.isalnum() or char == "_"


class Editor:
    def __init__(self):
        self.registers = {}  # name -> (holds whole lines, string)
        self.macros = {}
        self.last_search = None  # (/ or ?, string)
        self.last_change = None  # Key
        self.new_text("")

    def new_text(self, text):
        self.text = text
        self.cursor = 0
        self.marks = {}
        self.undo_stack = []
        self.redo_stack = []

    # -- state snapshots ---------------------------------------------------

    def document(self):
        return self.text, self.cursor, dict(self.marks)

    def restore_document(self, document):
        self.text, self.cursor, marks = document
        self.marks = dict(marks)

    def everything(self):
        return (self.document(), dict(self.registers),
                self.last_search, self.last_change)

    def restore_everything(self, saved):
        document, registers, self.last_search, self.last_change = saved
        self.restore_document(document)
        self.registers = dict(registers)

    def record(self, before):
        """Note a finished line for undo, if it made the text different."""
        if before[0] != self.text:
            self.undo_stack.append((before, self.document()))
            self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            raise CommandError("nothing to undo")
        step = self.undo_stack.pop()
        self.redo_stack.append(step)
        self.restore_document(step[0])

    def redo(self):
        if not self.redo_stack:
            raise CommandError("nothing to redo")
        step = self.redo_stack.pop()
        self.undo_stack.append(step)
        self.restore_document(step[1])

    # -- lines ---------------------------------------------------------------

    def line_start(self, pos):
        return self.text.rfind("\n", 0, pos) + 1

    def line_end(self, pos):
        end = self.text.find("\n", pos)
        return len(self.text) if end < 0 else end

    def line_of(self, pos):
        return self.text.count("\n", 0, pos)

    def line_count(self):
        return self.text.count("\n") + 1

    def start_of_line(self, index):
        return len(self.text) - len(self.text.split("\n", index)[-1])

    def place(self, pos):
        """Line and column, both counted from 1."""
        return self.line_of(pos) + 1, pos - self.line_start(pos) + 1

    # -- changing the text ---------------------------------------------------

    def check_length(self, length):
        if length > MAX_TEXT:
            raise KeyFailure("text too long")

    def splice(self, edits):
        """Apply ascending, disjoint (start, end, replacement) edits.

        Every edit is a deletion followed by an insertion for the marks and the
        cursor; the new cursor is returned by the same rule as for a mark.
        """
        parts = []
        previous = 0
        starts = []
        shifts = [0]  # how far text behind the first n edits has moved
        for start, end, new in edits:
            parts += (self.text[previous:start], new)
            previous = end
            starts.append(start)
            shifts.append(shifts[-1] + len(new) - (end - start))
        parts.append(self.text[previous:])

        def moved(pos):
            i = bisect_left(starts, pos) - 1  # last edit starting before pos
            if i < 0:
                return pos
            start, end, _ = edits[i]
            if pos <= end:
                return start + shifts[i]
            return pos + shifts[i + 1]

        self.text = "".join(parts)
        self.marks = {name: moved(pos) for name, pos in self.marks.items()}
        self.cursor = moved(self.cursor)

    def replace_range(self, start, end, new):
        self.check_length(len(self.text) - (end - start) + len(new))
        self.splice([(start, end, new)])

    def replace_all(self, old, new):
        edits = []
        pos = self.text.find(old)
        while pos >= 0:
            edits.append((pos, pos + len(old), new))
            pos = self.text.find(old, pos + len(old))
        if not edits:
            raise CommandError("not found")
        if len(self.text) + len(edits) * (len(new) - len(old)) > MAX_TEXT:
            raise CommandError("text too long")
        self.splice(edits)
        return len(edits)

    # -- motions -------------------------------------------------------------

    def move(self, motion):
        """Where the motion ends, starting at the cursor."""
        name, count = motion.name, motion.count or 1
        text, pos = self.text, self.cursor
        if name in "hl":
            pos += count if name == "l" else -count
            if not 0 <= pos <= len(text):
                raise KeyFailure("cannot move")
            return pos
        if name in "jk":
            line = self.line_of(pos) + (count if name == "j" else -count)
            if not 0 <= line < self.line_count():
                raise KeyFailure("cannot move")
            column = pos - self.line_start(pos)
            start = self.start_of_line(line)
            return min(start + column, self.line_end(start))
        if name in "wbe":
            for _ in range(count):
                pos = self.next_word_place(name, pos)
            return pos
        if name == "0":
            return self.line_start(pos)
        if name == "$":
            return self.line_end(pos)
        if name == "^":
            start, end = self.line_start(pos), self.line_end(pos)
            line = text[start:end]
            return start + len(line) - len(line.lstrip(" "))
        if name == "g":
            return 0
        if name == "G":
            if motion.count is None:
                return self.line_start(len(text))
            if count > self.line_count():
                raise KeyFailure("cannot move")
            return self.start_of_line(count - 1)
        if name in "ft":
            return self.find_in_line(name, motion.arg, count)
        if name in "/?":
            self.last_search = (name, motion.arg)
            return self.search(count)
        if name == "n":
            if self.last_search is None:
                raise KeyFailure("nothing to repeat")
            return self.search(count)
        if motion.arg not in self.marks:
            raise KeyFailure(f"no mark {motion.arg}")
        return self.marks[motion.arg]

    def next_word_place(self, name, pos):
        if name == "w":
            match = WORD_START.search(self.text, pos + 1)
            if match:
                return match.start()
        elif name == "e":
            match = WORD_LAST.search(self.text, pos)
            if match:
                return match.end()
        else:
            for i in range(min(pos, len(self.text)) - 1, -1, -1):
                if WORD_START.match(self.text, i):
                    return i
        raise KeyFailure("cannot move")

    def find_in_line(self, name, char, count):
        end = self.line_end(self.cursor)
        index = self.cursor if name == "f" else self.cursor - 1
        for _ in range(count):
            index = self.text.find(char, index + 1, end)
            if index < 0:
                raise KeyFailure("not found")
        return index if name == "f" else index + 1

    def search(self, count):
        direction, string = self.last_search
        pos = self.cursor
        for _ in range(count):
            if direction == "/":
                pos = self.text.find(string, pos + 1)
            elif pos > 0:
                pos = self.text.rfind(string, 0, pos - 1 + len(string))
            else:
                pos = -1
            if pos < 0:
                raise KeyFailure("not found")
        return pos

    # -- targets -------------------------------------------------------------

    def resolve(self, target):
        """("chars", start, end) or ("lines", first line, last line)."""
        if isinstance(target, Lines):
            first = self.line_of(self.cursor)
            last = first + target.count - 1
            if last >= self.line_count():
                raise KeyFailure("not enough lines")
            return "lines", first, last
        if isinstance(target, TextObject):
            if target.kind == "w":
                return ("chars", *self.word_object(target.around))
            if target.kind == '"':
                return ("chars", *self.quote_object(target.around))
            return ("chars", *self.bracket_object(target.around, target.kind))
        end = self.move(target)
        if target.name in LINE_MOTIONS:
            lines = self.line_of(self.cursor), self.line_of(end)
            return "lines", min(lines), max(lines)
        return "chars", min(self.cursor, end), max(self.cursor, end)

    def word_object(self, around):
        text = self.text
        start = end = self.cursor
        while start > 0 and is_word(text[start - 1]):
            start -= 1
        while end < len(text) and is_word(text[end]):
            end += 1
        if start == end:
            raise KeyFailure("no word here")
        while around and end < len(text) and text[end] == " ":
            end += 1
        return start, end

    def bracket_object(self, around, opening):
        closing = OPENING[opening]
        text = self.text
        # Leftwards, jumping from bracket to bracket.
        depth = 0
        left = self.cursor
        next_open = text.rfind(opening, 0, left)
        next_close = text.rfind(closing, 0, left)
        while True:
            left = max(next_open, next_close)
            if left < 0:
                raise KeyFailure("no brackets here")
            if left == next_close:
                depth += 1
                next_close = text.rfind(closing, 0, left)
            elif depth:
                depth -= 1
                next_open = text.rfind(opening, 0, left)
            else:
                break
        brackets = re.compile("[" + re.escape(opening + closing) + "]")
        for match in brackets.finditer(text, self.cursor):
            if match.group() == opening:
                depth += 1
            elif depth:
                depth -= 1
            else:
                right = match.start()
                if around:
                    return left, right + 1
                return left + 1, right
        raise KeyFailure("no brackets here")

    def quote_object(self, around):
        start, end = self.line_start(self.cursor), self.line_end(self.cursor)
        quotes = [i for i in range(start, end) if self.text[i] == '"']
        for left, right in zip(quotes[::2], quotes[1::2]):
            if left < self.cursor <= right:
                return (left, right + 1) if around else (left + 1, right)
        raise KeyFailure("no quotes here")

    def line_span(self, first, last):
        """The characters of the lines, without the last line end."""
        return (self.start_of_line(first),
                self.line_end(self.start_of_line(last)))

    # -- keys ------------------------------------------------------------------

    def run_keys(self, keys):
        """Carry out a whole line of keys, or nothing at all."""
        saved = self.everything()
        self.steps = 0
        self.running = set()
        for key in keys:
            try:
                self.run_key(key)
            except KeyFailure as failure:
                self.restore_everything(saved)
                raise CommandError(f"column {key.column}: {failure}") from None
        self.record(saved[0])

    def run_key(self, key):
        if key.op == "@":
            self.run_macro(key.name, key.count)
        elif key.op == ".":
            change = self.last_change
            if change is None:
                raise KeyFailure("nothing to repeat")
            for _ in range(key.count):
                self.run_key(change)
        else:
            self.steps += 1
            if self.steps > MAX_STEPS:
                raise KeyFailure("too many steps")
            self.perform(key)

    def run_macro(self, name, count):
        if name not in self.macros:
            raise KeyFailure(f"no macro {name}")
        if name in self.running:
            raise KeyFailure(f"macro {name} is running")
        self.running.add(name)
        for _ in range(count):
            for key in self.macros[name]:
                self.run_key(key)
        self.running.remove(name)

    def perform(self, key):
        op = key.op
        if op == "move":
            self.cursor = self.move(key.target)
            return
        if op == "m":
            self.marks[key.name] = self.cursor
            return
        if op == "y":
            self.yank(key)
            return
        if op == "d":
            self.delete(key)
        elif op == "c":
            self.change(key)
        elif op in "UL":
            self.change_case(key)
        elif op in "<>":
            self.shift(key)
        elif op == "i":
            self.insert(key.string)
        else:
            self.put(key)
        self.last_change = key

    def insert(self, string):
        """Insert at the cursor and leave the cursor behind the string."""
        pos = self.cursor
        self.replace_range(pos, pos, string)
        self.cursor = pos + len(string)

    def yank(self, key):
        kind, first, last = self.resolve(key.target)
        lines = kind == "lines"
        start, end = self.line_span(first, last) if lines else (first, last)
        self.registers[key.register] = (lines, self.text[start:end])
        self.cursor = start

    def delete(self, key):
        kind, first, last = self.resolve(key.target)
        if kind == "chars":
            self.registers[key.register] = (False, self.text[first:last])
            self.replace_range(first, last, "")
            self.cursor = first
            return
        start, end = self.line_span(first, last)
        self.registers[key.register] = (True, self.text[start:end])
        if end < len(self.text):  # a line follows
            self.replace_range(start, end + 1, "")
            self.cursor = start
        else:
            self.replace_range(max(start - 1, 0), end, "")
            self.cursor = self.line_start(len(self.text))

    def change(self, key):
        kind, first, last = self.resolve(key.target)
        lines = kind == "lines"
        start, end = self.line_span(first, last) if lines else (first, last)
        self.registers[key.register] = (lines, self.text[start:end])
        self.check_length(len(self.text) - (end - start) + len(key.string))
        self.replace_range(start, end, "")
        self.cursor = start
        self.insert(key.string)

    def change_case(self, key):
        kind, first, last = self.resolve(key.target)
        if kind == "lines":
            first, last = self.line_span(first, last)
        convert = str.upper if key.op == "U" else str.lower
        self.text = (self.text[:first] + convert(self.text[first:last])
                     + self.text[last:])
        self.cursor = first

    def shift(self, key):
        kind, first, last = self.resolve(key.target)
        if kind == "chars":
            first, last = self.line_of(first), self.line_of(last)
        start, end = self.line_span(first, last)
        edits = []
        pos = start
        for line in self.text[start:end].split("\n"):
            if key.op == ">":
                if line:
                    edits.append((pos, pos, "  "))
            else:
                spaces = min(2, len(line) - len(line.lstrip(" ")))
                if spaces:
                    edits.append((pos, pos + spaces, ""))
            pos += len(line) + 1
        if key.op == ">":
            self.check_length(len(self.text) + 2 * len(edits))
        self.splice(edits)
        self.cursor = start

    def put(self, key):
        if key.register not in self.registers:
            raise KeyFailure(f"register {key.register} is not set")
        lines, string = self.registers[key.register]
        before = key.op == "P"
        # Check the size before building a possibly huge string.
        added = (len(string) + lines) * key.count
        self.check_length(len(self.text) + added)
        if not lines:
            pos = self.cursor
            self.replace_range(pos, pos, string * key.count)
            self.cursor = pos if before else pos + len(string) * key.count
            return
        block = "\n".join([string] * key.count)
        if before:
            pos = self.line_start(self.cursor)
            self.replace_range(pos, pos, block + "\n")
            self.cursor = pos
        else:
            pos = self.line_end(self.cursor)
            self.replace_range(pos, pos, "\n" + block)
            self.cursor = pos + 1

    # -- output ----------------------------------------------------------------

    def show(self, first=None, last=None):
        lines = self.text.split("\n")
        if first is None:
            first, last = 1, len(lines)
        elif not 1 <= first <= last <= len(lines):
            raise CommandError("no such lines")
        return [f'{n} "{lines[n - 1]}"' for n in range(first, last + 1)]

    def state(self):
        line, column = self.place(self.cursor)
        output = [f"cursor {line},{column} of {self.line_count()} lines"]
        for name in ["&", *ascii_lowercase]:
            if name in self.registers:
                lines, string = self.registers[name]
                escaped = (string.replace("\\", "\\\\").replace('"', '\\"')
                           .replace("\n", "\\n"))
                kind = "lines" if lines else "chars"
                output.append(f'register {name}: {kind} "{escaped}"')
        for name in sorted(self.marks):
            line, column = self.place(self.marks[name])
            output.append(f"mark {name}: {line},{column}")
        return output


# --------------------------------------------------------------------------
# Commands.


def parse_number(field):
    """The value of a field made of digits (large values are capped), or None."""
    if not re.fullmatch("[0-9]+", field):
        return None
    digits = field.lstrip("0") or "0"
    return int(digits) if len(digits) < 10 else 10**10


class Session:
    def __init__(self, lines):
        # (number, stripped line) of all lines that count.
        self.lines = iter(
            (number, line)
            for number, line in enumerate(lines, 1)
            if line.strip() and not line.strip().startswith("#"))
        self.editor = Editor()

    def run(self):
        for number, line in self.lines:
            try:
                for output in self.execute(number, line.rstrip()):
                    print(output)
            except CommandError as error:
                print(f"line {error.line or number}: {error}")

    def execute(self, number, line):
        word, *fields = line.split()
        editor = self.editor
        scanner = Scanner(line, line.index(word) + len(word))
        if word == "text":
            self.read_block(number, fields)
        elif word == "keys":
            editor.run_keys(scanner.keys())
        elif word == "macro":
            name = scanner.expect(ascii_lowercase)
            editor.macros[name] = scanner.keys()
        elif word == "replace":
            old = scanner.string(empty_allowed=False)
            new = scanner.string()
            scanner.end()
            before = editor.document()
            count = editor.replace_all(old, new)
            editor.record(before)
            return [f"{count} replaced"]
        elif word in ("undo", "redo", "state"):
            if fields:
                raise CommandError("wrong number of fields")
            return getattr(editor, word)() or []
        elif word == "show":
            return self.show(fields)
        else:
            raise CommandError(f"unknown command {word}")
        return []

    def show(self, fields):
        if len(fields) not in (0, 2):
            raise CommandError("wrong number of fields")
        numbers = []
        for field in fields:
            value = parse_number(field)
            if value is None:
                raise CommandError(f"bad field {field}")
            numbers.append(value)
        return self.editor.show(*numbers)

    def read_block(self, number, fields):
        content = []
        bad_line = None
        ended = False
        for inner_number, line in self.lines:
            line = line.strip()
            if line == "end":
                ended = True
                break
            if len(line) >= 2 and line[0] == line[-1] == '"':
                content.append(line[1:-1])
            elif bad_line is None:
                bad_line = inner_number
        if fields:
            raise CommandError("wrong number of fields")
        if not ended:
            raise CommandError("missing end")
        if bad_line is not None:
            raise CommandError("malformed line", bad_line)
        self.editor.new_text("\n".join(content))


def main():
    Session(sys.stdin.read().split("\n")).run()


if __name__ == "__main__":
    main()
