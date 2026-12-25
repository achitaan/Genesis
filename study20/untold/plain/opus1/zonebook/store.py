"""The files in the current folder: zones, their histories, CHANGES."""

import os

from errors import InputError, Unreadable
from zone import parse_zone

ZONES = "zones"
HISTORY = "history"
SUFFIX = ".zone"


def zone_names():
    """The names of all zones that have a file, in ASCII order."""
    try:
        return sorted(name[:-len(SUFFIX)] for name in os.listdir(ZONES)
                      if name.endswith(SUFFIX) and name != SUFFIX)
    except OSError:
        raise InputError("no folder " + ZONES)


def load_zones():
    """Returns ({name: zone}, {name: number of the unreadable line})."""
    zones, unreadable = {}, {}
    for name in zone_names():
        try:
            zones[name] = parse_zone(name, read_text(_zone_path(name)))
        except Unreadable as error:
            unreadable[name] = error.line
    return zones, unreadable


def load_readable_zones():
    zones, unreadable = load_zones()
    for name, line in unreadable.items():
        raise InputError("%s: unreadable line %d" % (name, line))
    return zones


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as handle:
            return handle.read()
    except (OSError, ValueError):
        raise InputError("cannot read " + path)


def save_zone(zone):
    _write(_zone_path(zone.name), "w", zone.text())


def append_history(name, lines):
    os.makedirs(HISTORY, exist_ok=True)
    _write(os.path.join(HISTORY, name + ".log"), "a", "".join(line + "\n" for line in lines))


def _zone_path(name):
    return os.path.join(ZONES, name + SUFFIX)


def _write(path, mode, text):
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="\n") as handle:
        handle.write(text)
