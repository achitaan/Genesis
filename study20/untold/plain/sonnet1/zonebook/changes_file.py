"""Reading a CHANGES file into operations."""
from typing import NamedTuple

import lexer
import names
import records
from errors import InputError, Invalid


class Operation(NamedTuple):
    line: int
    word: str  # zone, add, remove or rename
    zone: str
    name: str = None  # NAME or OLD
    new: str = None
    ttl: int = None
    kind: str = None
    data: tuple = None


def name_in(text, zone_name, wildcard):
    apex = zone_name + "."
    name = names.complete(text, apex, wildcard)
    if not names.is_within(name, apex):
        raise Invalid("name not in the zone")
    return name


def parse_data_type(text):
    kind = records.type_name(text)
    if kind == "SOA":
        raise Invalid("SOA cannot be changed")
    return kind


def operation(number, fields, zone_name, known):
    word = lexer.words(fields[:1])[0]
    if word == "zone":
        words = lexer.words(fields)
        if len(words) != 2 or words[1] not in known:
            raise Invalid("bad zone line")
        return Operation(number, word, words[1])
    if zone_name is None:
        raise Invalid("operation before the first zone line")
    origin = zone_name + "."
    if word == "rename":
        words = lexer.words(fields)
        if len(words) != 3:
            raise Invalid("wrong number of words")
        return Operation(number, word, zone_name, name_in(words[1], zone_name, False),
                         name_in(words[2], zone_name, False))
    if word not in ("add", "remove") or len(fields) < 3:
        raise Invalid("unknown or short operation")
    name = name_in(lexer.words(fields[1:2])[0], zone_name, True)
    rest, ttl, data = fields[2:], None, None
    if word == "add" and rest[0].text[:1].isdigit():
        ttl, rest = records.time(lexer.words(rest[:1])[0]), rest[1:]
    if not rest:
        raise Invalid("no type")
    kind = parse_data_type(lexer.words(rest[:1])[0])
    if word == "add" or rest[1:]:
        data = records.parse_data(kind, rest[1:], origin)
    return Operation(number, word, zone_name, name, None, ttl, kind, data)


def parse(text, known):
    """known: the ZONEs that have a file."""
    result, zone_name = [], None
    for number, line in enumerate(text.split("\n"), 1):
        try:
            fields = list(lexer.tokens(line))
            if not fields:
                continue
            if "(" in fields or ")" in fields:
                raise Invalid("parentheses")
            result.append(operation(number, fields, zone_name, known))
        except Invalid:
            raise InputError("malformed CHANGES, line %d" % number)
        zone_name = result[-1].zone
    return result
