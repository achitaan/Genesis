"""The files in the current folder: zones and their histories."""
import os

from errors import InputError, UnreadableZone
from zone import parse_zone

ZONES_FOLDER = "zones"
HISTORY_FOLDER = "history"
ENDING = ".zone"


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="\n") as handle:
            return handle.read()
    except (OSError, ValueError):
        raise InputError()


def _write_text(path, text, mode):
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="\n") as handle:
        handle.write(text)


def load_zones():
    """Two dictionaries by zone name, in ASCII order of the names.

    The first has the Zones, the second the faulty line of unreadable ones.
    """
    try:
        files = os.listdir(ZONES_FOLDER)
    except OSError:
        raise InputError()
    names = sorted(name[:-len(ENDING)] for name in files if name.endswith(ENDING))
    zones, unreadable = {}, {}
    for name in names:
        try:
            zones[name] = parse_zone(name, read_text(_zone_path(name)))
        except UnreadableZone as error:
            unreadable[name] = error.line
    return zones, unreadable


def load_readable_zones():
    """Like load_zones, but an unreadable zone is an InputError."""
    zones, unreadable = load_zones()
    if unreadable:
        raise InputError()
    return zones


def save_zone(zone):
    _write_text(_zone_path(zone.name), zone.to_text(), "w")


def append_history(name, lines):
    os.makedirs(HISTORY_FOLDER, exist_ok=True)
    path = os.path.join(HISTORY_FOLDER, name + ".log")
    _write_text(path, "".join(line + "\n" for line in lines), "a")


def _zone_path(name):
    return os.path.join(ZONES_FOLDER, name + ENDING)
