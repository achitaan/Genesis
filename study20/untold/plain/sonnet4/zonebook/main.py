"""Look after name server zones: python3 zonebook/main.py COMMAND ..."""
import sys

sys.dont_write_bytecode = True

import apply
import checks
import formats
import names
import records
import zones
from errors import InputError, Invalid
from lookup import Server

# command -> (fewest, most arguments, {option: takes a value})
COMMANDS = {
    'check': (0, None, {}),
    'lookup': (1, 2, {}),
    'show': (1, 1, {'--type': True, '--format': True}),
    'apply': (1, 1, {'--dry-run': False}),
}


def usage(condition, message='usage error'):
    if not condition:
        raise InputError(message)


def parse_command_line(words):
    usage(words and words[0] in COMMANDS, 'unknown or missing command')
    command = words[0]
    fewest, most, known = COMMANDS[command]
    args, options = [], {}
    rest = iter(words[1:])
    for word in rest:
        if not word.startswith('--'):
            args.append(word)
            continue
        usage(word in known, 'unknown option ' + word)
        usage(word == '--type' or word not in options, 'option given twice: ' + word)
        value = True
        if known[word]:
            value = next(rest, None)
            usage(value is not None, 'missing value for ' + word)
        options.setdefault(word, []).append(value)
    usage(len(args) >= fewest and (most is None or len(args) <= most),
          'missing or extra arguments')
    return command, args, options


def parse_type(word):
    usage(word.upper() in records.TYPES, 'unknown type ' + word)
    return word.upper()


def check(args, options):
    good, bad = zones.load_all()
    known = set(good) | set(bad)
    usage(all(zone in known for zone in args), 'no such zone')
    found = checks.findings(good, bad, set(args) or known)
    errors = sum(1 for error, _ in found if error)
    lines = [line for _, line in found]
    lines.append('%d errors, %d warnings' % (errors, len(found) - errors))
    return lines, 1 if errors else 0


def lookup(args, options):
    try:
        word = args[0] if args[0].endswith('.') else args[0] + '.'
        name = names.complete(word, None)
    except Invalid:
        raise InputError('wrong name ' + args[0])
    kind = parse_type(args[1]) if len(args) > 1 else 'A'
    server = Server(zones.load_readable().values())
    found, result = server.lookup(name, kind)
    return [r.text() for r in found] + ['result: ' + result], 0 if result == 'ok' else 1


def show(args, options):
    types = [parse_type(word) for word in options.get('--type', [])]
    style = options.get('--format', ['zone'])[0]
    usage(style in formats.FORMATS, 'unknown format ' + style)
    all_zones = zones.load_readable()
    usage(args[0] in all_zones, 'no such zone')
    found = records.canonical(r for r in all_zones[args[0]].records.values()
                              if not types or r.type in types)
    return formats.FORMATS[style](args[0], found), 0


def apply_changes(args, options):
    return apply.apply(args[0], '--dry-run' in options)


ACTIONS = {'check': check, 'lookup': lookup, 'show': show, 'apply': apply_changes}


def main():
    try:
        command, args, options = parse_command_line(sys.argv[1:])
        lines, status = ACTIONS[command](args, options)
    except InputError as error:
        print('zonebook: %s' % error, file=sys.stderr)
        return 2
    data = ''.join(line + '\n' for line in lines)
    sys.stdout.buffer.write(data.encode('latin-1', 'replace'))
    return status


if __name__ == '__main__':
    sys.exit(main())
