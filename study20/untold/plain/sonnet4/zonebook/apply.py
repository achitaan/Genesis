"""The apply command."""
import os

import changes
import checks
import records
import zones
from errors import InputError

HISTORY = 'history'


def new_serial(zone):
    """Raise the serial; return (old, new)."""
    soa = zone.soa()
    old = soa.data[2]
    new = (old + 1) % 4294967296
    del zone.records[soa.key]
    soa = records.Record(soa.owner, soa.ttl, soa.type, soa.data[:2] + (new,) + soa.data[3:])
    zone.records[soa.key] = soa
    return old, new


def difference(before, after):
    def lines(zone):
        return [r.text() for r in records.canonical(zone.records.values()) if r.type != 'SOA']
    old, new = lines(before), lines(after)
    return (['- ' + line for line in old if line not in set(new)]
            + ['+ ' + line for line in new if line not in set(old)])


def read_history(path):
    if not os.path.exists(path):
        return b''
    with open(path, 'rb') as file:
        return file.read()


def write_files(contents):
    """Write all files, preparing every one before any is replaced."""
    prepared = []
    try:
        os.makedirs(HISTORY, exist_ok=True)
        for path, data in contents:
            folder, name = os.path.split(path)
            temporary = os.path.join(folder, '.%s.tmp' % name)
            prepared.append((temporary, path))
            with open(temporary, 'wb') as file:
                file.write(data)
        for temporary, path in prepared:
            os.replace(temporary, path)
    finally:
        for temporary, _ in prepared:
            if os.path.exists(temporary):
                os.remove(temporary)


def apply(changes_path, dry_run):
    """Return (the lines to print, the exit status)."""
    old = zones.load_readable()
    try:
        with open(changes_path, 'rb') as file:
            text = file.read().decode('latin-1')
    except OSError:
        raise InputError('cannot read ' + changes_path)
    operations = changes.parse(text, old)

    new = {name: zone.copy() for name, zone in old.items()}
    try:
        changes.perform(new, operations)
    except changes.Refused as refusal:
        return ['line %d: refused' % refusal.args[0]], 1
    changed = sorted(name for name in new
                     if set(new[name].records.values()) != set(old[name].records.values()))
    if not changed:
        return ['nothing changed'], 0
    errors = [line for error, line in checks.findings(new, {}, changed) if error]
    if errors:
        return errors + ['refused'], 1

    output, contents = [], []
    try:
        for name in changed:
            first, second = new_serial(new[name])
            block = difference(old[name], new[name])
            output += ['%s %d -> %d' % (name, first, second)] + block
            zone_text = ''.join(r.text() + '\n'
                                for r in records.canonical(new[name].records.values()))
            entry = ''.join(line + '\n' for line in ['change %d %d' % (first, second)] + block)
            log = os.path.join(HISTORY, name + '.log')
            contents.append((zones.path_of(name), zone_text.encode('latin-1')))
            contents.append((log, read_history(log) + entry.encode('latin-1')))
        if not dry_run:
            write_files(contents)
    except OSError as error:
        raise InputError('cannot write: %s' % error)
    return output, 0
