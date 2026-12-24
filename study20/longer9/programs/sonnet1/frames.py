#!/usr/bin/env python3
"""Describe binary messages and convert between values and bytes.

Layout of the program: message descriptions (parsing of `message` blocks),
the VALUE parser, the encoder, the decoder and the command loop.
"""

import re
import sys
from dataclasses import dataclass, field


class LineError(Exception):
    """An error message to be printed for an input line."""


RESERVED = frozenset(["fixed", "align", "sum", "end", "text", "times", "when"])
NAME = re.compile(r"[a-z][a-z0-9]*")
NUMBER = re.compile(r"[0-9]+")
INTEGER_TYPE = re.compile(r"([us])([0-9]+)")


def is_field_name(word):
    return bool(NAME.fullmatch(word)) and word not in RESERVED


def is_message_name(word):
    return is_field_name(word) and not INTEGER_TYPE.fullmatch(word)


# ------------------------------------------------------------ descriptions

@dataclass(frozen=True)
class IntType:
    signed: bool
    bits: int

    def __str__(self):
        return f"{'s' if self.signed else 'u'}{self.bits}"

    def limits(self):
        if self.signed:
            half = 1 << (self.bits - 1)
            return -half, half - 1
        return 0, (1 << self.bits) - 1


@dataclass(frozen=True)
class TextType:
    length: object          # an int, or the name of a counter


@dataclass
class Field:
    name: str
    type: object            # IntType, TextType or Message
    count: object = None    # None, an int or the name of a counter
    condition: tuple = None     # (counter, number)

    def is_counter(self):
        return (isinstance(self.type, IntType) and not self.type.signed
                and self.type.bits <= 16
                and self.count is None and self.condition is None)


@dataclass(frozen=True)
class Fixed:
    bits: int
    number: int


@dataclass(frozen=True)
class Align:
    pass


@dataclass(frozen=True)
class Sum:
    pass


@dataclass
class Message:
    name: str
    items: list = field(default_factory=list)

    def fields(self):
        return {i.name: i for i in self.items if isinstance(i, Field)}

    def is_void(self):
        """Whether the message can never hold any bit."""
        return all(
            isinstance(item, Align)
            or (isinstance(item, Field) and item.condition is None
                and isinstance(item.type, Message) and item.type.is_void()
                and not isinstance(item.count, str))
            for item in self.items)


@dataclass
class FieldSyntax:
    """The words of a field line, before their meaning is checked."""
    name: str
    type_word: str
    length: str = None
    count: str = None
    counter: str = None
    number: str = None


def is_size(word):
    return bool(NUMBER.fullmatch(word)) or is_field_name(word)


def split_field_line(words):
    """Recognise `FIELD TYPE [times COUNT] [when COUNTER = NUMBER]`."""
    if len(words) < 2 or not is_field_name(words[0]):
        return None
    result = FieldSyntax(words[0], words[1])
    rest = words[2:]
    if result.type_word == "text":
        if not rest or not is_size(rest[0]):
            return None
        result.length, rest = rest[0], rest[1:]
    elif not (INTEGER_TYPE.fullmatch(result.type_word)
              or is_message_name(result.type_word)):
        return None
    if len(rest) >= 2 and rest[0] == "times" and is_size(rest[1]):
        result.count, rest = rest[1], rest[2:]
    if (len(rest) == 4 and rest[0] == "when" and is_field_name(rest[1])
            and rest[2] == "=" and NUMBER.fullmatch(rest[3])):
        result.counter, result.number = rest[1], rest[3]
        rest = []
    return None if rest else result


class Catalogue:
    """All messages described so far."""

    def __init__(self):
        self.messages = {}

    def define(self, header_number, header, body, terminated):
        """Add the message of a block.

        `body` is a list of (line number, words).  Returns None, or the pair
        (line number, error message).
        """
        if len(header) != 2 or not is_message_name(header[1]):
            return header_number, "bad header"
        if not terminated:
            return header_number, "missing end"
        name = header[1]
        if name in self.messages:
            return header_number, f"message {name} already exists"
        message = Message(name)
        fields = {}
        for number, words in body:
            try:
                item = self._parse_item(words, fields)
            except LineError as error:
                return number, str(error)
            message.items.append(item)
            if isinstance(item, Field):
                fields[item.name] = item
        if not message.items:
            return header_number, f"message {name} is empty"
        self.messages[name] = message
        return None

    def _parse_item(self, words, fields):
        if words == ["align"]:
            return Align()
        if words == ["sum"]:
            return Sum()
        if words[0] == "fixed":
            return self._parse_fixed(words)
        syntax = split_field_line(words)
        if syntax is None:
            raise LineError("malformed field")
        if syntax.name in fields:
            raise LineError(f"field {syntax.name} already exists")

        # The checks below follow the order of the parts in the line.
        type_ = self._parse_type(syntax, fields)
        count = None
        if syntax.count is not None:
            count = self._parse_size(syntax.count, fields)
        condition = None
        if syntax.counter is not None:
            self._check_counter(syntax.counter, fields)
            condition = syntax.counter, int(syntax.number)
        return Field(syntax.name, type_, count, condition)

    def _parse_fixed(self, words):
        if len(words) != 3 or not all(NUMBER.fullmatch(w) for w in words[1:]):
            raise LineError("malformed field")
        bits, number = int(words[1]), int(words[2])
        if not 1 <= bits <= 32:
            raise LineError("bad size")
        if number >> bits:
            raise LineError(f"{number} does not fit in {bits} bits")
        return Fixed(bits, number)

    def _parse_type(self, syntax, fields):
        if syntax.type_word == "text":
            return TextType(self._parse_size(syntax.length, fields))
        integer = INTEGER_TYPE.fullmatch(syntax.type_word)
        if integer:
            signed, bits = integer[1] == "s", int(integer[2])
            if not (2 if signed else 1) <= bits <= 32:
                raise LineError("bad size")
            return IntType(signed, bits)
        if syntax.type_word not in self.messages:
            raise LineError(f"unknown message {syntax.type_word}")
        return self.messages[syntax.type_word]

    def _parse_size(self, word, fields):
        if NUMBER.fullmatch(word):
            if not 1 <= int(word) <= 999:
                raise LineError("bad size")
            return int(word)
        self._check_counter(word, fields)
        return word

    @staticmethod
    def _check_counter(name, fields):
        if name not in fields or not fields[name].is_counter():
            raise LineError(f"{name} is not a counter")


# ------------------------------------------------------------ VALUE syntax

@dataclass
class Record:
    """A `{...}` value: (field name, value) pairs in the order typed."""
    pairs: list


class ValueParser:
    """Parses a VALUE into int, str (text), list and Record objects.

    It works on characters, so that a syntax error is reported at the first
    character with which the line can no longer become valid.
    """

    def __init__(self, line, start):
        self.line = line
        self.position = start

    def parse(self):
        value = self._value()
        if self._peek():
            self._fail()
        return value

    def _fail(self, position=None):
        position = self.position if position is None else position
        raise LineError(f"column {position + 1}: syntax error")

    def _peek(self):
        """Skip spaces and return the next character ('' at the end)."""
        while self.line.startswith(" ", self.position):
            self.position += 1
        return self.line[self.position:self.position + 1]

    def _accept(self, character):
        if self._peek() == character:
            self.position += 1
            return True
        return False

    def _value(self):
        first = self._peek()
        if first == '"':
            return self._text()
        if self._accept("["):
            return self._sequence("]", self._value)
        if self._accept("{"):
            return Record(self._sequence("}", self._pair))
        sign = 1
        if first == "-":
            sign = -1
            self.position += 1
        digits = NUMBER.match(self.line, self.position)
        if not digits:
            self._fail()
        self.position = digits.end()
        return sign * int(digits[0])

    def _text(self):
        end = self.line.find('"', self.position + 1)
        if end < 0:
            self._fail(len(self.line))
        text = self.line[self.position + 1:end]
        self.position = end + 1
        return text

    def _sequence(self, closing, item):
        items = []
        if self._accept(closing):
            return items
        while True:
            items.append(item())
            if self._accept(closing):
                return items
            if not self._accept(","):
                self._fail()

    def _pair(self):
        self._peek()
        name = NAME.match(self.line, self.position)
        if not name:
            self._fail()
        self.position = name.end()
        if not self._accept(":"):
            self._fail()
        return name[0], self._value()


# ------------------------------------------------------------ encoding

def path_of(prefix, name):
    return f"{prefix}.{name}" if prefix else name


def size_of(size, counters):
    """The value of a LENGTH or COUNT."""
    return counters[size] if isinstance(size, str) else size


def bits_of(number, width):
    return format(number & ((1 << width) - 1), f"0{width}b")


def byte_sum(bits, start, end):
    return sum(int(bits[i:i + 8], 2) for i in range(start, end, 8)) % 256


class Encoder:
    def __init__(self):
        self.bits = bytearray()     # one '0' or '1' character per bit

    def encode(self, message, value):
        self._message(message, value, "")
        self.bits += b"0" * (-len(self.bits) % 8)
        data = bytes(int(self.bits[i:i + 8], 2)
                     for i in range(0, len(self.bits), 8))
        return data.hex(" ") if data else "no data"

    def _write(self, number, width):
        self.bits += bits_of(number, width).encode()

    def _message(self, message, value, path):
        if not isinstance(value, Record):
            raise LineError(f"{path or message.name}: expected a message")
        fields = message.fields()
        given = {}
        for name, item_value in value.pairs:
            if name not in fields:
                raise LineError(f"{path_of(path, name)}: unknown field")
            if name in given:
                raise LineError(f"{path_of(path, name)}: given twice")
            given[name] = item_value

        start = len(self.bits)
        counters = {}
        for item in message.items:
            if isinstance(item, Fixed):
                self._write(item.number, item.bits)
            elif isinstance(item, (Align, Sum)):
                self.bits += b"0" * (-(len(self.bits) - start) % 8)
                if isinstance(item, Sum):
                    self._write(byte_sum(self.bits, start, len(self.bits)), 8)
            else:
                self._field(item, given, counters, path_of(path, item.name))

    def _field(self, item, given, counters, path):
        if item.condition and counters.get(item.condition[0]) != item.condition[1]:
            if item.name in given:
                raise LineError(f"{path}: not allowed here")
            return
        if item.name not in given:
            raise LineError(f"{path}: missing")
        value = given[item.name]
        if item.count is None:
            self._single(item.type, value, counters, path)
            if item.is_counter():
                counters[item.name] = value
            return
        if not isinstance(value, list):
            raise LineError(f"{path}: expected a list")
        expected = size_of(item.count, counters)
        if len(value) != expected:
            raise LineError(f"{path}: length {len(value)}, expected {expected}")
        for index, element in enumerate(value):
            self._single(item.type, element, counters, f"{path}[{index}]")

    def _single(self, type_, value, counters, path):
        if isinstance(type_, Message):
            self._message(type_, value, path)
        elif isinstance(type_, IntType):
            if not isinstance(value, int):
                raise LineError(f"{path}: expected a number")
            low, high = type_.limits()
            if not low <= value <= high:
                raise LineError(f"{path}: {value} does not fit in {type_}")
            self._write(value, type_.bits)
        else:
            self._text(type_, value, counters, path)

    def _text(self, type_, value, counters, path):
        if not isinstance(value, str):
            raise LineError(f"{path}: expected a text")
        length = size_of(type_.length, counters)
        if isinstance(type_.length, str):
            if len(value) != length:
                raise LineError(
                    f"{path}: length {len(value)}, expected {length}")
        elif len(value) > length:
            raise LineError(f"{path}: length {len(value)}, at most {length}")
        for byte in value.encode("latin-1", "replace").ljust(length, b"\0"):
            self._write(byte, 8)


# ------------------------------------------------------------ decoding

def quote(data):
    return '"' + "".join(
        chr(b) if 32 <= b <= 126 and b not in b'"\\' else f"\\x{b:02x}"
        for b in data) + '"'


class Decoder:
    def __init__(self, data):
        self.bits = "".join(f"{byte:08b}" for byte in data)
        self.position = 0
        self.lines = []

    def decode(self, message):
        self._message(message, "")
        left = len(self.bits) - self.position
        if left >= 8:
            raise LineError(f"{left // 8} bytes left over")
        if "1" in self.bits[self.position:]:
            raise LineError("bits set after the end")
        return [f"{message.name}: {self.position} bits", *self.lines]

    def _take(self, width, path):
        if self.position + width > len(self.bits):
            raise LineError(f"{path}: data ends too early")
        chunk = self.bits[self.position:self.position + width]
        self.position += width
        return int(chunk, 2) if chunk else 0

    def _report(self, offset, path, value):
        self.lines.append(f"  {offset} {path} = {value}")

    def _expect(self, width, expected, path):
        found = self._take(width, path)
        if found != expected:
            raise LineError(f"{path}: found {found}, expected {expected}")

    def _padding(self, start, path):
        if self._take(-(self.position - start) % 8, path):
            raise LineError(f"{path}: padding is not zero")

    def _message(self, message, path):
        start = self.position
        counters = {}
        for item in message.items:
            if isinstance(item, Fixed):
                self._expect(item.bits, item.number, path_of(path, "fixed"))
            elif isinstance(item, Align):
                self._padding(start, path_of(path, "align"))
            elif isinstance(item, Sum):
                sum_path = path_of(path, "sum")
                self._padding(start, sum_path)
                expected = byte_sum(self.bits, start, self.position)
                self._expect(8, expected, sum_path)
            else:
                self._field(item, counters, path_of(path, item.name))

    def _field(self, item, counters, path):
        if item.condition and counters.get(item.condition[0]) != item.condition[1]:
            return
        if item.count is None:
            value = self._single(item.type, counters, path)
            if item.is_counter():
                counters[item.name] = value
            return
        count = size_of(item.count, counters)
        if count == 0:
            self._report(self.position, path, "[]")
        # Elements without any bits produce no output and cannot fail.
        if isinstance(item.type, Message) and item.type.is_void():
            return
        for index in range(count):
            self._single(item.type, counters, f"{path}[{index}]")

    def _single(self, type_, counters, path):
        """Read one value; numbers are returned for use as counters."""
        offset = self.position
        if isinstance(type_, Message):
            self._message(type_, path)
            return None
        if isinstance(type_, IntType):
            value = self._take(type_.bits, path)
            if type_.signed and value >> (type_.bits - 1):
                value -= 1 << type_.bits
            self._report(offset, path, value)
            return value
        length = size_of(type_.length, counters)
        data = self._take(8 * length, path).to_bytes(length, "big")
        if not isinstance(type_.length, str):
            data = data.rstrip(b"\0")
        self._report(offset, path, quote(data))
        return None


# ------------------------------------------------------------ commands

COMMAND = re.compile(r" *(\S+)(?: +([^ ]+))?(?: +(.*))?")


def run_command(catalogue, line):
    """Run an encode or decode line and return the output lines."""
    match = COMMAND.fullmatch(line)
    command, name, rest = match[1], match[2], match[3]
    if command not in ("encode", "decode"):
        raise LineError(f"unknown command {command}")
    if name is None or (command == "encode" and not rest):
        raise LineError("wrong number of fields")
    message = catalogue.messages.get(name)
    if message is None:
        raise LineError(f"unknown message {name}")
    if command == "encode":
        value = ValueParser(line, match.start(3)).parse()
        return [Encoder().encode(message, value)]
    digits = (rest or "").replace(" ", "")
    if len(digits) % 2 or not re.fullmatch(r"[0-9a-fA-F]*", digits):
        raise LineError("malformed data")
    return Decoder(bytes.fromhex(digits)).decode(message)


def process(text):
    catalogue = Catalogue()
    lines = (
        (number, line.rstrip(" "))
        for number, line in enumerate(text.split("\n"), start=1)
    )
    meaningful = ((n, s) for n, s in lines
                  if s.strip(" ") and not s.lstrip(" ").startswith("#"))
    for number, line in meaningful:
        words = [w for w in line.split(" ") if w]
        if words[0] == "message":
            body, terminated = [], False
            # Consumes the block from the same iterator as the outer loop.
            for body_number, body_line in meaningful:
                body_words = [w for w in body_line.split(" ") if w]
                if body_words == ["end"]:
                    terminated = True
                    break
                body.append((body_number, body_words))
            error = catalogue.define(number, words, body, terminated)
            if error:
                print(f"line {error[0]}: {error[1]}")
            continue
        try:
            for output in run_command(catalogue, line):
                print(output)
        except LineError as error:
            print(f"line {number}: {error}")


def main():
    sys.setrecursionlimit(100_000)
    sys.set_int_max_str_digits(0)
    process(sys.stdin.read())


if __name__ == "__main__":
    main()
