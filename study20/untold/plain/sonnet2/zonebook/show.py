"""The formats of show."""
from records import order

FORMATS = ("zone", "csv", "json")


def _csv_cell(text):
    if "," in text or '"' in text:
        return '"%s"' % text.replace('"', '""')
    return text


def _json_string(text):
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')


def render(zone, records, types, form):
    """The lines that show prints."""
    chosen = sorted((r for r in records if not types or r.type in types), key=order)
    if form == "zone":
        return [str(r) for r in chosen]
    if form == "csv":
        return ["owner,ttl,type,data"] + [
            "%s,%d,%s,%s" % (r.owner, r.ttl, r.type, _csv_cell(r.text)) for r in chosen]
    items = ", ".join(
        '{"owner": %s, "ttl": %d, "type": %s, "data": %s}' % (
            _json_string(r.owner), r.ttl, _json_string(r.type), _json_string(r.text))
        for r in chosen)
    return ['{"zone": %s, "records": [%s]}' % (_json_string(zone), items)]
