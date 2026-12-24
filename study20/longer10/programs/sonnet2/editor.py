#!/usr/bin/env python3
"""Carry out keystrokes on a text, the way a terminal editor does.

The text is one string; the cursor and the marks are offsets into it.
"""

import re
import sys
from dataclasses import dataclass

MAX_TEXT = 200000
MAX_STEPS = 5000

WORD = "[A-Za-z0-9_]"
WORD_CHAR = re.compile(WORD)
WORD_START = re.compile(f"(?<!{WORD}){WORD}")
WORD_END = re.compile(f"{WORD}(?!{WORD})")
COUNT = re.compile("[1-9][0-9]{0,2}")

# Keys that may have a count in front of them.
COUNTED_MOTIONS = "hljkwbeGft/?n"
PLAIN_MOTIONS = "0$^g`"
COUNTED_KEYS = COUNTED_MOTIONS + "pP.@"
OPERATORS = "dycUL<>"
REGISTER_KEYS = "dycpP"
CHANGES = "dcUL<>ipP"
LINE_MOTIONS = "jkgG"
BRACKETS = {"(": ")", "[": "]", "{": "}"}
ESCAPES = {"n": "\n", "\\": "\\", '"': '"'}


class CommandError(Exception):
    """A command failed; the message is printed with the line number.

    The number is that of the command unless another line is given.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


class KeyFailure(Exception):
    """A key could not be carried out."""


# --- parsed keys -------------------------------------------------------------

@dataclass
class Motion:
    name: str
    count: int = None
    argument: str = None  # character, search string or mark letter


@dataclass
class Target:
    kind: str  # "motion", "lines", "word", "pair" or "quote"
    motion: Motion = None
    count: int = 1
    around: bool = False
    bracket: str = None


@dataclass
class Key:
    name: str  # an operator, i, p, P, m, ".", "@" or "move"
    column: int = 0
    register: str = ""
    count: int = None
    target: Target = None
    motion: Motion = None
    string: str = None
    letter: str = None


# --- parsing -----------------------------------------------------------------

class Scanner:
    """Reads one line; a failure names the first impossible character."""

    def __init__(self, line, position):
        self.line = line.rstrip(" ")
        self.position = position

    def fail(self, position=None):
        if position is None:
            position = self.position
        column = min(position, len(self.line)) + 1
        raise CommandError(f"column {column}: syntax error")

    def peek(self):
        return self.line[self.position:self.position + 1]

    def skip_spaces(self):
        while self.peek() == " ":
            self.position += 1

    def at_end(self):
        self.skip_spaces()
        return self.position >= len(self.line)

    def take(self, allowed=None):
        """The next character, which must be one of the allowed ones."""
        char = self.peek()
        if not char or (allowed is not None and char not in allowed):
            self.fail()
        self.position += 1
        return char

    def letter(self):
        self.skip_spaces()
        return self.take("abcdefghijklmnopqrstuvwxyz")

    def count(self):
        match = COUNT.match(self.line, self.position)
        if not match:
            return None
        self.position = match.end()
        if self.peek() and self.peek() in "0123456789":
            self.fail()
        return int(match.group())

    def string(self, may_be_empty=True):
        self.skip_spaces()
        self.take('"')
        chars = []
        while True:
            start = self.position
            char = self.take()
            if char == '"':
                if not chars and not may_be_empty:
                    self.fail(start)
                return "".join(chars)
            if char == "\\":
                char = ESCAPES[self.take('n\\"')]
            chars.append(char)

    def motion(self, name, count):
        """The rest of a motion whose letter has been read."""
        argument = None
        if name in "ft":
            argument = self.take()
        elif name in "/?":
            argument = self.string(may_be_empty=False)
        elif name == "`":
            argument = self.letter()
        return Motion(name, count, argument)

    def target(self, operator):
        self.skip_spaces()
        count = self.count()
        self.skip_spaces()
        if count is not None:
            name = self.take(COUNTED_MOTIONS + operator)
            if name == operator:
                return Target("lines", count=count)
            return Target("motion", self.motion(name, count))
        name = self.take(COUNTED_MOTIONS + PLAIN_MOTIONS + operator + "ia")
        if name == operator:
            return Target("lines")
        if name not in "ia":
            return Target("motion", self.motion(name, None))
        self.skip_spaces()
        kind = self.take('w([{"')
        around = name == "a"
        if kind == "w":
            return Target("word", around=around)
        if kind == '"':
            return Target("quote", around=around)
        return Target("pair", around=around, bracket=kind)

    def key(self):
        self.skip_spaces()
        column = self.position + 1
        register = ""
        if self.peek() == "&":
            self.position += 1
            register = self.letter()
            self.skip_spaces()
        count = self.count()
        self.skip_spaces()
        if register:
            name = self.take("pP" if count is not None else REGISTER_KEYS)
        elif count is not None:
            name = self.take(COUNTED_KEYS)
        else:
            name = self.take(COUNTED_KEYS + PLAIN_MOTIONS + OPERATORS + "im")
        key = Key(name, column, register, count)
        if name in OPERATORS:
            key.target = self.target(name)
            if name == "c":
                key.string = self.string()
        elif name == "i":
            key.string = self.string()
        elif name in "m@":
            key.letter = self.letter()
        elif name not in "pP.":
            key.name = "move"
            key.motion = self.motion(name, count)
        return key

    def keys(self):
        keys = [self.key()]
        while not self.at_end():
            keys.append(self.key())
        return keys


# --- text helpers ------------------------------------------------------------

def line_start(text, position):
    return text.rfind("\n", 0, position) + 1


def line_end(text, position):
    end = text.find("\n", position)
    return len(text) if end < 0 else end


def line_index(text, position):
    """Number of the line of a place, counted from 0."""
    return text.count("\n", 0, position)


def line_count(text):
    return text.count("\n") + 1


def start_of_line(text, index):
    position = 0
    for _ in range(index):
        position = text.index("\n", position) + 1
    return position


def matches_before(pattern, text, position):
    """Matches that start left of the position, the nearest first.

    The text is searched backwards in chunks of growing size.
    """
    end = position
    size = 64
    while end > 0:
        begin = max(0, end - size)
        found = []
        for match in pattern.finditer(text, begin):
            if match.start() >= end:
                break
            found.append(match)
        yield from reversed(found)
        end = begin
        size *= 2


def encode(string):
    escaped = string.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + escaped.replace("\n", "\\n") + '"'


# --- the editor --------------------------------------------------------------

class Editor:
    def __init__(self):
        self.registers = {}  # name -> (whole lines?, string)
        self.macros = {}
        self.last_search = None  # (direction, string)
        self.last_change = None
        self.load([""])

    def load(self, lines):
        self.text = "\n".join(lines)
        self.cursor = 0
        self.marks = {}
        self.undo_stack = []
        self.redo_stack = []

    # Changing the text

    def apply_edits(self, edits):
        """Replace the ranges (start, end) by new strings; marks follow.

        The edits are ascending and do not overlap.
        """
        pieces = []
        done = 0
        for start, end, new in edits:
            pieces.append(self.text[done:start])
            pieces.append(new)
            done = end
        pieces.append(self.text[done:])
        self.marks = {name: self._moved(place, edits)
                      for name, place in self.marks.items()}
        self.text = "".join(pieces)

    @staticmethod
    def _moved(place, edits):
        """Where a mark goes: each edit deletes and then inserts."""
        shift = 0
        for start, end, new in edits:
            if place <= start:
                break
            if place <= end:
                return start + shift
            shift += len(new) - (end - start)
        return place + shift

    def delete(self, start, end):
        self.apply_edits([(start, end, "")])

    def insert(self, position, string):
        self.apply_edits([(position, position, string)])

    # Motions

    def move(self, motion):
        """The place where a motion ends."""
        text, cursor = self.text, self.cursor
        name, count = motion.name, motion.count or 1
        if name in "hl":
            place = cursor + (count if name == "l" else -count)
            if not 0 <= place <= len(text):
                raise KeyFailure("cannot move")
            return place
        if name in "jk":
            return self._vertical(count if name == "j" else -count)
        if name in "wbe":
            for _ in range(count):
                cursor = self._word_motion(name, cursor)
            return cursor
        if name == "0":
            return line_start(text, cursor)
        if name == "$":
            return line_end(text, cursor)
        if name == "^":
            start, end = line_start(text, cursor), line_end(text, cursor)
            line = text[start:end]
            return start + len(line) - len(line.lstrip(" "))
        if name == "g":
            return 0
        if name == "G":
            if motion.count is None:
                return line_start(text, len(text))
            if motion.count > line_count(text):
                raise KeyFailure("cannot move")
            return start_of_line(text, motion.count - 1)
        if name in "ft":
            return self._find_in_line(name, motion.argument, count)
        if name in "/?":
            self.last_search = (name, motion.argument)
            return self._search(name, motion.argument, count)
        if name == "n":
            if self.last_search is None:
                raise KeyFailure("nothing to repeat")
            return self._search(*self.last_search, count)
        if motion.argument not in self.marks:
            raise KeyFailure(f"no mark {motion.argument}")
        return self.marks[motion.argument]

    def _vertical(self, offset):
        text = self.text
        index = line_index(text, self.cursor)
        if not 0 <= index + offset < line_count(text):
            raise KeyFailure("cannot move")
        column = self.cursor - line_start(text, self.cursor)
        start = start_of_line(text, index + offset)
        return min(start + column, line_end(text, start))

    def _word_motion(self, name, cursor):
        if name == "w":
            match = WORD_START.search(self.text, cursor + 1) \
                if cursor < len(self.text) else None
            place = match.start() if match else None
        elif name == "e":
            match = WORD_END.search(self.text, cursor)
            place = match.end() if match else None
        else:
            match = next(matches_before(WORD_START, self.text, cursor), None)
            place = match.start() if match else None
        if place is None:
            raise KeyFailure("cannot move")
        return place

    def _find_in_line(self, name, char, count):
        end = line_end(self.text, self.cursor)
        index = self.cursor if name == "f" else self.cursor - 1
        for _ in range(count):
            index = self.text.find(char, index + 1, end)
            if index < 0:
                raise KeyFailure("not found")
        return index if name == "f" else index + 1

    def _search(self, direction, string, count):
        place = self.cursor
        for _ in range(count):
            if direction == "/":
                place = self.text.find(string, place + 1) \
                    if place < len(self.text) else -1
            elif place > 0:
                place = self.text.rfind(string, 0, place - 1 + len(string))
            else:
                place = -1
            if place < 0:
                raise KeyFailure("not found")
        return place

    # Targets: each gives (whole lines?, start, end).  For whole lines the
    # range runs from the start of the first one to the end of the last one.

    def resolve(self, target):
        if target.kind == "motion":
            return self._motion_target(target.motion)
        if target.kind == "lines":
            first = line_index(self.text, self.cursor)
            if first + target.count > line_count(self.text):
                raise KeyFailure("not enough lines")
            start = line_start(self.text, self.cursor)
            end = start
            for _ in range(target.count - 1):
                end = line_end(self.text, end) + 1
            return True, start, line_end(self.text, end)
        finder = getattr(self, f"_{target.kind}_target")
        start, end = finder(target)
        return False, start, end

    def _motion_target(self, motion):
        place = self.move(motion)
        low, high = sorted((self.cursor, place))
        if motion.name in LINE_MOTIONS:
            return (True, line_start(self.text, low),
                    line_end(self.text, high))
        return False, low, high

    def _is_word(self, index):
        return (0 <= index < len(self.text)
                and WORD_CHAR.match(self.text, index) is not None)

    def _word_target(self, target):
        start = end = self.cursor
        if not (self._is_word(start) or self._is_word(start - 1)):
            raise KeyFailure("no word here")
        while self._is_word(start - 1):
            start -= 1
        while self._is_word(end):
            end += 1
        if target.around:
            while self.text[end:end + 1] == " ":
                end += 1
        return start, end

    def _pair_target(self, target):
        opening, closing = target.bracket, BRACKETS[target.bracket]
        pattern = re.compile(f"[{re.escape(opening + closing)}]")

        def unmatched(matches, wanted):
            depth = 0
            for match in matches:
                if match.group() != wanted:
                    depth += 1
                elif depth:
                    depth -= 1
                else:
                    return match.start()
            raise KeyFailure("no brackets here")

        start = unmatched(
            matches_before(pattern, self.text, self.cursor), opening)
        end = unmatched(pattern.finditer(self.text, self.cursor), closing)
        if target.around:
            return start, end + 1
        return start + 1, end

    def _quote_target(self, target):
        offset = line_start(self.text, self.cursor)
        line = self.text[offset:line_end(self.text, self.cursor)]
        quotes = [offset + i for i, char in enumerate(line) if char == '"']
        for first, second in zip(quotes[::2], quotes[1::2]):
            if first < self.cursor <= second:
                if target.around:
                    return first, second + 1
                return first + 1, second
        raise KeyFailure("no quotes here")

    # Keys

    def perform(self, key):
        """Carry out a single key other than "." and "@"."""
        if key.name == "move":
            self.cursor = self.move(key.motion)
        elif key.name == "m":
            self.marks[key.letter] = self.cursor
        elif key.name == "i":
            self.insert(self.cursor, key.string)
            self.cursor += len(key.string)
        elif key.name in "pP":
            self._put(key)
        else:
            lines, start, end = self.resolve(key.target)
            if key.name in "dyc":
                self._cut_or_copy(key, lines, start, end)
            elif key.name in "UL":
                change = str.upper if key.name == "U" else str.lower
                self.text = (self.text[:start] + change(self.text[start:end])
                             + self.text[end:])
                self.cursor = start
            else:
                self._shift(key.name, start, end)
        if key.name in CHANGES:
            self.last_change = key

    def _cut_or_copy(self, key, lines, start, end):
        self.registers[key.register] = (lines, self.text[start:end])
        if key.name == "y":
            self.cursor = start
        elif key.name == "c":
            self.apply_edits([(start, end, key.string)])
            self.cursor = start + len(key.string)
        elif not lines:
            self.delete(start, end)
            self.cursor = start
        elif end < len(self.text):
            self.delete(start, end + 1)
            self.cursor = start
        else:
            # No line follows: take the line end before the first line.
            self.delete(max(start - 1, 0), end)
            self.cursor = line_start(self.text, len(self.text))

    def _shift(self, direction, start, end):
        first = line_start(self.text, start)
        last = line_end(self.text, end)
        edits = []
        offset = first
        for line in self.text[first:last].split("\n"):
            if direction == ">" and line:
                edits.append((offset, offset, "  "))
            elif direction == "<":
                spaces = min(2, len(line) - len(line.lstrip(" ")))
                if spaces:
                    edits.append((offset, offset + spaces, ""))
            offset += len(line) + 1
        self.apply_edits(edits)
        self.cursor = first

    def _put(self, key):
        if key.register not in self.registers:
            raise KeyFailure(f"register {key.register or '&'} is not set")
        lines, string = self.registers[key.register]
        count = key.count or 1
        added = count * (len(string) + lines)
        if len(self.text) + added > MAX_TEXT:
            raise KeyFailure("text too long")
        if not lines:
            position = self.cursor
            self.insert(position, string * count)
            self.cursor = position + (added if key.name == "p" else 0)
            return
        block = "\n".join([string] * count)
        if key.name == "p":
            position = line_end(self.text, self.cursor)
            self.insert(position, "\n" + block)
            self.cursor = position + 1
        else:
            position = line_start(self.text, self.cursor)
            self.insert(position, block + "\n")
            self.cursor = position

    # Whole lines of keys

    def run_keys(self, keys):
        """Carry out a line of keys; on failure nothing at all changes."""
        before = self._snapshot()
        saved = (dict(self.registers), self.last_search, self.last_change)
        self.steps = 0
        self.running = set()
        for key in keys:
            try:
                self._run(key)
            except KeyFailure as failure:
                self.text, self.cursor, self.marks = before
                self.registers, self.last_search, self.last_change = saved
                raise CommandError(f"column {key.column}: {failure}") from None
        self._remember(before)

    def _run(self, key):
        if key.name == "@":
            self._run_macro(key)
        elif key.name == ".":
            if self.last_change is None:
                raise KeyFailure("nothing to repeat")
            change = self.last_change
            for _ in range(key.count or 1):
                self._step(change)
        else:
            self._step(key)

    def _step(self, key):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise KeyFailure("too many steps")
        self.perform(key)
        if len(self.text) > MAX_TEXT:
            raise KeyFailure("text too long")

    def _run_macro(self, key):
        name = key.letter
        if name in self.running:
            raise KeyFailure(f"macro {name} is running")
        if name not in self.macros:
            raise KeyFailure(f"no macro {name}")
        self.running.add(name)
        for _ in range(key.count or 1):
            for inner in self.macros[name]:
                self._run(inner)
        self.running.remove(name)

    def replace(self, old, new):
        starts = []
        place = self.text.find(old)
        while place >= 0:
            starts.append(place)
            place = self.text.find(old, place + len(old))
        if not starts:
            raise CommandError("not found")
        if len(self.text) + len(starts) * (len(new) - len(old)) > MAX_TEXT:
            raise CommandError("text too long")
        before = self._snapshot()
        edits = [(start, start + len(old), new) for start in starts]
        self.cursor = self._moved(self.cursor, edits)
        self.apply_edits(edits)
        self._remember(before)
        return len(starts)

    # History

    def _snapshot(self):
        return self.text, self.cursor, dict(self.marks)

    def _restore(self, snapshot):
        self.text, self.cursor, marks = snapshot
        self.marks = dict(marks)

    def _remember(self, before):
        if self.text != before[0]:
            self.undo_stack.append((before, self._snapshot()))
            self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            raise CommandError("nothing to undo")
        entry = self.undo_stack.pop()
        self.redo_stack.append(entry)
        self._restore(entry[0])

    def redo(self):
        if not self.redo_stack:
            raise CommandError("nothing to redo")
        entry = self.redo_stack.pop()
        self.undo_stack.append(entry)
        self._restore(entry[1])

    # Output

    def show(self, first=1, last=None):
        lines = self.text.split("\n")
        if last is None:
            last = len(lines)
        return [f'{number} "{lines[number - 1]}"'
                for number in range(first, last + 1)]

    def state(self):
        start = line_start(self.text, self.cursor)
        output = [f"cursor {line_index(self.text, self.cursor) + 1},"
                  f"{self.cursor - start + 1} of {line_count(self.text)} lines"]
        for name in sorted(self.registers):
            lines, string = self.registers[name]
            kind = "lines" if lines else "chars"
            output.append(f"register {name or '&'}: {kind} {encode(string)}")
        for name, place in sorted(self.marks.items()):
            column = place - line_start(self.text, place) + 1
            output.append(f"mark {name}: "
                          f"{line_index(self.text, place) + 1},{column}")
        return output


# --- commands ----------------------------------------------------------------

def is_ignored(line):
    stripped = line.strip(" ")
    return not stripped or stripped.startswith("#")


def read_block(numbered_lines):
    """Consume a block up to "end": (terminated?, [(number, line)])."""
    block = []
    for number, line in numbered_lines:
        if is_ignored(line):
            continue
        line = line.strip(" ")
        if line == "end":
            return True, block
        block.append((number, line))
    return False, block


def number_field(field):
    """A field of digits, as a value capped far above any line number."""
    if not re.fullmatch("[0-9]+", field):
        raise CommandError(f"bad field {field}")
    digits = field.lstrip("0") or "0"
    return int(digits) if len(digits) < 10 else 10 ** 10


class Interpreter:
    def __init__(self):
        self.editor = Editor()

    def execute(self, line, number, following):
        """Run one command and return the lines to print."""
        match = re.search("[^ ]+", line)
        command = match.group()
        fields = line[match.end():].split()
        if command == "text":
            return self._text(fields, number, following)
        if command in ("keys", "macro", "replace"):
            return self._typed(command, Scanner(line, match.end()))
        if command in ("undo", "redo", "state"):
            if fields:
                raise CommandError("wrong number of fields")
            return getattr(self.editor, command)() or []
        if command == "show":
            return self._show(fields)
        raise CommandError(f"unknown command {command}")

    def _typed(self, command, scanner):
        if command == "keys":
            self.editor.run_keys(scanner.keys())
        elif command == "macro":
            name = scanner.letter()
            self.editor.macros[name] = scanner.keys()
        else:
            old = scanner.string(may_be_empty=False)
            new = scanner.string()
            if not scanner.at_end():
                scanner.fail()
            return [f"{self.editor.replace(old, new)} replaced"]
        return []

    def _text(self, fields, number, following):
        terminated, block = read_block(following)
        if fields:
            raise CommandError("wrong number of fields")
        if not terminated:
            raise CommandError("missing end")
        lines = []
        for block_number, line in block:
            if len(line) < 2 or line[0] != '"' or line[-1] != '"':
                raise CommandError("malformed line", block_number)
            lines.append(line[1:-1])
        self.editor.load(lines or [""])
        return []

    def _show(self, fields):
        if not fields:
            return self.editor.show()
        if len(fields) != 2:
            raise CommandError("wrong number of fields")
        first, last = map(number_field, fields)
        if first == 0 or first > last or last > line_count(self.editor.text):
            raise CommandError("no such lines")
        return self.editor.show(first, last)


def main():
    interpreter = Interpreter()
    source = sys.stdin.read().split("\n")
    if source[-1] == "":
        source.pop()
    numbered = enumerate((line.rstrip("\r") for line in source), 1)
    for number, line in numbered:
        if is_ignored(line):
            continue
        try:
            for output in interpreter.execute(line, number, numbered):
                print(output)
        except CommandError as error:
            print(f"line {error.line or number}: {error}")


if __name__ == "__main__":
    main()
