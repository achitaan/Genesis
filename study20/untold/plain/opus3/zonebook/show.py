"""The formats in which a zone can be shown."""


def zone_lines(_, records):
    return [str(record) for record in records]


def csv_lines(_, records):
    return ["owner,ttl,type,data"] + [
        f"{record.owner},{record.ttl},{record.type},{_csv_cell(record.data)}"
        for record in records]


def json_lines(zone_name, records):
    items = ", ".join(
        f'{{"owner": {_json_string(record.owner)}, "ttl": {record.ttl}, '
        f'"type": {_json_string(record.type)}, "data": {_json_string(record.data)}}}'
        for record in records)
    return [f'{{"zone": {_json_string(zone_name)}, "records": [{items}]}}']


def _csv_cell(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def _json_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


FORMATS = {"zone": zone_lines, "csv": csv_lines, "json": json_lines}
