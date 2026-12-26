"""Describe binary messages, then turn values into bytes and back.

Reads message descriptions and encode/decode commands from stdin. The program
has four parts: descriptions, values as typed, the encoder and the decoder.
"""

import re
import sys
from dataclasses import dataclass, field


class CommandError(Exception):
    """A user-visible error; `line` is set if it is not the command's own line."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


class PathError(CommandError):
    """An error at one place inside a message."""

    def __init__(self, path, message):
        super().__init__(f"{path}: {message}")


# --------------------------------------------------------------------------
# Message descriptions
# --------------------------------------------------------------------------

RESERVED_WORDS = {"fixed", "align", "sum", "end", "text", "times", "when"}
MAX_SIZE = 999  # of a LENGTH or COUNT
MAX_COUNTER_BITS = 16


@dataclass(frozen=True)
class Size:
    """A LENGTH or COUNT: a constant, or the value of a counter field."""

    constant: int | None = None
    counter: str | None = None

    def value(self, counters):
        return self.constant if self.counter is None else counters[self.counter]


@dataclass(frozen=True)
class NumberType:
    bits: int
    signed: bool

    def __str__(self):
        return f"{'s' if self.signed else 'u'}{self.bits}"

    def fits(self, number):
        if self.signed:
            limit = 1 << (self.bits - 1)
            return -limit <= number < limit
        return 0 <= number < 1 << self.bits

    def to_stored(self, number):
        return number % (1 << self.bits)

    def from_stored(self, stored):
        if self.signed and stored >> (self.bits - 1):
            return stored - (1 << self.bits)
        return stored


@dataclass(frozen=True)
class TextType:
    length: Size


@dataclass(frozen=True)
class Condition:
    counter: str
    value: int

    def holds(self, counters):
        return counters[self.counter] == self.value


@dataclass(frozen=True)
class Field:
    name: str
    type: "NumberType | TextType | Message"
    count: Size | None = None
    condition: Condition | None = None

    @property
    def is_counter(self):
        return (
            isinstance(self.type, NumberType)
            and not self.type.signed
            and self.type.bits <= MAX_COUNTER_BITS
            and self.count is None
            and self.condition is None
        )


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
    items: list = field(default_factory=list)
    fields: dict = field(default_factory=dict)  # the Field items by name

    def add(self, item):
        self.items.append(item)
        if isinstance(item, Field):
            self.fields[item.name] = item


def is_number(word):
    return re.fullmatch(r"[0-9]+", word) is not None


def is_number_type(word):
    return re.fullmatch(r"[us][0-9]+", word) is not None


def is_name(word):
    return re.fullmatch(r"[a-z][a-z0-9]*", word) is not None and word not in RESERVED_WORDS


def is_message_name(word):
    return is_name(word) and not is_number_type(word)


@dataclass
class FieldWords:
    """The words of a field line, sorted by their part but not yet checked."""

    name: str
    type: str
    length: str | None = None
    count: str | None = None
    counter: str | None = None
    counter_value: str | None = None


def split_field_line(words):
    """Return the FieldWords of a line, or None if it is malformed."""
    rest = list(words)

    def take(is_valid):
        if not rest or not is_valid(rest[0]):
            raise ValueError
        return rest.pop(0)

    def take_word(expected):
        return take(lambda word: word == expected)

    def is_size(word):
        return is_number(word) or is_name(word)

    try:
        result = FieldWords(
            name=take(is_name),
            type=take(lambda word: word == "text" or is_number_type(word) or is_name(word)),
        )
        if result.type == "text":
            result.length = take(is_size)
        if rest and rest[0] == "times":
            take_word("times")
            result.count = take(is_size)
        if rest:
            take_word("when")
            result.counter = take(is_name)
            take_word("=")
            result.counter_value = take(is_number)
        return None if rest else result
    except ValueError:
        return None


class ItemParser:
    """Turns the item lines of one message into items."""

    def __init__(self, message, known_messages):
        self._message = message
        self._known_messages = known_messages

    def parse(self, words):
        if words == ["align"]:
            return Align()
        if words == ["sum"]:
            return Sum()
        if words[0] == "fixed" and len(words) == 3 and all(map(is_number, words[1:])):
            return self._fixed(int(words[1]), int(words[2]))
        field_words = split_field_line(words)
        if field_words is None:
            raise CommandError("malformed field")
        return self._field(field_words)

    def _fixed(self, bits, value):
        if not 1 <= bits <= 32:
            raise CommandError("bad size")
        if value >= 1 << bits:
            raise CommandError(f"{value} does not fit in {bits} bits")
        return Fixed(bits, value)

    def _field(self, words):
        if words.name in self._message.fields:
            raise CommandError(f"field {words.name} already exists")
        # The parts are checked in the order in which they stand on the line.
        type_ = self._type(words)
        count = None if words.count is None else self._size(words.count)
        condition = None
        if words.counter is not None:
            condition = Condition(self._counter(words.counter), int(words.counter_value))
        return Field(words.name, type_, count, condition)

    def _type(self, words):
        if words.type == "text":
            return TextType(self._size(words.length))
        if is_number_type(words.type):
            signed = words.type[0] == "s"
            bits = int(words.type[1:])
            if not (2 if signed else 1) <= bits <= 32:
                raise CommandError("bad size")
            return NumberType(bits, signed)
        if words.type not in self._known_messages:
            raise CommandError(f"unknown message {words.type}")
        return self._known_messages[words.type]

    def _size(self, word):
        if not is_number(word):
            return Size(counter=self._counter(word))
        if not 1 <= int(word) <= MAX_SIZE:
            raise CommandError("bad size")
        return Size(constant=int(word))

    def _counter(self, name):
        counter = self._message.fields.get(name)
        if counter is None or not counter.is_counter:
            raise CommandError(f"{name} is not a counter")
        return name


# --------------------------------------------------------------------------
# Values as typed
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class MessageValue:
    """The FIELD : VALUE pairs in the order typed; names may be repeated."""

    pairs: list


class ValueParser:
    """Parses a VALUE into an int, a str, a list or a MessageValue."""

    def __init__(self, line, start):
        self._line = line  # without spaces at the end
        self._position = start

    def parse(self):
        value = self._value()
        self._skip_spaces()
        if self._position < len(self._line):
            raise self._error()
        return value

    def _error(self):
        return CommandError(f"column {self._position + 1}: syntax error")

    def _peek(self):
        """The next character, or an empty string at the end of the line."""
        return self._line[self._position : self._position + 1]

    def _skip_spaces(self):
        while self._peek() == " ":
            self._position += 1

    def _accept(self, character):
        """Skip spaces, and then the character if it comes next."""
        self._skip_spaces()
        if self._peek() == character:
            self._position += 1
            return True
        return False

    def _expect(self, character):
        if not self._accept(character):
            raise self._error()

    def _match(self, pattern):
        """Read what the pattern matches right here."""
        match = re.compile(pattern).match(self._line, self._position)
        if match is None:
            raise self._error()
        self._position = match.end()
        return match.group()

    def _value(self):
        if self._accept("["):
            return self._sequence("]", self._value)
        if self._accept("{"):
            return MessageValue(self._sequence("}", self._pair))
        if self._accept('"'):
            text = self._match('[^"]*')
            self._expect('"')
            return text
        if self._accept("-"):
            return -int(self._match("[0-9]+"))
        return int(self._match("[0-9]+"))

    def _sequence(self, closing, parse_element):
        """Read elements with commas between them and the closing bracket."""
        elements = []
        if self._accept(closing):
            return elements
        elements.append(parse_element())
        while not self._accept(closing):
            self._expect(",")
            elements.append(parse_element())
        return elements

    def _pair(self):
        self._skip_spaces()
        name = self._match("[a-z][a-z0-9]*")
        self._expect(":")
        return name, self._value()


# --------------------------------------------------------------------------
# Encoding
# --------------------------------------------------------------------------


def padding_size(bit_count):
    """How many bits are missing to a multiple of 8."""
    return -bit_count % 8


def byte_sum(bits):
    """The sum, modulo 256, of all groups of 8 bits."""
    return sum(int(bits[i : i + 8], 2) for i in range(0, len(bits), 8)) % 256


def join_path(prefix, name):
    return f"{prefix}.{name}" if prefix else name


class BitWriter:
    def __init__(self):
        self._bits = bytearray()  # the characters 0 and 1

    def __len__(self):
        return len(self._bits)

    def write(self, value, size):
        if size:
            self._bits += format(value, f"0{size}b").encode()

    def since(self, start):
        return self._bits[start:]

    def to_bytes(self):
        """The bits as bytes, filled up with zero bits."""
        bits = self._bits + b"0" * padding_size(len(self._bits))
        return bytes(int(bits[i : i + 8], 2) for i in range(0, len(bits), 8))


class Encoder:
    """Checks a value against a message and stores it."""

    def __init__(self):
        self._writer = BitWriter()

    def encode(self, message, value):
        self._message(message, value, "")
        return self._writer.to_bytes()

    def _message(self, message, value, path):
        """Store a message; path is empty for the outermost one."""
        if not isinstance(value, MessageValue):
            raise PathError(path or message.name, "expected a message")
        given = {}
        for name, field_value in value.pairs:
            if name not in message.fields:
                raise PathError(join_path(path, name), "unknown field")
            if name in given:
                raise PathError(join_path(path, name), "given twice")
            given[name] = field_value

        start = len(self._writer)
        for item in message.items:
            match item:
                case Field():
                    self._field(item, given, join_path(path, item.name))
                case Fixed():
                    self._writer.write(item.value, item.bits)
                case Align():
                    self._align(start)
                case Sum():
                    self._align(start)
                    self._writer.write(byte_sum(self._writer.since(start)), 8)

    def _align(self, start):
        self._writer.write(0, padding_size(len(self._writer) - start))

    def _field(self, item, given, path):
        # Counters come before the fields that use them, so the values of all
        # counters needed here have already been checked.
        if item.condition is not None and not item.condition.holds(given):
            if item.name in given:
                raise PathError(path, "not allowed here")
            return
        if item.name not in given:
            raise PathError(path, "missing")
        value = given[item.name]
        if item.count is None:
            self._value(item.type, value, given, path)
            return
        if not isinstance(value, list):
            raise PathError(path, "expected a list")
        count = item.count.value(given)
        if len(value) != count:
            raise PathError(path, f"length {len(value)}, expected {count}")
        for index, element in enumerate(value):
            self._value(item.type, element, given, f"{path}[{index}]")

    def _value(self, type_, value, counters, path):
        match type_:
            case Message():
                self._message(type_, value, path)
            case NumberType():
                if not isinstance(value, int):
                    raise PathError(path, "expected a number")
                if not type_.fits(value):
                    raise PathError(path, f"{value} does not fit in {type_}")
                self._writer.write(type_.to_stored(value), type_.bits)
            case TextType():
                self._text(type_.length, value, counters, path)

    def _text(self, length, value, counters, path):
        if not isinstance(value, str):
            raise PathError(path, "expected a text")
        size = length.value(counters)
        if length.counter is not None and len(value) != size:
            raise PathError(path, f"length {len(value)}, expected {size}")
        if len(value) > size:
            raise PathError(path, f"length {len(value)}, at most {size}")
        for byte in value.encode("latin-1").ljust(size, b"\0"):
            self._writer.write(byte, 8)


# --------------------------------------------------------------------------
# Decoding
# --------------------------------------------------------------------------


def format_text(data):
    """A text between quotes, with special bytes as \\x and two digits."""
    characters = [
        chr(byte) if 32 <= byte <= 126 and byte not in b'"\\' else f"\\x{byte:02x}"
        for byte in data
    ]
    return f'"{"".join(characters)}"'


class Decoder:
    """Reads one message from bytes and collects a line for every value."""

    def __init__(self, data):
        self._bits = "".join(f"{byte:08b}" for byte in data)
        self._position = 0
        self._lines = []

    def decode(self, message):
        self._message(message, "")
        rest = self._bits[self._position :]
        if len(rest) >= 8:
            raise CommandError(f"{len(rest) // 8} bytes left over")
        if "1" in rest:
            raise CommandError("bits set after the end")
        return [f"{message.name}: {self._position} bits", *self._lines]

    def _read_bits(self, size, path):
        end = self._position + size
        if end > len(self._bits):
            raise PathError(path, "data ends too early")
        bits = self._bits[self._position : end]
        self._position = end
        return bits

    def _read(self, size, path):
        return int(self._read_bits(size, path), 2)

    def _report(self, offset, path, value):
        self._lines.append(f"  {offset} {path} = {value}")

    def _message(self, message, path):
        start = self._position
        counters = {}
        for item in message.items:
            match item:
                case Field():
                    self._field(item, counters, join_path(path, item.name))
                case Fixed():
                    fixed_path = join_path(path, "fixed")
                    self._check(self._read(item.bits, fixed_path), item.value, fixed_path)
                case Align():
                    self._align(start, join_path(path, "align"))
                case Sum():
                    sum_path = join_path(path, "sum")
                    self._align(start, sum_path)
                    expected = byte_sum(self._bits[start : self._position])
                    self._check(self._read(8, sum_path), expected, sum_path)

    def _check(self, found, expected, path):
        if found != expected:
            raise PathError(path, f"found {found}, expected {expected}")

    def _align(self, start, path):
        if "1" in self._read_bits(padding_size(self._position - start), path):
            raise PathError(path, "padding is not zero")

    def _field(self, item, counters, path):
        if item.condition is not None and not item.condition.holds(counters):
            return
        if item.count is None:
            value = self._value(item.type, counters, path)
            if item.is_counter:
                counters[item.name] = value
            return
        count = item.count.value(counters)
        if count == 0:
            self._report(self._position, path, "[]")
        for index in range(count):
            self._value(item.type, counters, f"{path}[{index}]")

    def _value(self, type_, counters, path):
        """Read and report one value; return it if it is a number."""
        offset = self._position
        match type_:
            case Message():
                self._message(type_, path)
            case NumberType():
                number = type_.from_stored(self._read(type_.bits, path))
                self._report(offset, path, number)
                return number
            case TextType():
                bits = self._read_bits(8 * type_.length.value(counters), path)
                data = bytes(int(bits[i : i + 8], 2) for i in range(0, len(bits), 8))
                if type_.length.counter is None:
                    data = data.rstrip(b"\0")
                self._report(offset, path, format_text(data))
        return None


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------


class Session:
    """Runs the commands of one input."""

    def __init__(self, lines):
        # (line number, line) for all lines that count, without spaces at the end
        self._lines = iter(lines)
        self._messages = {}

    def run(self):
        for number, line in self._lines:
            try:
                output = self._execute(number, line)
            except CommandError as error:
                output = [f"line {error.line or number}: {error}"]
            for text in output:
                print(text)

    def _execute(self, number, line):
        word = line.split()[0]
        if word == "message":
            self._describe(number, line.split())
            return []
        if word == "encode":
            return self._encode(line)
        if word == "decode":
            return self._decode(line)
        raise CommandError(f"unknown command {word}")

    def _read_block(self):
        """Read up to "end"; return the lines before it and whether it was there."""
        block = []
        for number, line in self._lines:
            if line.split() == ["end"]:
                return block, True
            block.append((number, line))
        return block, False

    def _describe(self, header_number, header):
        block, complete = self._read_block()
        if len(header) != 2 or not is_message_name(header[1]):
            raise CommandError("bad header", header_number)
        if not complete:
            raise CommandError("missing end", header_number)
        name = header[1]
        if name in self._messages:
            raise CommandError(f"message {name} already exists", header_number)
        message = Message(name)
        parser = ItemParser(message, self._messages)
        for number, line in block:
            try:
                message.add(parser.parse(line.split()))
            except CommandError as error:
                raise CommandError(str(error), number) from None
        if not message.items:
            raise CommandError(f"message {name} is empty", header_number)
        self._messages[name] = message

    def _find_message(self, name):
        if name not in self._messages:
            raise CommandError(f"unknown message {name}")
        return self._messages[name]

    def _encode(self, line):
        match = re.fullmatch(r" *encode +([^ ]+) +([^ ].*)", line)
        if match is None:
            raise CommandError("wrong number of fields")
        message = self._find_message(match.group(1))
        value = ValueParser(line, match.start(2)).parse()
        data = Encoder().encode(message, value)
        return [data.hex(" ") or "no data"]

    def _decode(self, line):
        words = line.split()
        if len(words) < 2:
            raise CommandError("wrong number of fields")
        message = self._find_message(words[1])
        digits = "".join(words[2:])
        if len(digits) % 2 or not re.fullmatch(r"[0-9a-fA-F]*", digits):
            raise CommandError("malformed data")
        return Decoder(bytes.fromhex(digits)).decode(message)


def significant_lines(text):
    """The numbered lines that are neither blank nor comments."""
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.rstrip()
        if line and not line.lstrip().startswith("#"):
            yield number, line


def main():
    sys.set_int_max_str_digits(0)  # numbers may have any length
    sys.setrecursionlimit(100_000)  # values may be nested deeply
    Session(significant_lines(sys.stdin.read())).run()


if __name__ == "__main__":
    main()
