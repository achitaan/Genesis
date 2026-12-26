"""The files of the current folder."""
import os

import zonefile
from errors import InputError

ZONES = "zones"
HISTORY = "history"


def read(path):
    try:
        with open(path, encoding="latin-1") as handle:
            return handle.read()
    except (OSError, ValueError):
        raise InputError("cannot read %s" % path)


def zone_path(name):
    return os.path.join(ZONES, name + ".zone")


def load_zones():
    """-> (name -> Zone, name -> first bad line), both for all zone files."""
    if not os.path.isdir(ZONES):
        raise InputError("no folder zones")
    good, bad = {}, {}
    for file in sorted(os.listdir(ZONES)):
        if not file.endswith(".zone"):
            continue
        name = file[:-len(".zone")]
        zone, line = zonefile.parse(name, read(os.path.join(ZONES, file)))
        if zone is None:
            bad[name] = line
        else:
            good[name] = zone
    return good, bad


def save(changes):
    """changes: [(zone, history block)]; write zone files and append histories."""
    temporaries = []
    try:
        os.makedirs(HISTORY, exist_ok=True)
        for zone, _ in changes:
            path = zone_path(zone.name)
            temporaries.append((path + ".new", path))
            with open(path + ".new", "w", encoding="latin-1") as handle:
                handle.write(zonefile.render(zone))
        for zone, block in changes:
            log = os.path.join(HISTORY, zone.name + ".log")
            with open(log, "a", encoding="latin-1") as handle:
                handle.write("".join(line + "\n" for line in block))
        for temporary, path in temporaries:
            os.replace(temporary, path)
    except OSError as error:
        for temporary, _ in temporaries:
            if os.path.exists(temporary):
                os.remove(temporary)
        raise InputError("cannot write: %s" % error)
