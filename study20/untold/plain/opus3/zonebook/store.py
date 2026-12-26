"""The files: zones/ZONE.zone and history/ZONE.log in the current folder."""

import os

from syntax import UnreadableLine
from zone import parse_zone

ZONE_FOLDER = "zones"
HISTORY_FOLDER = "history"
SUFFIX = ".zone"


def read_text(path):
    # Line ends other than \n have no meaning; latin-1 accepts every byte.
    with open(path, encoding="latin-1", newline="") as file:
        return file.read()


def _zone_path(name):
    return os.path.join(ZONE_FOLDER, name + SUFFIX)


def read_zones():
    """Return the readable zones and, for the others, the number of the unreadable line.

    Both are dictionaries by name. Raise OSError if there is no folder zones.
    """
    zones, unreadable = {}, {}
    names = sorted(file[:-len(SUFFIX)] for file in os.listdir(ZONE_FOLDER)
                   if file.endswith(SUFFIX) and file != SUFFIX)
    for name in names:
        try:
            zones[name] = parse_zone(name, read_text(_zone_path(name)))
        except UnreadableLine as error:
            unreadable[name] = error.line
    return zones, unreadable


def write_zone(zone):
    with open(_zone_path(zone.name), "w", encoding="latin-1", newline="") as file:
        file.writelines(f"{record}\n" for record in zone.records())


def append_history(name, lines):
    os.makedirs(HISTORY_FOLDER, exist_ok=True)
    path = os.path.join(HISTORY_FOLDER, name + ".log")
    with open(path, "a", encoding="latin-1", newline="") as file:
        file.writelines(f"{line}\n" for line in lines)
