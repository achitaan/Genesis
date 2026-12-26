"""Describe binary messages, then turn values into bytes and back.

Reads message descriptions and the commands encode and decode from stdin.

The parts are: MessageParser (descriptions), ValueParser (the values that are
typed after encode), Encoder and Decoder.
"""

import re
import sys
from dataclasses import dataclass, field

# Messages and typed values may be nested deeply.
RECURSION_LIMIT = 50_000

RESERVED_WORDS = {"fixed", "align", "sum", "end", "text", "times", "when"}
MAX_COUNT = 999
MAX_BITS = 32
MAX_COUNTER_BITS = 16

NAME_PATTERN = re.compile(r"[a-z][a-z0-9]*")
NUMBER_PATTERN = re.compile(r"[0-9]+")
INTEGER_TYPE_PATTERN = re.compile(r"([us])([0-9]+)")


class LineError(Exception):
    """An error to print; `line` is None for the line of the command itself."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


def is_name(word):
    return NAME_PATTERN.fullmatch(word) is not None and word not in RESERVED_WORDS


def is_number(word):
    return NUMBER_PATTERN.fullmatch(word) is not None


# ---------------------------------------------------- message descriptions


@dataclass(frozen=True)
class IntegerType:
    signed: bool
    bits: int

    def __str__(self):
        return f"{'s' if self.signed else 'u'}{self.bits}"

    def fits(self, number):
        if self.signed:
            limit = 1 << (self.bits - 1)
            return -limit <= number < limit
        return 0 <= number < 1 << self.bits


@dataclass(frozen=True)
class TextType:
    length: int | str  # a number, or the name of a counter


@dataclass(frozen=True)
class Condition:
    counter: str
    number: int


@dataclass(frozen=True)
class Field:
    name: str
    type: "IntegerType | TextType | Message"
    count: int | str | None  # a number, the name of a counter, or no list
    condition: Condition | None

    def is_counter(self):
        return (
            isinstance(self.type, IntegerType)
            and not self.type.signed
            and self.type.bits <= MAX_COUNTER_BITS
            and self.count is None
            and self.condition is None
        )

    def is_present(self, counters):
        return (
            self.condition is None
            or counters[self.condition.counter] == self.condition.number
        )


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
    fields: dict = field(default_factory=dict)  # the fields among the items, by name

    def add(self, item):
        self.items.append(item)
        if isinstance(item, Field):
            self.fields[item.name] = item


def quantity(length_or_count, counters):
    """The value of a LENGTH or COUNT."""
    if isinstance(length_or_count, str):
        return counters[length_or_count]
    return length_or_count


@dataclass(frozen=True)
class FieldWords:
    """The words of a field line, sorted by their part in it."""

    name: str
    type: str
    length: str | None  # only for the type text
    count: str | None
    condition: tuple | None  # counter and number


class MessageParser:
    """Turns the item lines of a block into a message."""

    def __init__(self, messages):
        self._messages = messages

    def parse(self, name, item_lines):
        """`item_lines` holds pairs of a line number and the words."""
        message = Message(name)
        for line, words in item_lines:
            try:
                message.add(self._item(words, message))
            except LineError as error:
                raise LineError(str(error), line) from None
        if not message.items:
            raise LineError(f"message {name} is empty")
        return message

    def _item(self, words, message):
        match words:
            case ["align"]:
                return Align()
            case ["sum"]:
                return Sum()
            case ["fixed", bits, number] if is_number(bits) and is_number(number):
                return self._fixed(int(bits), int(number))
        return self._field(self._split_field(words), message)

    @staticmethod
    def _fixed(bits, number):
        if not 1 <= bits <= MAX_BITS:
            raise LineError("bad size")
        if number >= 1 << bits:
            raise LineError(f"{number} does not fit in {bits} bits")
        return Fixed(bits, number)

    @staticmethod
    def _split_field(words):
        """Check the form of a field line, but not what its words refer to."""

        def is_quantity(word):
            return is_number(word) or is_name(word)

        length = count = condition = None
        name, type_, *rest = words if len(words) >= 2 else ("", "")
        valid = is_name(name)
        if type_ == "text" and rest:
            length, *rest = rest
            valid = valid and is_quantity(length)
        else:
            valid = valid and is_name(type_)
        if rest[:1] == ["times"] and len(rest) >= 2:
            _, count, *rest = rest
            valid = valid and is_quantity(count)
        if rest[:1] == ["when"] and len(rest) == 4:
            _, counter, equals, number = rest
            rest = []
            condition = (counter, number)
            valid = valid and is_name(counter) and equals == "=" and is_number(number)
        if rest or not valid:
            raise LineError("malformed field")
        return FieldWords(name, type_, length, count, condition)

    def _field(self, words, message):
        if words.name in message.fields:
            raise LineError(f"field {words.name} already exists")
        type_ = self._type(words, message)
        count = None
        if words.count is not None:
            count = self._quantity(words.count, message)
        condition = None
        if words.condition is not None:
            counter, number = words.condition
            condition = Condition(self._counter(counter, message), int(number))
        return Field(words.name, type_, count, condition)

    def _type(self, words, message):
        if words.type == "text":
            return TextType(self._quantity(words.length, message))
        integer = INTEGER_TYPE_PATTERN.fullmatch(words.type)
        if integer:
            signed = integer[1] == "s"
            bits = int(integer[2])
            if not (2 if signed else 1) <= bits <= MAX_BITS:
                raise LineError("bad size")
            return IntegerType(signed, bits)
        if words.type not in self._messages:
            raise LineError(f"unknown message {words.type}")
        return self._messages[words.type]

    def _quantity(self, word, message):
        """A LENGTH or COUNT: a number or the name of a counter."""
        if not is_number(word):
            return self._counter(word, message)
        number = int(word)
        if not 1 <= number <= MAX_COUNT:
            raise LineError("bad size")
        return number

    @staticmethod
    def _counter(name, message):
        if name not in message.fields or not message.fields[name].is_counter():
            raise LineError(f"{name} is not a counter")
        return name


# ------------------------------------------------------------ typed values


@dataclass(frozen=True)
class MessageValue:
    """The pairs of a FIELD and its value, as typed.

    The other values are represented by int, str and list.
    """

    pairs: list


class ValueParser:
    """Reads the VALUE that starts at a position of a line.

    It looks at one character at a time and never goes past one that cannot
    continue a valid value, so the position is right for error messages.
    """

    def __init__(self, line, start):
        self._line = line.rstrip(" ")
        self._position = start

    def parse(self):
        value = self._value()
        self._skip_spaces()
        if self._position < len(self._line):
            self._fail()
        return value

    def _fail(self):
        raise LineError(f"column {self._position + 1}: syntax error")

    def _skip_spaces(self):
        while self._line.startswith(" ", self._position):
            self._position += 1

    def _accept(self, character):
        """Skip spaces and then the character, if it comes next."""
        self._skip_spaces()
        if self._line.startswith(character, self._position):
            self._position += 1
            return True
        return False

    def _expect(self, character):
        if not self._accept(character):
            self._fail()

    def _match(self, pattern):
        match = pattern.match(self._line, self._position)
        if not match:
            self._fail()
        self._position = match.end()
        return match.group()

    def _value(self):
        if self._accept('"'):
            return self._rest_of_text()
        if self._accept("["):
            return self._rest_of_sequence("]", self._value)
        if self._accept("{"):
            return MessageValue(self._rest_of_sequence("}", self._pair))
        if self._accept("-"):
            return -int(self._match(NUMBER_PATTERN))
        return int(self._match(NUMBER_PATTERN))

    def _rest_of_text(self):
        start = self._position
        end = self._line.find('"', start)
        if end < 0:
            self._position = len(self._line)
            self._fail()
        self._position = end + 1
        return self._line[start:end]

    def _rest_of_sequence(self, closing, read_element):
        elements = []
        if self._accept(closing):
            return elements
        elements.append(read_element())
        while not self._accept(closing):
            self._expect(",")
            elements.append(read_element())
        return elements

    def _pair(self):
        self._skip_spaces()
        name = self._match(NAME_PATTERN)
        self._expect(":")
        return name, self._value()


# --------------------------------------------------------------- encoding


def padding_size(length):
    """The number of bits missing to a multiple of 8."""
    return -length % 8


def check_sum(bits):
    """The sum of all groups of 8 in a string of binary digits."""
    if not bits:
        return 0
    return sum(int(bits, 2).to_bytes(len(bits) // 8)) % 256


class Encoder:
    """Checks a value against a message and collects its bits."""

    def __init__(self):
        self._chunks = []  # strings of binary digits

    def encode(self, message, value):
        """The bytes of the value."""
        if not isinstance(value, MessageValue):
            raise LineError(f"{message.name}: expected a message")
        length = self._message(message, value, "")
        self._chunks.append("0" * padding_size(length))
        bits = "".join(self._chunks)
        return int(bits, 2).to_bytes(len(bits) // 8) if bits else b""

    def _message(self, message, value, prefix):
        """Append the message; returns its length in bits.

        `prefix` stands before the names of its fields in paths.
        """
        given = self._given_fields(message, value, prefix)
        first_chunk = len(self._chunks)
        length = 0
        counters = {}
        for item in message.items:
            match item:
                case Fixed(bits, number):
                    length += self._number(number, bits)
                case Align():
                    length += self._number(0, padding_size(length))
                case Sum():
                    length += self._number(0, padding_size(length))
                    total = check_sum("".join(self._chunks[first_chunk:]))
                    length += self._number(total, 8)
                case Field(name=name):
                    length += self._field(item, given, counters, prefix + name)
                    if item.is_counter():
                        counters[name] = given[name]
        return length

    @staticmethod
    def _given_fields(message, value, prefix):
        given = {}
        for name, field_value in value.pairs:
            if name not in message.fields:
                raise LineError(f"{prefix}{name}: unknown field")
            if name in given:
                raise LineError(f"{prefix}{name}: given twice")
            given[name] = field_value
        return given

    def _field(self, item, given, counters, path):
        if not item.is_present(counters):
            if item.name in given:
                raise LineError(f"{path}: not allowed here")
            return 0
        if item.name not in given:
            raise LineError(f"{path}: missing")
        value = given[item.name]
        if item.count is None:
            return self._value(item.type, value, counters, path)
        if not isinstance(value, list):
            raise LineError(f"{path}: expected a list")
        expected = quantity(item.count, counters)
        if len(value) != expected:
            raise LineError(f"{path}: length {len(value)}, expected {expected}")
        return sum(
            self._value(item.type, element, counters, f"{path}[{index}]")
            for index, element in enumerate(value)
        )

    def _value(self, type_, value, counters, path):
        if isinstance(type_, Message):
            if not isinstance(value, MessageValue):
                raise LineError(f"{path}: expected a message")
            return self._message(type_, value, f"{path}.")
        if isinstance(type_, TextType):
            return self._text(type_, value, counters, path)
        if not isinstance(value, int):
            raise LineError(f"{path}: expected a number")
        if not type_.fits(value):
            raise LineError(f"{path}: {value} does not fit in {type_}")
        return self._number(value % (1 << type_.bits), type_.bits)

    def _text(self, type_, value, counters, path):
        if not isinstance(value, str):
            raise LineError(f"{path}: expected a text")
        length = quantity(type_.length, counters)
        if isinstance(type_.length, str):
            if len(value) != length:
                raise LineError(f"{path}: length {len(value)}, expected {length}")
        elif len(value) > length:
            raise LineError(f"{path}: length {len(value)}, at most {length}")
        data = value.encode("latin-1").ljust(length, b"\0")
        return self._number(int.from_bytes(data), 8 * length)

    def _number(self, number, bits):
        if bits:
            self._chunks.append(f"{number:0{bits}b}")
        return bits


# --------------------------------------------------------------- decoding


def format_text(data):
    def format_byte(byte):
        if 32 <= byte <= 126 and byte not in b'"\\':
            return chr(byte)
        return f"\\x{byte:02x}"

    return f'"{"".join(map(format_byte, data))}"'


class Decoder:
    """Reads the values of a message out of bytes."""

    def __init__(self, data):
        self._bits = "".join(f"{byte:08b}" for byte in data)
        self._position = 0
        self._lines = []

    def decode(self, message):
        """The lines that describe the data."""
        self._message(message, "")
        rest = self._bits[self._position :]
        if len(rest) >= 8:
            raise LineError(f"{len(rest) // 8} bytes left over")
        if "1" in rest:
            raise LineError("bits set after the end")
        return [f"{message.name}: {self._position} bits", *self._lines]

    def _message(self, message, prefix):
        start = self._position
        counters = {}
        for item in message.items:
            match item:
                case Fixed(bits, number):
                    self._constant(bits, number, f"{prefix}fixed")
                case Align():
                    self._padding(start, f"{prefix}align")
                case Sum():
                    self._padding(start, f"{prefix}sum")
                    total = check_sum(self._bits[start : self._position])
                    self._constant(8, total, f"{prefix}sum")
                case Field(name=name):
                    if item.is_present(counters):
                        value = self._field(item, counters, prefix + name)
                        if item.is_counter():
                            counters[name] = value

    def _field(self, item, counters, path):
        """Read a field; returns its value if that is a single number."""
        if item.count is None:
            return self._value(item.type, counters, path)
        count = quantity(item.count, counters)
        if count == 0:
            self._report(self._position, path, "[]")
        for index in range(count):
            self._value(item.type, counters, f"{path}[{index}]")
        return None

    def _value(self, type_, counters, path):
        offset = self._position
        if isinstance(type_, Message):
            self._message(type_, f"{path}.")
            return None
        if isinstance(type_, TextType):
            length = quantity(type_.length, counters)
            data = self._read(8 * length, path).to_bytes(length)
            if isinstance(type_.length, int):
                data = data.rstrip(b"\0")
            self._report(offset, path, format_text(data))
            return None
        number = self._read(type_.bits, path)
        if not type_.fits(number):  # the sign bit is set
            number -= 1 << type_.bits
        self._report(offset, path, number)
        return number

    def _constant(self, bits, expected, path):
        found = self._read(bits, path)
        if found != expected:
            raise LineError(f"{path}: found {found}, expected {expected}")

    def _padding(self, message_start, path):
        if self._read(padding_size(self._position - message_start), path) != 0:
            raise LineError(f"{path}: padding is not zero")

    def _read(self, size, path):
        """The next bits as a number without a sign."""
        end = self._position + size
        if end > len(self._bits):
            raise LineError(f"{path}: data ends too early")
        bits = self._bits[self._position : end]
        self._position = end
        return int(bits, 2) if bits else 0

    def _report(self, offset, path, value):
        self._lines.append(f"  {offset} {path} = {value}")


# --------------------------------------------------------------- commands


class Session:
    def __init__(self, lines):
        self._lines = lines
        self._next = 0  # index of the next line to read
        self._messages = {}

    def run(self):
        """Execute all commands; yields the lines to print."""
        while (entry := self._next_line()) is not None:
            number, line = entry
            try:
                yield from self._execute(line)
            except LineError as error:
                yield f"line {error.line or number}: {error}"

    def _next_line(self):
        """Number and text of the next line that is not ignored, or None."""
        while self._next < len(self._lines):
            line = self._lines[self._next]
            self._next += 1
            if line.strip(" ") and not line.lstrip(" ").startswith("#"):
                return self._next, line
        return None

    def _execute(self, line):
        word = line.split()[0]
        if word == "message":
            self._describe(line.split()[1:])
            return []
        if word == "encode":
            return self._encode(line)
        if word == "decode":
            return self._decode(line)
        raise LineError(f"unknown command {word}")

    def _describe(self, header):
        item_lines, complete = self._read_block()
        match header:
            case [name] if is_name(name) and not INTEGER_TYPE_PATTERN.fullmatch(name):
                pass
            case _:
                raise LineError("bad header")
        if not complete:
            raise LineError("missing end")
        if name in self._messages:
            raise LineError(f"message {name} already exists")
        self._messages[name] = MessageParser(self._messages).parse(name, item_lines)

    def _read_block(self):
        """The lines up to "end", and whether there was one."""
        item_lines = []
        while (entry := self._next_line()) is not None:
            number, line = entry
            words = line.split()
            if words == ["end"]:
                return item_lines, True
            item_lines.append((number, words))
        return item_lines, False

    def _encode(self, line):
        message, start = self._split_command(line, needs_rest=True)
        data = Encoder().encode(message, ValueParser(line, start).parse())
        return [data.hex(" ") or "no data"]

    def _decode(self, line):
        message, start = self._split_command(line, needs_rest=False)
        digits = line[start:].replace(" ", "")
        if len(digits) % 2 or re.search(r"[^0-9a-fA-F]", digits):
            raise LineError("malformed data")
        return Decoder(bytes.fromhex(digits)).decode(message)

    def _split_command(self, line, needs_rest):
        """The message that is named and the index of the text after it."""
        parts = re.match(r" *[^ ]+ +([^ ]+) *", line)
        if not parts or (needs_rest and parts.end() == len(line)):
            raise LineError("wrong number of fields")
        name = parts[1]
        if name not in self._messages:
            raise LineError(f"unknown message {name}")
        return self._messages[name], parts.end()


def main():
    sys.setrecursionlimit(RECURSION_LIMIT)
    sys.set_int_max_str_digits(0)  # numbers of any length may be typed
    for line in Session(sys.stdin.read().split("\n")).run():
        print(line)


if __name__ == "__main__":
    main()
