"""Records: their data, canonical form and canonical order."""
import re
from dataclasses import dataclass, replace

import names
from errors import require

TYPES = ('SOA', 'NS', 'MX', 'A', 'TXT', 'CNAME')
TARGET_TYPES = ('NS', 'MX', 'CNAME')
UNITS = {'s': 1, 'm': 60, 'h': 3600, 'd': 86400, 'w': 604800}


def number(word, highest):
    require(re.fullmatch(r'[0-9]+', word))
    digits = word.lstrip('0') or '0'
    require(len(digits) <= len(str(highest)) and int(digits) <= highest)
    return int(digits)


def time(word):
    if re.fullmatch(r'[0-9]+', word):
        return number(word, 2147483647)
    require(re.fullmatch(r'(?:[0-9]+[smhdw])+', word))
    total = sum(number(count, 2147483647) * UNITS[unit]
                for count, unit in re.findall(r'([0-9]+)([smhdw])', word))
    require(total <= 2147483647)
    return total


def record_type(field):
    require(not field.quoted and field.text.upper() in TYPES)
    return field.text.upper()


def parse_data(kind, fields, origin):
    """The data of a record as a tuple."""
    if kind == 'TXT':
        require(fields and all(len(f.text) <= 255 for f in fields))
        return tuple(f.text for f in fields)
    require(not any(f.quoted for f in fields))
    words = [f.text for f in fields]
    if kind in ('NS', 'CNAME'):
        require(len(words) == 1)
        return (names.complete(words[0], origin),)
    if kind == 'MX':
        require(len(words) == 2)
        return (number(words[0], 65535), names.complete(words[1], origin))
    if kind == 'A':
        require(len(words) == 1)
        parts = words[0].split('.')
        require(len(parts) == 4 and all(re.fullmatch(r'0|[1-9][0-9]{0,2}', p) for p in parts))
        require(all(int(p) <= 255 for p in parts))
        return tuple(int(p) for p in parts)
    require(len(words) == 7)
    return (names.complete(words[0], origin), names.complete(words[1], origin),
            number(words[2], 4294967295), *(time(w) for w in words[3:]))


@dataclass(frozen=True)
class Record:
    owner: str
    ttl: int
    type: str
    data: tuple

    @property
    def key(self):
        """What makes records equal."""
        return (self.owner, self.type, self.data)

    @property
    def target(self):
        return self.data[-1] if self.type in TARGET_TYPES else None

    def with_target(self, target):
        return replace(self, data=self.data[:-1] + (target,))

    def data_text(self):
        if self.type == 'TXT':
            return ' '.join('"%s"' % text for text in self.data)
        if self.type == 'A':
            return '.'.join(map(str, self.data))
        return ' '.join(map(str, self.data))

    def text(self):
        return '%s %d %s %s' % (self.owner, self.ttl, self.type, self.data_text())

    def order(self):
        if self.type in ('A', 'MX'):
            data = self.data
        else:
            data = self.data_text()
        return (names.order(self.owner), TYPES.index(self.type), data)


def canonical(records):
    return sorted(records, key=Record.order)
