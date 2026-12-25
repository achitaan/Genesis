"""The formats in which records are shown."""


def show_lines(zone, types, layout):
    """The records of the types (all if there are none) as lines."""
    records = [record for record in zone.records() if not types or record.type in types]
    return FORMATS[layout](zone, records)


def _zone_lines(_, records):
    return [str(record) for record in records]


def _csv_lines(_, records):
    return ["owner,ttl,type,data"] + [
        f"{record.owner},{record.ttl},{record.type},{_csv_cell(record.data)}" for record in records]


def _csv_cell(text):
    return '"' + text.replace('"', '""') + '"' if "," in text or '"' in text else text


def _json_lines(zone, records):
    # Not the module json: only \ and " are to be escaped.
    items = ", ".join(
        f'{{"owner": {_json_string(record.owner)}, "ttl": {record.ttl}, '
        f'"type": {_json_string(record.type)}, "data": {_json_string(record.data)}}}'
        for record in records)
    return [f'{{"zone": {_json_string(zone.name)}, "records": [{items}]}}']


def _json_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


FORMATS = {"zone": _zone_lines, "csv": _csv_lines, "json": _json_lines}
