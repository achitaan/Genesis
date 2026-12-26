"""The formats of the command show. Each function takes records in order and
returns output lines."""


def zone_lines(_zone_name, records):
    return [str(record) for record in records]


def csv_lines(_zone_name, records):
    def quoted(text):
        return '"%s"' % text.replace('"', '""') if "," in text or '"' in text else text

    return ["owner,ttl,type,data"] + [
        "%s,%d,%s,%s" % (r.owner, r.ttl, r.type, quoted(r.data)) for r in records]


def json_lines(zone_name, records):
    def string(text):
        return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')

    items = ['{"owner": %s, "ttl": %d, "type": %s, "data": %s}'
             % (string(r.owner), r.ttl, string(r.type), string(r.data)) for r in records]
    return ['{"zone": %s, "records": [%s]}' % (string(zone_name), ", ".join(items))]


FORMATS = {"zone": zone_lines, "csv": csv_lines, "json": json_lines}
