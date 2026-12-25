"""The output formats of show."""
import records


def csv_cell(text):
    if "," in text or '"' in text:
        return '"%s"' % text.replace('"', '""')
    return text


def json_string(text):
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')


def render(zone, found, style):
    """The lines that show the records, which are in order."""
    if style == "zone":
        return [records.canonical(r) for r in found]
    if style == "csv":
        return ["owner,ttl,type,data"] + [
            "%s,%d,%s,%s" % (r.owner, r.ttl, r.type, csv_cell(records.data_text(r)))
            for r in found]
    items = ['{"owner": %s, "ttl": %d, "type": %s, "data": %s}' % (
        json_string(r.owner), r.ttl, json_string(r.type),
        json_string(records.data_text(r))) for r in found]
    return ['{"zone": %s, "records": [%s]}' % (json_string(zone), ", ".join(items))]
