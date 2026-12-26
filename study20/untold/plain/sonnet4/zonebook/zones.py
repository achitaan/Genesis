"""Zones and the reading of zone files."""
import os

import lexer
import names
import records
from errors import InputError, Invalid, require

FOLDER = 'zones'


class Zone:
    def __init__(self, name, found=()):
        self.name = name
        self.apex = name + '.'
        self.records = {}  # Record.key -> Record
        for record in found:
            self.records.setdefault(record.key, record)

    def copy(self):
        return Zone(self.name, self.records.values())

    def by_owner(self):
        owners = {}
        for record in self.records.values():
            owners.setdefault(record.owner, []).append(record)
        return owners

    def soa(self):
        """The SOA record, or None unless there is exactly one, at the apex."""
        found = [r for r in self.records.values() if r.type == 'SOA']
        if len(found) == 1 and found[0].owner == self.apex:
            return found[0]
        return None


class Reader:
    """The state that lines of a zone file pass on to later ones."""

    def __init__(self, apex):
        self.apex = apex
        self.origin = apex
        self.default_ttl = None
        self.owner = None

    def read(self, entry):
        """Return the record of an entry, or None for a directive."""
        fields = list(entry.fields)
        if entry.directive and not fields[0].quoted and fields[0].text in ('$ORIGIN', '$TTL'):
            require(len(fields) == 2 and not fields[1].quoted)
            word = fields[1].text
            if fields[0].text == '$TTL':
                self.default_ttl = records.time(word)
            else:
                require(word.endswith('.'))
                self.origin = names.complete(word, None)
            return None
        if entry.indented:
            require(self.owner is not None)
        else:
            owner = fields.pop(0)
            require(not owner.quoted)
            self.owner = names.complete(owner.text, self.origin, wildcard=True)
        require(names.within(self.owner, self.apex))
        ttl = self.default_ttl
        if fields and fields[0].text[:1].isdigit():
            require(not fields[0].quoted)
            ttl = records.time(fields.pop(0).text)
        require(fields and ttl is not None)
        kind = records.record_type(fields[0])
        data = records.parse_data(kind, fields[1:], self.origin)
        return records.Record(self.owner, ttl, kind, data)


def parse(name, text):
    """The zone, or raise lexer.LineError."""
    reader = Reader(name + '.')
    found = []
    for entry in lexer.entries(text):
        try:
            record = reader.read(entry)
        except Invalid:
            raise lexer.LineError(entry.line)
        if record:
            found.append(record)
    return Zone(name, found)


def path_of(name):
    return os.path.join(FOLDER, name + '.zone')


def load_all():
    """Return ({name: Zone} of the readable ones, {name: bad line} of the others)."""
    if not os.path.isdir(FOLDER):
        raise InputError('there is no folder zones')
    good, bad = {}, {}
    for file_name in os.listdir(FOLDER):
        if not file_name.endswith('.zone') or file_name.startswith('.'):
            continue
        name = file_name[:-len('.zone')]
        try:
            with open(path_of(name), 'rb') as file:
                text = file.read().decode('latin-1')
            good[name] = parse(name, text)
        except OSError:
            bad[name] = 1
        except lexer.LineError as error:
            bad[name] = error.line
    return good, bad


def load_readable():
    good, bad = load_all()
    if bad:
        raise InputError('unreadable zone ' + min(bad))
    return good
