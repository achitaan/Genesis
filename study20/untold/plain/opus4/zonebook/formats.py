"""The formats in which records are shown."""


def format_zone(zone_name, records):
    return [str(record) for record in records]


def format_csv(zone_name, records):
    lines = ["owner,ttl,type,data"]
    for record in records:
        data = record.data
        if "," in data or '"' in data:
            data = '"' + data.replace('"', '""') + '"'
        lines.append("%s,%d,%s,%s" % (record.owner, record.ttl, record.type, data))
    return lines


def format_json(zone_name, records):
    items = ['{"owner": %s, "ttl": %d, "type": %s, "data": %s}' % (
        _json_string(record.owner), record.ttl, _json_string(record.type),
        _json_string(record.data)) for record in records]
    return ['{"zone": %s, "records": [%s]}' % (_json_string(zone_name), ", ".join(items))]


def _json_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


FORMATS = {"zone": format_zone, "csv": format_csv, "json": format_json}
