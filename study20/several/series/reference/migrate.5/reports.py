"""Showing a list of changes to people and to programs."""

import json

from changes import ADD, ALTER, DROP, RENAME
from dialects import DIALECTS

SIGNS = {ADD: "+", DROP: "-", RENAME: "~", ALTER: "*"}
JOINTS = {ADD: "", DROP: "", RENAME: " -> ", ALTER: ": "}


def text(changes, dialect=None):
    lines = [f"{SIGNS[c.action]} {c.what} {c.name}{': ' if c.what == 'key' else JOINTS[c.action]}"
             f"{c.detail}" for c in changes]
    return lines or ["no changes"]


def json_list(changes, dialect=None):
    data = [{"action": c.action, "what": c.what, "name": c.name, "detail": c.detail}
            for c in changes]
    return json.dumps(data, indent=2).split("\n")


def sql(changes, dialect):
    return DIALECTS[dialect].script(changes)


REPORTS = {"text": text, "sql": sql, "json": json_list}
