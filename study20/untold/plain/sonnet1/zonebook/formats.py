"""The formats of show."""


def as_zone(zone_name, shown):
    return [str(record) for record in shown]


def as_csv(zone_name, shown):
    def cell(text):
        if "," in text or '"' in text:
            return '"%s"' % text.replace('"', '""')
        return text

    return ["owner,ttl,type,data"] + [
        "%s,%d,%s,%s" % (r.owner, r.ttl, r.type, cell(r.data_text())) for r in shown]


def as_json(zone_name, shown):
    def string(text):
        return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')

    items = ['{"owner": %s, "ttl": %d, "type": %s, "data": %s}' % (
        string(r.owner), r.ttl, string(r.type), string(r.data_text())) for r in shown]
    return ['{"zone": %s, "records": [%s]}' % (string(zone_name), ", ".join(items))]


FORMATS = {"zone": as_zone, "csv": as_csv, "json": as_json}
