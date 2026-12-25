"""The formats of show."""


def as_zone(name, found):
    return [r.text() for r in found]


def as_csv(name, found):
    def cell(value):
        if ',' in value or '"' in value:
            return '"%s"' % value.replace('"', '""')
        return value
    return ['owner,ttl,type,data'] + [
        ','.join((r.owner, str(r.ttl), r.type, cell(r.data_text()))) for r in found]


def as_json(name, found):
    def string(value):
        return '"%s"' % value.replace('\\', '\\\\').replace('"', '\\"')
    items = ', '.join(
        '{"owner": %s, "ttl": %d, "type": %s, "data": %s}' % (
            string(r.owner), r.ttl, string(r.type), string(r.data_text()))
        for r in found)
    return ['{"zone": %s, "records": [%s]}' % (string(name), items)]


FORMATS = {'zone': as_zone, 'csv': as_csv, 'json': as_json}
