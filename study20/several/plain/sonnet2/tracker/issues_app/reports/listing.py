"""Lists of issues."""
from ..values import join
from .output import as_record, print_json


def table(issues):
    if issues:
        rows = [("ID", "PRI", "STATUS", "OWNER", "TITLE")]
        rows += [(str(i.id), str(i.priority), i.status, i.owner or "none", i.title)
                 for i in issues]
        widths = [max(len(row[column]) for row in rows) for column in range(4)]
        for row in rows:
            cells = [cell.ljust(width) for cell, width in zip(row, widths)]
            print("  ".join(cells + [row[4]]))
    print(f"{len(issues)} issues")


def _csv_field(value):
    if "," in value or '"' in value:
        return '"' + value.replace('"', '""') + '"'
    return value


def csv(issues):
    print("id,title,status,priority,owner,labels,needs,created,updated")
    for issue in issues:
        values = as_record(issue).values()
        print(",".join(
            _csv_field(join(value) if isinstance(value, list) else str(value))
            for value in values))


def as_json(issues):
    print_json([as_record(issue) for issue in issues])


FORMATS = {"table": table, "csv": csv, "json": as_json}
