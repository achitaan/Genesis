"""The folders zones and history."""
import os

import names
import records
import zonefile
from errors import Invalid, UsageError


def read_text(path):
    try:
        with open(path, "rb") as handle:
            return handle.read().decode("latin-1")
    except (OSError, ValueError):
        raise UsageError("cannot read %s" % path)


def load_zones():
    """Returns (zone -> records, zone -> line of the first bad entry)."""
    if not os.path.isdir("zones"):
        raise UsageError("no folder zones")
    zones, unreadable = {}, {}
    for entry in os.listdir("zones"):
        zone = entry[:-len(".zone")]
        if not entry.endswith(".zone"):
            continue
        try:
            names.complete(zone + ".")
        except Invalid:
            continue
        try:
            zones[zone] = zonefile.parse(zone, read_text(os.path.join("zones", entry)))
        except zonefile.Unreadable as error:
            unreadable[zone] = error.line
    return zones, unreadable


def save_zone(zone, found, change_block):
    """Replaces the zone file and appends to the history."""
    path = os.path.join("zones", zone + ".zone")
    temporary = path + ".new"
    os.makedirs("history", exist_ok=True)
    with open(os.path.join("history", zone + ".log"), "a", encoding="latin-1",
              newline="") as log:
        with open(temporary, "w", encoding="latin-1", newline="") as handle:
            for record in records.ordered(found):
                handle.write(records.canonical(record) + "\n")
        os.replace(temporary, path)
        log.write("".join(line + "\n" for line in change_block))
