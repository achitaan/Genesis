"""CHANGES files and their operations."""
from dataclasses import dataclass

import lexer
import names
import records
from errors import InputError, Invalid, require


class Refused(Exception):
    pass


@dataclass
class Operation:
    line: int
    zone: str
    word: str  # add, remove or rename
    name: str
    new: str = None  # for rename
    type: str = None
    ttl: int = None
    data: tuple = None


def parse_name(field, apex, wildcard):
    require(not field.quoted)
    name = names.complete(field.text, apex, wildcard)
    require(names.within(name, apex))
    return name


def parse_type(field):
    kind = records.record_type(field)
    require(kind != 'SOA')
    return kind


def parse_operation(number, zone, word, args):
    apex = zone + '.'
    if word == 'rename':
        require(len(args) == 2)
        return Operation(number, zone, word, parse_name(args[0], apex, False),
                         new=parse_name(args[1], apex, False))
    require(word in ('add', 'remove') and len(args) >= 2)
    operation = Operation(number, zone, word, parse_name(args[0], apex, True))
    rest = args[1:]
    if word == 'add' and rest[0].text[:1].isdigit():
        require(not rest[0].quoted and len(rest) >= 2)
        operation.ttl = records.time(rest[0].text)
        rest = rest[1:]
    operation.type = parse_type(rest[0])
    if word == 'add' or rest[1:]:
        operation.data = records.parse_data(operation.type, rest[1:], apex)
    return operation


def parse(text, zone_names):
    operations = []
    zone = None
    for number, line in enumerate(lexer.lines_of(text), 1):
        try:
            fields = list(lexer.scan(line))
            require(not any(isinstance(f, str) for f in fields))
            if not fields:
                continue
            require(not fields[0].quoted)
            word, args = fields[0].text, fields[1:]
            if word == 'zone':
                require(len(args) == 1 and not args[0].quoted and args[0].text in zone_names)
                zone = args[0].text
                continue
            require(zone is not None)
            operations.append(parse_operation(number, zone, word, args))
        except Invalid:
            raise InputError('malformed CHANGES, line %d' % number)
    return operations


def refuse_if(condition):
    if condition:
        raise Refused()


def add(zone, op):
    record = records.Record(op.name, 0, op.type, op.data)
    refuse_if(record.key in zone.records)
    ttl = op.ttl
    if ttl is None:
        ttls = [r.ttl for r in zone.records.values()
                if r.owner == op.name and r.type == op.type]
        ttl = min(ttls) if ttls else zone.soa().ttl
    zone.records[record.key] = records.Record(op.name, ttl, op.type, op.data)


def remove(zone, op):
    gone = [key for key in zone.records
            if key[0] == op.name and key[1] == op.type and op.data in (None, key[2])]
    refuse_if(not gone)
    for key in gone:
        del zone.records[key]


def rename(zone, op):
    owned = {r.owner for r in zone.records.values()}
    refuse_if(op.name == zone.apex or op.name not in owned or op.new in owned)
    result = {}
    for record in zone.records.values():
        if record.owner == op.name:
            record = records.Record(op.new, record.ttl, record.type, record.data)
        if record.target == op.name:
            record = record.with_target(op.new)
        if record.key not in result or record.ttl < result[record.key].ttl:
            result[record.key] = record
    zone.records = result


ACTIONS = {'add': add, 'remove': remove, 'rename': rename}


def perform(zones, operations):
    """Carry out the operations on the zones; raises Refused(line)."""
    for op in operations:
        zone = zones[op.zone]
        try:
            refuse_if(zone.soa() is None)
            ACTIONS[op.word](zone, op)
        except Refused:
            raise Refused(op.line)
