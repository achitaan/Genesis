"""Reading a CHANGES file."""
from dataclasses import dataclass

import names
import records
from errors import InputError, Invalid
from lexer import split_lines, tokens
from names import require


@dataclass
class Operation:
    line: int
    zone: str
    verb: str
    name: str  # NAME or OLD
    ttl: int = None
    type: str = None
    data: tuple = None
    new: str = None


def _name(token, zone, wildcard):
    require(not token.quoted)
    apex = zone + "."
    name = names.complete(token.text, apex, wildcard)
    require(names.is_within(name, apex))
    return name


def _operation(number, zone, fields):
    verb, args = fields[0].text, fields[1:]
    apex = zone + "."
    if verb == "rename":
        require(len(args) == 2)
        return Operation(number, zone, verb, _name(args[0], zone, False),
                         new=_name(args[1], zone, False))
    require(verb in ("add", "remove") and len(args) >= 2)
    operation = Operation(number, zone, verb, _name(args[0], zone, True))
    rest = args[1:]
    if verb == "add" and not rest[0].quoted and rest[0].text[:1].isdigit():
        operation.ttl = names.time(rest[0].text)
        rest = rest[1:]
    require(rest and not rest[0].quoted)
    operation.type = records.parse_type(rest[0].text)
    require(operation.type != "SOA")
    if verb == "add" or rest[1:]:
        operation.data = records.parse_data(operation.type, rest[1:], apex)
    return operation


def parse(content, known_zones):
    operations, zone = [], None
    for number, line in enumerate(split_lines(content), 1):
        try:
            fields = list(tokens(line))
            if not fields:
                continue
            require("(" not in fields and ")" not in fields and not fields[0].quoted)
            if fields[0].text == "zone":
                require(len(fields) == 2 and not fields[1].quoted)
                zone = fields[1].text
                require(zone in known_zones)
            else:
                require(zone is not None)
                operations.append(_operation(number, zone, fields))
        except Invalid:
            raise InputError("CHANGES line %d is malformed" % number)
    return operations
