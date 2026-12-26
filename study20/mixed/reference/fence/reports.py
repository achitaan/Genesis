"""A report and its three formats."""
import json
from dataclasses import dataclass


@dataclass
class Report:
    fields: tuple           # the heading of csv and the keys of json
    rows: list              # tuples of str, int, bool or list
    lines: list             # the rows as text
    summary: str            # the last line of the text
    status: int = 0


def _cell(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return " ".join(map(str, value))
    return str(value)


def _text(report):
    return report.lines + [report.summary]


def _csv(report):
    return [",".join(report.fields)] + [",".join(map(_cell, row)) for row in report.rows]


def _json(report):
    return [json.dumps(dict(zip(report.fields, row)), separators=(",", ":"))
            for row in report.rows]


FORMATS = {"text": _text, "csv": _csv, "json": _json}


def render(report, form):
    return "".join(line + "\n" for line in FORMATS[form](report))
