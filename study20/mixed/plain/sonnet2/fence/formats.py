"""csv and json forms of a report; the text form is made by each command.

A record is a dict whose keys are in the order of the heading. Its values
are strings, numbers, booleans (`log`) or lists of numbers (`by` in audit).
"""
import json


def _csv_value(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return " ".join(map(str, value))
    return str(value)


def render(fmt, keys, records, text_lines):
    if fmt == "csv":
        lines = [",".join(keys)]
        lines += [",".join(_csv_value(r[k]) for k in keys) for r in records]
    elif fmt == "json":
        lines = [json.dumps(r, separators=(",", ":"), ensure_ascii=False)
                 for r in records]
    else:
        lines = text_lines
    return "".join(line + "\n" for line in lines)
