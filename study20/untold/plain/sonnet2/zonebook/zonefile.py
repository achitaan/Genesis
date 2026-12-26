"""Reading a zone file."""
import names
import records
from errors import Invalid
from lexer import split_lines, tokens
from names import require


class Unreadable(Exception):
    def __init__(self, line):
        super().__init__(line)
        self.line = line


def entries(content):
    """(line number, starts with a blank, fields) of every entry with fields."""
    fields, start, blank, depth = [], 0, False, 0
    for number, line in enumerate(split_lines(content), 1):
        if not depth:
            fields, start, blank = [], number, line[:1] in (" ", "\t")
        try:
            for token in tokens(line):
                if token == "(":
                    require(not depth)
                    depth = 1
                elif token == ")":
                    require(depth)
                    depth = 0
                else:
                    fields.append(token)
        except Invalid:
            raise Unreadable(start)
        if not depth and fields:
            yield start, blank, fields
    if depth:
        raise Unreadable(start)


class Reader:
    def __init__(self, zone):
        self.apex = zone + "."
        self.origin = self.apex
        self.default_ttl = None
        self.owner = None
        self.records = {}  # key -> Record

    def directive(self, fields):
        require(len(fields) == 2 and not fields[1].quoted)
        word = fields[1].text
        if fields[0].text == "$ORIGIN":
            self.origin = names.valid_name(word)
        else:
            self.default_ttl = names.time(word)

    def entry(self, blank, fields):
        first = fields[0]
        if not blank and not first.quoted and first.text in ("$ORIGIN", "$TTL"):
            self.directive(fields)
            return
        rest = list(fields)
        if blank:
            require(self.owner is not None)
        else:
            require(not first.quoted)
            self.owner = names.complete(rest.pop(0).text, self.origin, wildcard=True)
            require(names.is_within(self.owner, self.apex))
        ttl = self.default_ttl
        if rest and not rest[0].quoted and rest[0].text[:1].isdigit():
            ttl = names.time(rest.pop(0).text)
        require(ttl is not None and rest and not rest[0].quoted)
        rtype = records.parse_type(rest[0].text)
        data = records.parse_data(rtype, rest[1:], self.origin)
        record = records.Record(self.owner, ttl, rtype, data)
        self.records.setdefault(record.key, record)


def parse(zone, content):
    """The records of the zone; raises Unreadable."""
    reader = Reader(zone)
    for number, blank, fields in entries(content):
        try:
            reader.entry(blank, fields)
        except Invalid:
            raise Unreadable(number)
    return list(reader.records.values())
