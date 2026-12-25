"""Reading zone files."""
import lexer
import names
import records
from errors import Invalid


class Unreadable(Exception):
    def __init__(self, line):
        super().__init__(line)
        self.line = line


def entries(text):
    """Yields (line number, first character of that line, fields) for each entry."""
    fields = []
    depth = 0
    start = None
    first_char = ""
    for number, line in enumerate(lexer.lines_of(text), 1):
        try:
            for token in lexer.scan(line):
                if start is None:
                    start, first_char = number, line[0]
                if token == "(":
                    if depth:
                        raise Invalid("( inside ( )")
                    depth = 1
                elif token == ")":
                    if not depth:
                        raise Invalid(") without (")
                    depth = 0
                else:
                    fields.append(token)
        except Invalid:
            raise Unreadable(start or number)
        if start is not None and not depth:
            if fields:
                yield start, first_char, fields
            fields, start = [], None
    if depth:
        raise Unreadable(start)


class Parser:
    def __init__(self, zone):
        self.apex = zone + "."
        self.origin = self.apex
        self.default_ttl = None
        self.owner = None
        self.records = {}  # records.key -> Record

    def entry(self, first_char, fields):
        first = fields[0]
        indented = first_char in lexer.BLANKS
        if first_char == "$" and first.text in ("$ORIGIN", "$TTL"):
            self.directive(first.text, fields[1:])
            return
        if not indented:
            if first.quoted:
                raise Invalid("quoted owner")
            self.owner = names.resolve(first.text, self.origin, wildcard=True)
            fields = fields[1:]
        if self.owner is None or not names.at_or_below(self.owner, self.apex):
            raise Invalid("bad owner")
        ttl = self.default_ttl
        if fields and fields[0].text[:1].isdigit():
            if fields[0].quoted:
                raise Invalid("quoted TTL")
            ttl = names.time(fields[0].text)
            fields = fields[1:]
        if not fields or ttl is None:
            raise Invalid("no type or no TTL")
        kind = records.parse_type(fields[0])
        record = records.Record(self.owner, ttl, kind,
                                records.parse_data(kind, fields[1:], self.origin))
        self.records.setdefault(records.key(record), record)

    def directive(self, word, fields):
        if len(fields) != 1 or fields[0].quoted:
            raise Invalid("bad directive")
        if word == "$ORIGIN":
            self.origin = names.complete(fields[0].text)
        else:
            self.default_ttl = names.time(fields[0].text)


def parse(zone, text):
    """The records of a zone as a list; raises Unreadable."""
    parser = Parser(zone)
    for line, first_char, fields in entries(text):
        try:
            parser.entry(first_char, fields)
        except Invalid:
            raise Unreadable(line)
    return list(parser.records.values())
