"""The folders zones/ and history/."""
import os

import zonefile
from errors import InputError

FOLDER = "zones"
SUFFIX = ".zone"


def zone_path(zone):
    return os.path.join(FOLDER, zone + SUFFIX)


def read_text(path):
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "surrogateescape")


def load_all():
    """(zone -> records, zone -> line of the first unreadable entry)."""
    if not os.path.isdir(FOLDER):
        raise InputError("no folder zones")
    zones, unreadable = {}, {}
    for name in os.listdir(FOLDER):
        zone = name[:-len(SUFFIX)]
        path = os.path.join(FOLDER, name)
        if not name.endswith(SUFFIX) or not zone or zone.startswith(".") or not os.path.isfile(path):
            continue
        try:
            zones[zone] = zonefile.parse(zone, read_text(path))
        except zonefile.Unreadable as error:
            unreadable[zone] = error.line
        except OSError as error:
            raise InputError(str(error))
    return zones, unreadable


def load_readable():
    zones, unreadable = load_all()
    if unreadable:
        raise InputError("unreadable zone %s" % min(unreadable))
    return zones


def write_zone(zone, lines):
    with open(zone_path(zone), "wb") as handle:
        handle.write("".join(line + "\n" for line in lines).encode("utf-8", "surrogateescape"))


def append_history(zone, lines):
    os.makedirs("history", exist_ok=True)
    with open(os.path.join("history", zone + ".log"), "ab") as handle:
        handle.write("".join(line + "\n" for line in lines).encode("utf-8", "surrogateescape"))
