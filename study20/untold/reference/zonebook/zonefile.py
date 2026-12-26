"""Reader for the language of the zone files."""
from model import (FormError, MAX_SERIAL, Record, Zone, is_within, parse_name, parse_number,
                   parse_time, parse_type)


class Unreadable(Exception):
    def __init__(self, line):
        super().__init__("unreadable line %d" % line)
        self.line = line


class Field(str):
    """A field of an entry; `quoted` tells whether it was a quoted string."""
    quoted = False


def split_line(line):
    """Split a line into fields and the characters ( and ); drop the comment."""
    parts = []
    position = 0
    while position < len(line):
        char = line[position]
        if char in " \t":
            position += 1
        elif char == ";":
            break
        elif char in "()":
            parts.append(char)
            position += 1
        elif char == '"':
            end = line.find('"', position + 1)
            if end < 0:
                raise FormError("unclosed quote")
            field = Field(line[position + 1:end])
            field.quoted = True
            parts.append(field)
            position = end + 1
        else:
            end = position
            while end < len(line) and line[end] not in ' \t;()"':
                end += 1
            parts.append(Field(line[position:end]))
            position = end
    return parts


def plain_fields(line):
    """The fields of a line in which ( and ) are not allowed."""
    parts = split_line(line)
    if any(not isinstance(part, Field) for part in parts):
        raise FormError("bracket")
    return parts


def entries(text):
    """Yield (line number, first column blank?, fields) for every entry with fields."""
    start, fields, is_open, indented = 1, [], False, False
    for number, line in enumerate(text.split("\n"), 1):
        if not is_open:
            start, fields, indented = number, [], line[:1] in (" ", "\t")
        try:
            parts = split_line(line)
        except FormError:
            raise Unreadable(start)
        for part in parts:
            if isinstance(part, Field):
                fields.append(part)
            elif is_open == (part == "("):
                raise Unreadable(start)
            else:
                is_open = not is_open
        if fields and not is_open:
            yield start, indented, fields
    if is_open:
        raise Unreadable(start)


def unquoted(fields):
    if any(field.quoted for field in fields):
        raise FormError("quoted string")
    return fields


def parse_address(text):
    numbers = text.split(".")
    if len(numbers) != 4 or any(len(number) > 1 and number[0] == "0" for number in numbers):
        raise FormError("bad address " + text)
    return [parse_number(number, 255) for number in numbers]


def parse_data(type_, fields, origin):
    """The values of a record's data."""
    if type_ == "TXT":
        if not fields or any(len(field) > 255 for field in fields):
            raise FormError("bad text")
        return [str(field) for field in fields]
    unquoted(fields)
    if len(fields) != {"SOA": 7, "MX": 2}.get(type_, 1):
        raise FormError("wrong number of fields")
    if type_ == "A":
        return parse_address(fields[0])
    if type_ == "MX":
        return [parse_number(fields[0], 65535), parse_name(fields[1], origin)]
    if type_ == "SOA":
        return ([parse_name(field, origin) for field in fields[:2]]
                + [parse_number(fields[2], MAX_SERIAL)]
                + [parse_time(field) for field in fields[3:]])
    return [parse_name(fields[0], origin)]


def parse_owner(text, origin, apex):
    owner = parse_name(text, origin, wildcard=True)
    if not is_within(owner, apex):
        raise FormError("not in the zone: " + owner)
    return owner


def split_record(fields):
    """Split [TTL] TYPE DATA... into (ttl or None, type, data fields)."""
    ttl = None
    if fields and fields[0][:1].isdigit():
        ttl = parse_time(unquoted(fields[:1])[0])
        fields = fields[1:]
    if not fields:
        raise FormError("no type")
    return ttl, parse_type(unquoted(fields[:1])[0]), fields[1:]


class ZoneReader:
    def __init__(self, name):
        self.zone = Zone(name)
        self.origin = self.zone.apex
        self.default_ttl = None
        self.owner = None

    def read(self, text):
        for number, indented, fields in entries(text):
            try:
                self.entry(indented, fields)
            except FormError:
                raise Unreadable(number)
        return self.zone

    def entry(self, indented, fields):
        if not indented and fields[0] in ("$ORIGIN", "$TTL"):
            unquoted(fields)
            if len(fields) != 2:
                raise FormError("one value expected")
            if fields[0] == "$TTL":
                self.default_ttl = parse_time(fields[1])
            else:
                self.origin = parse_name(fields[1])
            return
        if not indented:
            self.owner = parse_owner(unquoted(fields[:1])[0], self.origin, self.zone.apex)
            fields = fields[1:]
        ttl, type_, data = split_record(fields)
        if ttl is None:
            ttl = self.default_ttl
        if ttl is None or self.owner is None:
            raise FormError("no TTL or no owner")
        self.zone.add(Record(self.owner, ttl, type_, parse_data(type_, data, self.origin)))
