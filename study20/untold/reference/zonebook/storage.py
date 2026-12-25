"""The folders with zones and histories."""
import os

from zonefile import Unreadable, ZoneReader

ZONES = "zones"
HISTORY = "history"
SUFFIX = ".zone"


class Store:
    """All zones of the current folder; unreadable ones as {name: line number}."""

    def __init__(self):
        self.zones = {}
        self.unreadable = {}
        for entry in sorted(os.listdir(ZONES)):
            path = os.path.join(ZONES, entry)
            if not entry.endswith(SUFFIX) or not os.path.isfile(path):
                continue
            name = entry[:-len(SUFFIX)]
            try:
                self.zones[name] = ZoneReader(name).read(read_text(path))
            except Unreadable as error:
                self.unreadable[name] = error.line

    def names(self):
        return set(self.zones) | set(self.unreadable)


def read_text(path):
    with open(path, encoding="ascii", newline="\n") as handle:
        return handle.read()


def write_text(path, text):
    with open(path, "w", encoding="ascii", newline="\n") as handle:
        handle.write(text)


def save_zone(zone):
    write_text(os.path.join(ZONES, zone.name + SUFFIX),
               "".join("%s\n" % record for record in zone.sorted()))


def append_history(name, text):
    os.makedirs(HISTORY, exist_ok=True)
    with open(os.path.join(HISTORY, name + ".log"), "a", encoding="ascii", newline="\n") as log:
        log.write(text)
