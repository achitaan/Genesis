"""The formats of the show command."""


def as_zone(name, records):
    return "".join("%s\n" % record for record in records)


def as_csv(name, records):
    def cell(text):
        if "," in text or '"' in text:
            return '"%s"' % text.replace('"', '""')
        return text

    lines = ["owner,ttl,type,data"]
    lines += ["%s,%d,%s,%s" % (record.owner, record.ttl, record.type, cell(record.data))
              for record in records]
    return "".join(line + "\n" for line in lines)


def as_json(name, records):
    def string(text):
        return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')

    items = ['{"owner": %s, "ttl": %d, "type": %s, "data": %s}' % (
        string(record.owner), record.ttl, string(record.type), string(record.data))
        for record in records]
    return '{"zone": %s, "records": [%s]}\n' % (string(name), ", ".join(items))


FORMATS = {"zone": as_zone, "csv": as_csv, "json": as_json}
