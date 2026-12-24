"""Describe binary messages and turn values into bytes and back.

Reads `message ... end` blocks and `encode` / `decode` commands from standard
input.
"""

import re
import sys
from dataclasses import dataclass


class CommandError(Exception):
    """A command failed; the message is printed after the line number."""


class BlockError(Exception):
    """A message description is wrong at a particular line."""

    def __init__(self, line_number, message):
        super().__init__(message)
        self.line_number = line_number


# --- Descriptions -----------------------------------------------------------

RESERVED = frozenset("fixed align sum end text times when".split())
NAME_PATTERN = re.compile(r"[a-z][a-z0-9]*")
INTEGER_TYPE_PATTERN = re.compile(r"([us])([0-9]+)")
NUMBER_PATTERN = re.compile(r"[0-9]+")


def is_name(word):
    return bool(NAME_PATTERN.fullmatch(word)) and word not in RESERVED


def is_message_name(word):
    return is_name(word) and not INTEGER_TYPE_PATTERN.fullmatch(word)


def is_number(word):
    return bool(NUMBER_PATTERN.fullmatch(word))


@dataclass(frozen=True)
class IntType:
    signed: bool
    bits: int

    def __str__(self):
        return f"{'s' if self.signed else 'u'}{self.bits}"


@dataclass(frozen=True)
class TextType:
    length: object  # int, or the name of a counter


@dataclass(frozen=True)
class Field:
    name: str
    type: object  # IntType, TextType or Message
    count: object = None  # None, int, or the name of a counter
    condition: tuple = None  # None or (counter name, value)

    @property
    def is_counter(self):
        return (isinstance(self.type, IntType) and not self.type.signed
                and self.type.bits <= 16
                and self.count is None and self.condition is None)


@dataclass(frozen=True)
class Fixed:
    bits: int
    value: int


@dataclass(frozen=True)
class Align:
    pass


@dataclass(frozen=True)
class Sum:
    pass


@dataclass
class Message:
    name: str
    items: list


def split_field_line(words):
    """Split a field line into its parts, or return None if malformed.

    Returns (field name, type words, count word, (counter, number)).
    """
    if len(words) < 2 or not is_name(words[0]):
        return None
    name, type_word, rest = words[0], words[1], words[2:]
    if type_word == "text":
        if not rest or not (is_number(rest[0]) or is_name(rest[0])):
            return None
        type_words, rest = ["text", rest[0]], rest[1:]
    elif INTEGER_TYPE_PATTERN.fullmatch(type_word) or is_name(type_word):
        type_words = [type_word]
    else:
        return None
    count = condition = None
    if len(rest) >= 2 and rest[0] == "times":
        count, rest = rest[1], rest[2:]
        if not (is_number(count) or is_name(count)):
            return None
    if (len(rest) == 4 and rest[0] == "when" and is_name(rest[1])
            and rest[2] == "=" and is_number(rest[3])):
        condition, rest = (rest[1], int(rest[3])), []
    return None if rest else (name, type_words, count, condition)


class Registry:
    """All messages described so far."""

    def __init__(self):
        self.messages = {}

    def define(self, header, lines, terminated, header_number):
        """Add the message of a block; `lines` holds (number, words)."""
        if len(header) != 2 or not is_message_name(header[1]):
            raise BlockError(header_number, "bad header")
        name = header[1]
        if not terminated:
            raise BlockError(header_number, "missing end")
        if name in self.messages:
            raise BlockError(header_number, f"message {name} already exists")
        items, fields = [], {}
        for number, words in lines:
            try:
                item = self.parse_item(words, fields)
            except CommandError as error:
                raise BlockError(number, str(error)) from None
            items.append(item)
            if isinstance(item, Field):
                fields[item.name] = item
        if not items:
            raise BlockError(header_number, f"message {name} is empty")
        self.messages[name] = Message(name, items)

    def parse_item(self, words, fields):
        """Turn one item line into an item; `fields` are the earlier ones."""
        if words == ["align"]:
            return Align()
        if words == ["sum"]:
            return Sum()
        if words[0] == "fixed":
            return self.parse_fixed(words)
        parts = split_field_line(words)
        if parts is None:
            raise CommandError("malformed field")
        name, type_words, count, condition = parts
        if name in fields:
            raise CommandError(f"field {name} already exists")
        field_type = self.parse_type(type_words, fields)
        if count is not None:
            count = self.parse_amount(count, fields)
        if condition is not None:
            self.require_counter(condition[0], fields)
        return Field(name, field_type, count, condition)

    @staticmethod
    def parse_fixed(words):
        if len(words) != 3 or not all(map(is_number, words[1:])):
            raise CommandError("malformed field")
        bits, value = int(words[1]), int(words[2])
        if not 1 <= bits <= 32:
            raise CommandError("bad size")
        if value >> bits:
            raise CommandError(f"{value} does not fit in {bits} bits")
        return Fixed(bits, value)

    def parse_type(self, words, fields):
        if words[0] == "text":
            return TextType(self.parse_amount(words[1], fields))
        match = INTEGER_TYPE_PATTERN.fullmatch(words[0])
        if match:
            signed, bits = match.group(1) == "s", int(match.group(2))
            if not (2 if signed else 1) <= bits <= 32:
                raise CommandError("bad size")
            return IntType(signed, bits)
        if words[0] not in self.messages:
            raise CommandError(f"unknown message {words[0]}")
        return self.messages[words[0]]

    def parse_amount(self, word, fields):
        """A LENGTH or COUNT: a number from 1 to 999 or a counter."""
        if is_number(word):
            if not 1 <= int(word) <= 999:
                raise CommandError("bad size")
            return int(word)
        self.require_counter(word, fields)
        return word

    @staticmethod
    def require_counter(name, fields):
        if name not in fields or not fields[name].is_counter:
            raise CommandError(f"{name} is not a counter")


# --- Values -----------------------------------------------------------------

@dataclass
class MessageValue:
    pairs: list  # (field name, value) as typed


class ValueParser:
    """Parses a VALUE; numbers become int, texts str, lists list."""

    def __init__(self, line, start):
        self.line = line
        self.position = start

    def fail(self):
        # The line has no trailing spaces, so "too early" is len + 1.
        raise CommandError(f"column {self.position + 1}: syntax error")

    def skip_spaces(self):
        while self.line.startswith(" ", self.position):
            self.position += 1

    def accept(self, char):
        self.skip_spaces()
        if self.line.startswith(char, self.position):
            self.position += 1
            return True
        return False

    def token(self, pattern):
        match = pattern.match(self.line, self.position)
        if not match:
            self.fail()
        self.position = match.end()
        return match.group()

    def parse(self):
        value = self.value()
        self.skip_spaces()
        if self.position < len(self.line):
            self.fail()
        return value

    def value(self):
        if self.accept("-"):
            return -int(self.token(NUMBER_PATTERN))
        if self.accept('"'):
            end = self.line.find('"', self.position)
            if end < 0:
                self.position = len(self.line)
                self.fail()
            text = self.line[self.position:end]
            self.position = end + 1
            return text
        if self.accept("["):
            return self.sequence("]", self.value)
        if self.accept("{"):
            return MessageValue(self.sequence("}", self.pair))
        return int(self.token(NUMBER_PATTERN))

    def pair(self):
        self.skip_spaces()
        name = self.token(NAME_PATTERN)
        if not self.accept(":"):
            self.fail()
        return name, self.value()

    def sequence(self, closing, item):
        items = []
        if self.accept(closing):
            return items
        while True:
            items.append(item())
            if self.accept(closing):
                return items
            if not self.accept(","):
                self.fail()


# --- Encoding ---------------------------------------------------------------

def join_path(prefix, name):
    return f"{prefix}.{name}" if prefix else name


def path_error(path, message):
    return CommandError(f"{path}: {message}")


def bits_value(bits):
    value = 0
    for bit in bits:
        value = value << 1 | bit
    return value


def checksum(bits, start, end):
    """Sum modulo 256 of the groups of 8 bits in bits[start:end]."""
    return sum(bits_value(bits[i:i + 8]) for i in range(start, end, 8)) % 256


class Encoder:
    def __init__(self):
        self.bits = bytearray()  # one element (0 or 1) per bit

    def write(self, value, width):
        self.bits.extend(value >> shift & 1
                         for shift in range(width - 1, -1, -1))

    def align(self, start):
        self.bits.extend(bytes(-(len(self.bits) - start) % 8))

    def message(self, message, value, prefix):
        if not isinstance(value, MessageValue):
            raise path_error(prefix or message.name, "expected a message")
        known = {i.name for i in message.items if isinstance(i, Field)}
        given = {}
        for name, field_value in value.pairs:
            if name not in known:
                raise path_error(join_path(prefix, name), "unknown field")
            if name in given:
                raise path_error(join_path(prefix, name), "given twice")
            given[name] = field_value

        start = len(self.bits)
        for item in message.items:
            if isinstance(item, Fixed):
                self.write(item.value, item.bits)
            elif isinstance(item, Align):
                self.align(start)
            elif isinstance(item, Sum):
                self.align(start)
                self.write(checksum(self.bits, start, len(self.bits)), 8)
            else:
                self.field(item, given, join_path(prefix, item.name))

    def field(self, field, given, path):
        if field.condition:
            counter, wanted = field.condition
            # A counter is unconditional, so it has been encoded already.
            if given[counter] != wanted:
                if field.name in given:
                    raise path_error(path, "not allowed here")
                return
        if field.name not in given:
            raise path_error(path, "missing")
        value = given[field.name]
        if field.count is None:
            self.single(field.type, value, path, given)
            return
        if not isinstance(value, list):
            raise path_error(path, "expected a list")
        expected = given.get(field.count, field.count)
        if len(value) != expected:
            raise path_error(path,
                             f"length {len(value)}, expected {expected}")
        for index, element in enumerate(value):
            self.single(field.type, element, f"{path}[{index}]", given)

    def single(self, value_type, value, path, given):
        if isinstance(value_type, Message):
            self.message(value_type, value, path)
        elif isinstance(value_type, IntType):
            if not isinstance(value, int):
                raise path_error(path, "expected a number")
            half = 1 << (value_type.bits - 1)
            low, high = ((-half, half) if value_type.signed
                         else (0, 2 * half))
            if not low <= value < high:
                raise path_error(path,
                                 f"{value} does not fit in {value_type}")
            self.write(value % (2 * half), value_type.bits)
        else:
            self.text(value_type, value, path, given)

    def text(self, text_type, value, path, given):
        if not isinstance(value, str):
            raise path_error(path, "expected a text")
        length = text_type.length
        if isinstance(length, str):
            length = given[length]
            if len(value) != length:
                raise path_error(path,
                                 f"length {len(value)}, expected {length}")
        elif len(value) > length:
            raise path_error(path, f"length {len(value)}, at most {length}")
        for byte in value.encode("latin-1").ljust(length, b"\0"):
            self.write(byte, 8)

    def result(self):
        self.align(0)
        if not self.bits:
            return "no data"
        return " ".join(f"{bits_value(self.bits[i:i + 8]):02x}"
                        for i in range(0, len(self.bits), 8))


# --- Decoding ---------------------------------------------------------------

def format_text(data):
    return '"' + "".join(
        chr(b) if 32 <= b <= 126 and chr(b) not in '"\\' else f"\\x{b:02x}"
        for b in data) + '"'


class Decoder:
    def __init__(self, data):
        self.bits = bytearray(byte >> shift & 1
                              for byte in data for shift in range(7, -1, -1))
        self.position = 0
        self.lines = []

    def read(self, width, path):
        end = self.position + width
        if end > len(self.bits):
            raise path_error(path, "data ends too early")
        value = bits_value(self.bits[self.position:end])
        self.position = end
        return value

    def align(self, start, path):
        if self.read(-(self.position - start) % 8, path):
            raise path_error(path, "padding is not zero")

    def constant(self, width, expected, path):
        found = self.read(width, path)
        if found != expected:
            raise path_error(path, f"found {found}, expected {expected}")

    def report(self, offset, path, value):
        self.lines.append(f"  {offset} {path} = {value}")

    def message(self, message, prefix):
        start = self.position
        values = {}  # numbers read so far, for counters and conditions
        for item in message.items:
            if isinstance(item, Fixed):
                self.constant(item.bits, item.value,
                              join_path(prefix, "fixed"))
            elif isinstance(item, Align):
                self.align(start, join_path(prefix, "align"))
            elif isinstance(item, Sum):
                path = join_path(prefix, "sum")
                self.align(start, path)
                expected = checksum(self.bits, start, self.position)
                self.constant(8, expected, path)
            else:
                self.field(item, values, join_path(prefix, item.name))

    def field(self, field, values, path):
        if field.condition:
            counter, wanted = field.condition
            if values[counter] != wanted:
                return
        if field.count is None:
            values[field.name] = self.single(field.type, values, path)
            return
        count = values.get(field.count, field.count)
        if count == 0:
            self.report(self.position, path, "[]")
        for index in range(count):
            self.single(field.type, values, f"{path}[{index}]")

    def single(self, value_type, values, path):
        offset = self.position
        if isinstance(value_type, Message):
            self.message(value_type, path)
            return None
        if isinstance(value_type, IntType):
            value = self.read(value_type.bits, path)
            if value_type.signed and value >> (value_type.bits - 1):
                value -= 1 << value_type.bits
            self.report(offset, path, value)
            return value
        length = values.get(value_type.length, value_type.length)
        number = self.read(8 * length, path)
        data = number.to_bytes(length, "big")
        if isinstance(value_type.length, int):
            data = data.rstrip(b"\0")
        self.report(offset, path, format_text(data))
        return None

    def decode(self, message):
        self.message(message, "")
        left = len(self.bits) - self.position
        if left >= 8:
            raise CommandError(f"{left // 8} bytes left over")
        if any(self.bits[self.position:]):
            raise CommandError("bits set after the end")
        return [f"{message.name}: {self.position} bits"] + self.lines


# --- Commands ---------------------------------------------------------------

COMMAND_PATTERN = re.compile(r" *([^ ]+)(?: +([^ ]+))?")


def parse_bytes(text):
    digits = text.replace(" ", "")
    if len(digits) % 2 or not re.fullmatch(r"[0-9a-fA-F]*", digits):
        raise CommandError("malformed data")
    return bytes.fromhex(digits)


def run_command(registry, line):
    """Execute an encode or decode line and return the output lines."""
    match = COMMAND_PATTERN.match(line)
    command, name = match.group(1), match.group(2)
    if command not in ("encode", "decode"):
        raise CommandError(f"unknown command {command}")
    rest = line[match.end():]
    if name is None or (command == "encode" and not rest.strip()):
        raise CommandError("wrong number of fields")
    if name not in registry.messages:
        raise CommandError(f"unknown message {name}")
    message = registry.messages[name]
    if command == "decode":
        return Decoder(parse_bytes(rest)).decode(message)
    encoder = Encoder()
    encoder.message(message, ValueParser(line, match.end()).parse(), "")
    return [encoder.result()]


def relevant_lines(text):
    """Yield (number, line) for lines that are neither blank nor comments."""
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.rstrip()
        if line and not line.lstrip().startswith("#"):
            yield number, line


def main():
    sys.setrecursionlimit(20000)
    sys.set_int_max_str_digits(0)
    registry = Registry()
    lines = relevant_lines(sys.stdin.read())
    for number, line in lines:
        words = line.split()
        try:
            if words[0] == "message":
                block, terminated = [], False
                for item_number, item_line in lines:
                    if item_line.split() == ["end"]:
                        terminated = True
                        break
                    block.append((item_number, item_line.split()))
                registry.define(words, block, terminated, number)
            else:
                for output in run_command(registry, line):
                    print(output)
        except BlockError as error:
            print(f"line {error.line_number}: {error}")
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
