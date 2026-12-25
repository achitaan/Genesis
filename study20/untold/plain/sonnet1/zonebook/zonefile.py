"""Reading and writing the text of a zone file."""
import lexer
import names
import records
from errors import Invalid
from zone import Zone


class Parser:
    def __init__(self, zone_name):
        self.apex = zone_name + "."
        self.origin = self.apex
        self.ttl = None
        self.owner = None
        self.records = {}  # key -> Record, the first of equal ones

    def entry(self, indented, fields):
        first = fields[0]
        if not indented and not first.quoted and first.text in ("$ORIGIN", "$TTL"):
            words = lexer.words(fields)
            if len(words) != 2:
                raise Invalid("wrong number of words")
            if first.text == "$TTL":
                self.ttl = records.time(words[1])
            elif words[1].endswith("."):
                self.origin = names.complete(words[1], self.origin)
            else:
                raise Invalid("$ORIGIN needs a final dot")
            return
        self.record(indented, fields)

    def record(self, indented, fields):
        if not indented:
            owner = names.complete(lexer.words(fields[:1])[0], self.origin, wildcard=True)
            if not names.is_within(owner, self.apex):
                raise Invalid("owner outside the zone")
            self.owner, fields = owner, fields[1:]
        if self.owner is None:
            raise Invalid("no owner")
        ttl = self.ttl
        if fields and fields[0].text[:1].isdigit():
            ttl, fields = records.time(lexer.words(fields[:1])[0]), fields[1:]
        if ttl is None or not fields:
            raise Invalid("no TTL or no type")
        kind = records.type_name(lexer.words(fields[:1])[0])
        data = records.parse_data(kind, fields[1:], self.origin)
        record = records.Record(self.owner, ttl, kind, data)
        self.records.setdefault(record.key, record)


def parse(zone_name, text):
    """-> (Zone, None) or (None, number of the first bad line)."""
    parser = Parser(zone_name)
    try:
        for line, indented, fields in lexer.entries(text):
            try:
                parser.entry(indented, fields)
            except Invalid:
                return None, line
    except lexer.BadEntry as bad:
        return None, bad.line
    return Zone(zone_name, parser.records.values()), None


def render(zone):
    return "".join(str(record) + "\n" for record in sorted(zone.records, key=records.order))
