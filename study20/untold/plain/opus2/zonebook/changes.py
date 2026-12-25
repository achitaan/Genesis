"""The CHANGES file and carrying out its operations.

parse_changes checks the whole file first. It returns operations (line, action, zone, arguments),
where action is one of the functions below; they change the zone or raise Refused.
"""
import os

from check import check_zones
from errors import InputError, SyntaxFault
from fields import plain_texts, split_entries
from records import TARGET_TYPES, Record, parse_data, parse_ttl_and_type, parse_type, record_key
from zones import ENCODING

HISTORY = "history"


class Refused(Exception):
    """An operation that cannot be carried out."""


# ------------------------------------------------------------------ parsing

def parse_changes(text, zones):
    operations = []
    zone = None
    try:
        for entry in split_entries(text, brackets=False):
            word, *fields = entry.fields
            if plain_texts([word])[0] == "zone":
                zone = _parse_zone(fields, zones)
                action, arguments = check_soa, ()
            else:
                if zone is None or word.text not in _PARSERS:
                    raise SyntaxFault("wrong operation")
                action, arguments = _PARSERS[word.text](fields, zone)
            operations.append((entry.line, action, zone, arguments))
    except SyntaxFault as fault:
        raise InputError(f"the changes are malformed: {fault}") from None
    return operations


def _parse_zone(fields, zones):
    texts = plain_texts(fields)
    if len(texts) != 1 or texts[0] not in zones:
        raise SyntaxFault("no such zone")
    return zones[texts[0]]


def _require(condition):
    if not condition:
        raise SyntaxFault("wrong fields")


def _parse_add(fields, zone):
    _require(fields)
    owner = zone.parse_owner(fields[0], zone.apex)
    ttl, record_type, data = parse_ttl_and_type(fields[1:])
    _require(record_type != "SOA")
    return add, (owner, ttl, record_type, parse_data(record_type, data, zone.apex))


def _parse_remove(fields, zone):
    _require(len(fields) >= 2)
    owner = zone.parse_owner(fields[0], zone.apex)
    record_type = parse_type(plain_texts(fields[1:2])[0])
    _require(record_type != "SOA")
    data = parse_data(record_type, fields[2:], zone.apex) if len(fields) > 2 else None
    return remove, (owner, record_type, data)


def _parse_rename(fields, zone):
    _require(len(fields) == 2)
    return rename, tuple(zone.parse_owner(field, zone.apex, wildcard=False) for field in fields)


_PARSERS = {"add": _parse_add, "remove": _parse_remove, "rename": _parse_rename}


# --------------------------------------------------------------- operations

def check_soa(zone):
    if zone.soa() is None:
        raise Refused


def add(zone, owner, ttl, record_type, data):
    if ttl is None:
        same_type = zone.records_of(owner, record_type)
        ttl = min((record.ttl for record in same_type), default=None)
    if ttl is None:
        ttl = zone.soa().ttl
    record = Record(owner, ttl, record_type, data)
    if zone.ttl_of(record) is not None:
        raise Refused
    zone.put(record)


def remove(zone, owner, record_type, data):
    records = [record for record in zone.records_of(owner, record_type)
               if data in (None, record.data)]
    if not records:
        raise Refused
    for record in records:
        zone.delete(record)


def rename(zone, old, new):
    if old == zone.apex or not zone.records_of(old) or zone.records_of(new):
        raise Refused
    for record in zone.records():
        changed = record
        if record.owner == old:
            changed = changed._replace(owner=new)
        if record.type in TARGET_TYPES and record.target == old:
            changed = changed._replace(data=record.data.removesuffix(old) + new)
        if changed == record:
            continue
        zone.delete(record)
        equal_ttl = zone.ttl_of(changed)
        if equal_ttl is None or changed.ttl < equal_ttl:
            zone.put(changed)


# -------------------------------------------------------------------- apply

def apply_changes(operations, zones, dry_run):
    """Carries out the operations and writes the files; returns (status, output lines)."""
    involved = {zone.name: zone for _, _, zone, _ in operations}
    before = {name: set(zone.records()) for name, zone in involved.items()}
    for line, action, zone, arguments in operations:
        try:
            action(zone, *arguments)
        except Refused:
            return 1, [f"line {line}: refused"]
    after = {name: set(zone.records()) for name, zone in involved.items()}
    changed = [name for name in sorted(involved) if before[name] != after[name]]
    if not changed:
        return 0, ["nothing changed"]
    errors = [str(finding) for finding in check_zones(zones, {}, changed) if finding.is_error]
    if errors:
        return 1, errors + ["refused"]
    output = []
    blocks = {}
    for name in changed:
        old, new = zones[name].raise_serial()
        lines = [f"- {record}" for record in sorted(before[name] - after[name], key=record_key)]
        lines += [f"+ {record}" for record in sorted(after[name] - before[name], key=record_key)]
        output += [f"{name} {old} -> {new}"] + lines
        blocks[name] = [f"change {old} {new}"] + lines
    if not dry_run:
        os.makedirs(HISTORY, exist_ok=True)
        for name, block in blocks.items():
            zones[name].save()
            with open(os.path.join(HISTORY, name + ".log"), "a", **ENCODING) as file:
                file.writelines(line + "\n" for line in block)
    return 0, output
