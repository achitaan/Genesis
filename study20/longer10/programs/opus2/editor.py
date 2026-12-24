"""Carry out keystrokes on a text, like an editor for the terminal."""

import copy
import re
import sys
from collections import namedtuple
from itertools import islice

MAX_STEPS = 5000
MAX_LENGTH = 200000
MAX_COUNT_DIGITS = 3
COMMON_REGISTER = "&"


class CommandError(Exception):
    """A command that fails; the message is shown with a line number.

    That is the current line, unless the error names another one.
    """

    def __init__(self, message, line_number=None):
        super().__init__(message)
        self.line_number = line_number


class KeyFailure(Exception):
    """A key that cannot be carried out."""


# --------------------------------------------------------------------------
# Reading keys
#
# A Key has the letter of its command and the parts that were typed for it;
# parts that it does not have, or that were left out, are None. "argument" is
# a STRING, or the letter of a mark or macro. A plain motion is a Key with the
# command MOVE and the motion as its target.

Key = namedtuple("Key", "command column register count target argument")
Motion = namedtuple("Motion", "command count argument")
LineCount = namedtuple("LineCount", "count")
TextObject = namedtuple("TextObject", "around kind")

MOVE = "move"
COUNTED_MOTIONS = "hljkwbeGft/?n"
PLAIN_MOTIONS = "0$^g`"
LINE_MOTIONS = "jkgG"
TARGET_COMMANDS = "dycUL><"
REGISTER_COMMANDS = "dycpP"
CHANGE_COMMANDS = "dcUL><ipP"
OBJECT_KINDS = 'w([{"'
CLOSING_BRACKETS = {"(": ")", "[": "]", "{": "}"}
ESCAPES = {"n": "\n", "\\": "\\", '"': '"'}
LETTERS = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"


class LineParser:
    """Reads the parts of a command line, one character after the other.

    Every method stops with a syntax error at the first character that
    cannot continue a valid line.
    """

    def __init__(self, line, position):
        self.line = line.rstrip(" ")
        self.position = position

    def fail(self):
        column = min(self.position, len(self.line)) + 1
        raise CommandError(f"column {column}: syntax error")

    def skip_spaces(self):
        while self.line.startswith(" ", self.position):
            self.position += 1

    def at_end(self):
        self.skip_spaces()
        return self.position >= len(self.line)

    def peek(self):
        """The next character that is no space, or "" at the end."""
        self.skip_spaces()
        return self.line[self.position:self.position + 1]

    def any_character(self):
        """Take the very next character, even if it is a space."""
        if self.position >= len(self.line):
            self.fail()
        self.position += 1
        return self.line[self.position - 1]

    def one_of(self, characters):
        character = self.peek()
        if not character or character not in characters:
            self.fail()
        self.position += 1
        return character

    def expect_end(self):
        if not self.at_end():
            self.fail()

    def string(self, allow_empty=True):
        self.one_of('"')
        characters = []
        while (character := self.any_character()) != '"':
            if character == "\\":
                character = ESCAPES.get(self.any_character())
                if character is None:
                    self.position -= 1
                    self.fail()
            characters.append(character)
        if not characters and not allow_empty:
            self.position -= 1
            self.fail()
        return "".join(characters)

    def count(self):
        """Read a COUNT, or return None if there is none."""
        character = self.peek()
        if not character or character not in DIGITS[1:]:
            return None
        start = self.position
        while (self.position - start < MAX_COUNT_DIGITS
               and self.line[self.position:self.position + 1].isdigit()):
            self.position += 1
        return int(self.line[start:self.position])

    def keys(self):
        """Read keys up to the end of the line."""
        keys = [self.key()]
        while not self.at_end():
            keys.append(self.key())
        return keys

    def key(self):
        self.skip_spaces()
        column = self.position + 1
        register = count = target = argument = None

        if self.peek() == "&":
            self.one_of("&")
            register = self.one_of(LETTERS)
            count = self.count()
            allowed = REGISTER_COMMANDS if count is None else "pP"
        else:
            count = self.count()
            allowed = COUNTED_MOTIONS + "pP.@"
            if count is None:
                allowed += PLAIN_MOTIONS + TARGET_COMMANDS + "im"
        command = self.one_of(allowed)

        if command in COUNTED_MOTIONS + PLAIN_MOTIONS:
            target = self.motion_after(command, count)
            return Key(MOVE, column, None, None, target, None)
        if command in TARGET_COMMANDS:
            target = self.target(command)
        if command in "ci":
            argument = self.string()
        elif command in "m@":
            argument = self.one_of(LETTERS)
        return Key(command, column, register, count, target, argument)

    def motion_after(self, command, count):
        """Read what follows the letter of a motion."""
        argument = None
        if command in "ft":
            argument = self.any_character()
        elif command in "/?":
            argument = self.string(allow_empty=False)
        elif command == "`":
            argument = self.one_of(LETTERS)
        return Motion(command, count, argument)

    def target(self, key_command):
        count = self.count()
        allowed = COUNTED_MOTIONS + key_command
        if count is None:
            allowed += PLAIN_MOTIONS + "ia"
        command = self.one_of(allowed)
        if command == key_command:
            return LineCount(count or 1)
        if command in "ia":
            return TextObject(command == "a", self.one_of(OBJECT_KINDS))
        return self.motion_after(command, count)


# --------------------------------------------------------------------------
# The text and what belongs to it

WORD_START = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z0-9_]")
WORD_END = re.compile(r"[A-Za-z0-9_](?![A-Za-z0-9_])")
WORD_BEFORE = re.compile(r"[^A-Za-z0-9_]*[A-Za-z0-9_]+")
WORD_PART = re.compile(r"[A-Za-z0-9_]*")
SPACES = re.compile(" *")


class Buffer:
    """A text with a cursor and marks.

    Places are numbers from 0, the start, to the length of the text.
    """

    def __init__(self, text=""):
        self.text = text
        self.cursor = 0
        self.marks = {}

    def copy(self):
        result = copy.copy(self)
        result.marks = dict(self.marks)
        return result

    # Lines

    def line_start(self, place):
        return self.text.rfind("\n", 0, place) + 1

    def line_end(self, place):
        end = self.text.find("\n", place)
        return len(self.text) if end < 0 else end

    def line_and_column(self, place):
        return (self.text.count("\n", 0, place) + 1,
                place - self.line_start(place) + 1)

    def lines_down(self, place, count):
        """Start of the line that many lines further down, or None."""
        start = self.line_start(place)
        for _ in range(count):
            start = self.text.find("\n", start) + 1
            if start == 0:
                return None
        return start

    def lines_up(self, place, count):
        """Start of the line that many lines further up, or None."""
        start = self.line_start(place)
        for _ in range(count):
            if start == 0:
                return None
            start = self.line_start(start - 1)
        return start

    # Changes. The cursor is left to the caller, the marks are kept right.

    def move_marks(self, function):
        self.marks = {name: function(place)
                      for name, place in self.marks.items()}

    def delete(self, start, end):
        self.text = self.text[:start] + self.text[end:]
        self.move_marks(lambda place: place if place <= start
                        else max(start, place - (end - start)))

    def insert(self, place, string):
        self.text = self.text[:place] + string + self.text[place:]
        self.move_marks(lambda mark: mark + len(string) if mark > place
                        else mark)

    def replace_all(self, old, new):
        """Replace all occurrences; the cursor moves like a mark."""
        starts = []
        start = self.text.find(old)
        while start >= 0:
            starts.append(start)
            start = self.text.find(old, start + len(old))

        def moved(place):
            shift = 0
            for start in starts:
                if place <= start:
                    break
                if place <= start + len(old):
                    return start + shift
                shift += len(new) - len(old)
            return place + shift

        self.text = self.text.replace(old, new)
        self.cursor = moved(self.cursor)
        self.move_marks(moved)

    def shift_lines(self, start, end, to_right):
        """Shift all lines that lie in the range, which is whole lines."""
        old_lines = self.text[start:end].split("\n")
        if to_right:
            new_lines = ["  " + line if line else line for line in old_lines]
        else:
            new_lines = [line[2:] if line.startswith("  ")
                         else line.removeprefix(" ") for line in old_lines]

        def moved(place):
            if place <= start:
                return place
            if place > end:
                return place + len(new_text) - (end - start)
            row = self.text.count("\n", start, place)
            column = place - self.line_start(place)
            if column:
                growth = len(new_lines[row]) - len(old_lines[row])
                column = max(0, column + growth)
            return (start + sum(len(line) + 1 for line in new_lines[:row])
                    + column)

        new_text = "\n".join(new_lines)
        marks = {name: moved(place) for name, place in self.marks.items()}
        self.text = self.text[:start] + new_text + self.text[end:]
        self.marks = marks


def quote(string):
    """Write a string the way it is typed in a command."""
    escaped = (string.replace("\\", "\\\\").replace("\n", "\\n")
               .replace('"', '\\"'))
    return f'"{escaped}"'


# --------------------------------------------------------------------------
# Where motions end


class Navigator:
    """Finds the ends of motions and text objects in a buffer."""

    def __init__(self, buffer):
        self.buffer = buffer
        self.text = buffer.text
        self.cursor = buffer.cursor
        self.simple_motions = {
            "h": self.left, "l": self.right, "j": self.down, "k": self.up,
            "w": self.next_word, "b": self.previous_word, "e": self.word_end,
            "g": lambda count: 0,
            "0": lambda count: buffer.line_start(self.cursor),
            "$": lambda count: buffer.line_end(self.cursor),
            "^": self.first_non_space,
        }

    def motion_end(self, motion):
        """The place where a motion ends; it must not be the motion n."""
        command, count, argument = motion
        if command == "G":
            return self.go_to_line(count)
        if command == "`":
            if argument not in self.buffer.marks:
                raise KeyFailure(f"no mark {argument}")
            return self.buffer.marks[argument]
        count = count or 1
        if command in "ft":
            return self.find_character(command, argument, count)
        if command == "/":
            return self.search_right(argument, count)
        if command == "?":
            return self.search_left(argument, count)
        return self.simple_motions[command](count)

    def left(self, count):
        if self.cursor < count:
            raise KeyFailure("cannot move")
        return self.cursor - count

    def right(self, count):
        if self.cursor + count > len(self.text):
            raise KeyFailure("cannot move")
        return self.cursor + count

    def down(self, count):
        return self.same_column(self.buffer.lines_down(self.cursor, count))

    def up(self, count):
        return self.same_column(self.buffer.lines_up(self.cursor, count))

    def same_column(self, line_start):
        if line_start is None:
            raise KeyFailure("cannot move")
        offset = self.cursor - self.buffer.line_start(self.cursor)
        return min(line_start + offset, self.buffer.line_end(line_start))

    def next_word(self, count):
        place = self.cursor
        for _ in range(count):
            match = WORD_START.search(self.text, place + 1)
            if not match:
                raise KeyFailure("cannot move")
            place = match.start()
        return place

    def word_end(self, count):
        place = self.cursor
        for _ in range(count):
            match = WORD_END.search(self.text, place)
            if not match:
                raise KeyFailure("cannot move")
            place = match.end()
        return place

    def previous_word(self, count):
        # In the reversed text this is a search for the ends of words.
        reversed_text = self.text[:self.cursor][::-1]
        place = 0
        for _ in range(count):
            match = WORD_BEFORE.match(reversed_text, place)
            if not match:
                raise KeyFailure("cannot move")
            place = match.end()
        return self.cursor - place

    def first_non_space(self, _count):
        start = self.buffer.line_start(self.cursor)
        return SPACES.match(self.text, start).end()

    def go_to_line(self, count):
        if count is None:
            return self.buffer.line_start(len(self.text))
        start = self.buffer.lines_down(0, count - 1)
        if start is None:
            raise KeyFailure("cannot move")
        return start

    def find_character(self, command, character, count):
        end = self.buffer.line_end(self.cursor)
        place = self.cursor if command == "f" else self.cursor - 1
        for _ in range(count):
            place = self.text.find(character, place + 1, end)
            if place < 0:
                raise KeyFailure("not found")
        return place if command == "f" else place + 1

    def search_right(self, string, count):
        place = self.cursor
        for _ in range(count):
            place = self.text.find(string, place + 1)
            if place < 0:
                raise KeyFailure("not found")
        return place

    def search_left(self, string, count):
        place = self.cursor
        for _ in range(count):
            # The occurrence must begin at place - 1 or further left.
            place = self.text.rfind(string, 0, place - 1 + len(string))
            if place < 0:
                raise KeyFailure("not found")
        return place

    # Text objects: each method returns a start and an end.

    def text_object(self, target):
        if target.kind == "w":
            return self.word_object(target.around)
        if target.kind == '"':
            return self.quote_object(target.around)
        return self.bracket_object(target.kind, target.around)

    def word_object(self, around):
        end = WORD_PART.match(self.text, self.cursor).end()
        line_start = self.buffer.line_start(self.cursor)
        before = self.text[line_start:self.cursor][::-1]
        start = self.cursor - WORD_PART.match(before).end()
        if start == end:
            raise KeyFailure("no word here")
        if around:
            end = SPACES.match(self.text, end).end()
        return start, end

    def quote_object(self, around):
        start = self.buffer.line_start(self.cursor)
        end = self.buffer.line_end(self.cursor)
        while True:
            first = self.text.find('"', start, end)
            second = self.text.find('"', first + 1, end)
            if first < 0 or second < 0 or self.cursor <= first:
                raise KeyFailure("no quotes here")
            if self.cursor <= second:
                break
            start = second + 1
        return (first, second + 1) if around else (first + 1, second)

    def bracket_object(self, opening, around):
        closing = CLOSING_BRACKETS[opening]
        before = self.text[:self.cursor][::-1]
        to_opening = lone_bracket(before, opening, closing)
        to_closing = lone_bracket(self.text[self.cursor:], closing, opening)
        if to_opening is None or to_closing is None:
            raise KeyFailure("no brackets here")
        start = self.cursor - to_opening
        end = self.cursor + to_closing
        return (start - 1, end + 1) if around else (start, end)


def lone_bracket(text, wanted, partner):
    """Position of the first wanted bracket without a partner before it."""
    depth = 0
    for match in re.finditer(f"[\\{wanted}\\{partner}]", text):
        if match.group() == partner:
            depth += 1
        elif depth:
            depth -= 1
        else:
            return match.start()
    return None


# --------------------------------------------------------------------------
# Carrying out keys

# What a register holds; for lines, without the line end behind the last one.
Content = namedtuple("Content", "is_lines text")

# The part of a text that a key works on. For whole lines, it goes from the
# start of the first one to the end of the last one, without its line end.
Range = namedtuple("Range", "start end is_lines")


class Session:
    """Everything that the keys of a line can change."""

    def __init__(self):
        self.buffer = Buffer()
        self.registers = {}
        self.last_search = None  # the Motion / or ? that n repeats
        self.last_change = None  # the Key that . repeats

    def copy(self):
        result = copy.copy(self)
        result.buffer = self.buffer.copy()
        result.registers = dict(self.registers)
        return result


class KeyRunner:
    """Carries out the keys of one line on a session."""

    def __init__(self, session, macros):
        self.session = session
        self.buffer = session.buffer
        self.macros = macros
        self.running = set()
        self.steps = 0
        self.handlers = {
            MOVE: self.move, "d": self.delete, "y": self.copy,
            "c": self.change, "U": self.change_case, "L": self.change_case,
            ">": self.shift, "<": self.shift, "i": self.insert,
            "p": self.put, "P": self.put, "m": self.set_mark,
        }

    def run_line(self, keys):
        for key in keys:
            try:
                self.run(key)
            except KeyFailure as error:
                raise CommandError(f"column {key.column}: {error}") from None

    def run(self, key):
        if key.command == "@":
            self.run_macro(key.argument, key.count or 1)
        elif key.command == ".":
            if self.session.last_change is None:
                raise KeyFailure("nothing to repeat")
            for _ in range(key.count or 1):
                self.step(self.session.last_change)
        else:
            self.step(key)

    def run_macro(self, name, count):
        if name not in self.macros:
            raise KeyFailure(f"no macro {name}")
        if name in self.running:
            raise KeyFailure(f"macro {name} is running")
        self.running.add(name)
        for _ in range(count):
            for key in self.macros[name]:
                self.run(key)
        self.running.remove(name)

    def step(self, key):
        """Carry out a key that is neither . nor @."""
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise KeyFailure("too many steps")
        self.handlers[key.command](key)
        check_length(len(self.buffer.text), KeyFailure)
        if key.command in CHANGE_COMMANDS:
            self.session.last_change = key

    # Targets

    def motion_end(self, motion):
        """Where a motion ends; keeps in mind what n has to repeat."""
        if motion.command == "n":
            if self.session.last_search is None:
                raise KeyFailure("nothing to repeat")
            motion = self.session.last_search._replace(count=motion.count)
        place = Navigator(self.buffer).motion_end(motion)
        if motion.command in "/?":
            self.session.last_search = motion
        return place

    def find_range(self, target):
        buffer = self.buffer
        if isinstance(target, TextObject):
            return Range(*Navigator(buffer).text_object(target), False)
        if isinstance(target, LineCount):
            last = buffer.lines_down(buffer.cursor, target.count - 1)
            if last is None:
                raise KeyFailure("not enough lines")
            is_lines = True
        else:
            last = self.motion_end(target)
            is_lines = target.command in LINE_MOTIONS
        start, end = sorted((buffer.cursor, last))
        if is_lines:
            return self.whole_lines(start, end)
        return Range(start, end, False)

    def whole_lines(self, start, end):
        return Range(self.buffer.line_start(start), self.buffer.line_end(end),
                     True)

    def store(self, key, area):
        name = key.register or COMMON_REGISTER
        text = self.buffer.text[area.start:area.end]
        self.session.registers[name] = Content(area.is_lines, text)

    # Keys

    def move(self, key):
        self.buffer.cursor = self.motion_end(key.target)

    def set_mark(self, key):
        self.buffer.marks[key.argument] = self.buffer.cursor

    def delete(self, key):
        buffer = self.buffer
        area = self.find_range(key.target)
        self.store(key, area)
        start, end, is_lines = area
        if is_lines and end < len(buffer.text):
            end += 1
        elif is_lines and start > 0:
            start -= 1
        buffer.delete(start, end)
        buffer.cursor = buffer.line_start(start) if is_lines else start

    def copy(self, key):
        area = self.find_range(key.target)
        self.store(key, area)
        self.buffer.cursor = area.start

    def change(self, key):
        area = self.find_range(key.target)
        self.store(key, area)
        self.buffer.delete(area.start, area.end)
        self.buffer.cursor = area.start
        self.insert(key)

    def insert(self, key):
        self.buffer.insert(self.buffer.cursor, key.argument)
        self.buffer.cursor += len(key.argument)

    def change_case(self, key):
        buffer = self.buffer
        start, end, _ = self.find_range(key.target)
        part = buffer.text[start:end]
        part = part.upper() if key.command == "U" else part.lower()
        buffer.text = buffer.text[:start] + part + buffer.text[end:]
        buffer.cursor = start

    def shift(self, key):
        area = self.find_range(key.target)
        lines = self.whole_lines(area.start, area.end)
        self.buffer.shift_lines(lines.start, lines.end, key.command == ">")
        self.buffer.cursor = lines.start

    def put(self, key):
        name = key.register or COMMON_REGISTER
        content = self.session.registers.get(name)
        if content is None:
            raise KeyFailure(f"register {name} is not set")
        buffer = self.buffer
        count = key.count or 1
        unit = len(content.text) + content.is_lines
        # Checked beforehand, so that no giant text is ever built.
        check_length(len(buffer.text) + unit * count, KeyFailure)

        behind = key.command == "p"
        if not content.is_lines:
            string = content.text * count
            buffer.insert(buffer.cursor, string)
            if behind:
                buffer.cursor += len(string)
        elif behind:
            place = buffer.line_end(buffer.cursor)
            buffer.insert(place, ("\n" + content.text) * count)
            buffer.cursor = place + 1
        else:
            place = buffer.line_start(buffer.cursor)
            buffer.insert(place, (content.text + "\n") * count)
            buffer.cursor = place


def check_length(length, error_class):
    if length > MAX_LENGTH:
        raise error_class("text too long")


# --------------------------------------------------------------------------
# Commands


class Editor:
    def __init__(self):
        self.session = Session()
        self.macros = {}
        # Pairs of the buffers before and after a line that changed the text
        self.undo_steps = []
        self.redo_steps = []
        self.commands = {
            "keys": self.keys, "macro": self.macro, "replace": self.replace,
            "undo": self.undo, "redo": self.redo,
            "show": self.show, "state": self.state,
        }

    def execute(self, line):
        """Carry out any command but text; returns the lines to print."""
        word = line.split()[0]
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        parser = LineParser(line, line.index(word) + len(word))
        return self.commands[word](parser) or []

    def set_text(self, text):
        self.session.buffer = Buffer(text)
        self.undo_steps = []
        self.redo_steps = []

    def finish_change(self, session):
        """Take over the result of a line that was carried out."""
        before, after = self.session.buffer, session.buffer
        if before.text != after.text:
            self.undo_steps.append((before, after))
            self.redo_steps = []
        self.session = session

    def keys(self, parser):
        keys = parser.keys()
        session = self.session.copy()
        KeyRunner(session, self.macros).run_line(keys)
        self.finish_change(session)

    def macro(self, parser):
        name = parser.one_of(LETTERS)
        self.macros[name] = parser.keys()

    def replace(self, parser):
        old = parser.string(allow_empty=False)
        new = parser.string()
        parser.expect_end()
        text = self.session.buffer.text
        count = text.count(old)
        if count == 0:
            raise CommandError("not found")
        check_length(len(text) + count * (len(new) - len(old)), CommandError)
        session = self.session.copy()
        session.buffer.replace_all(old, new)
        self.finish_change(session)
        return [f"{count} replaced"]

    def undo(self, parser):
        read_fields(parser, 0)
        if not self.undo_steps:
            raise CommandError("nothing to undo")
        step = self.undo_steps.pop()
        self.redo_steps.append(step)
        self.session.buffer = step[0]

    def redo(self, parser):
        read_fields(parser, 0)
        if not self.redo_steps:
            raise CommandError("nothing to redo")
        step = self.redo_steps.pop()
        self.undo_steps.append(step)
        self.session.buffer = step[1]

    def show(self, parser):
        fields = read_fields(parser, 0, 2)
        lines = self.session.buffer.text.split("\n")
        first, last = 1, len(lines)
        if fields:
            for field in fields:
                if not re.fullmatch("[0-9]+", field):
                    raise CommandError(f"bad field {field}")
            first, last = map(int, fields)
            if not 1 <= first <= last <= len(lines):
                raise CommandError("no such lines")
        return [f'{number} "{line}"' for number, line
                in enumerate(islice(lines, first - 1, last), first)]

    def state(self, parser):
        read_fields(parser, 0)
        buffer = self.session.buffer
        line, column = buffer.line_and_column(buffer.cursor)
        line_count = buffer.text.count("\n") + 1
        output = [f"cursor {line},{column} of {line_count} lines"]
        # The sign of the common register sorts before all letters.
        for name, content in sorted(self.session.registers.items()):
            kind = "lines" if content.is_lines else "chars"
            output.append(f"register {name}: {kind} {quote(content.text)}")
        for name, place in sorted(buffer.marks.items()):
            line, column = buffer.line_and_column(place)
            output.append(f"mark {name}: {line},{column}")
        return output


def read_fields(parser, *allowed_counts):
    """The plain fields of a command, separated by spaces."""
    fields = parser.line[parser.position:].split()
    if len(fields) not in allowed_counts:
        raise CommandError("wrong number of fields")
    return fields


# --------------------------------------------------------------------------
# Input


def read_text_block(header, lines):
    """Read the block of the command text and return the new text.

    header is the line with the command itself. The lines are taken from the
    iterator up to the end of the block, also if there is an error.
    """
    block = []
    ended = False
    for number, line in lines:
        if line == "end":
            ended = True
            break
        block.append((number, line))

    if header != "text":
        raise CommandError("wrong number of fields")
    if not ended:
        raise CommandError("missing end")
    for number, line in block:
        if len(line) < 2 or not (line[0] == line[-1] == '"'):
            raise CommandError("malformed line", number)
    return "\n".join(line[1:-1] for _, line in block)


def main():
    sys.set_int_max_str_digits(0)  # numbers may be typed with many digits
    editor = Editor()
    # Leading spaces count for the columns in messages, but not in a block.
    numbered = [(number, line) for number, line
                in enumerate(sys.stdin.read().split("\n"), 1)
                if line.strip() and not line.lstrip().startswith("#")]
    lines = iter(numbered)
    for number, line in lines:
        try:
            if line.split()[0] == "text":
                stripped = ((n, text.strip(" ")) for n, text in lines)
                editor.set_text(read_text_block(line.strip(), stripped))
                output = []
            else:
                output = editor.execute(line)
        except CommandError as error:
            output = [f"line {error.line_number or number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
