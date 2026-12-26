"""The subtitle bench of a film club: python3 subtitles.py COMMAND [OPTION...] FILE..."""
import os
import re
import sys
from dataclasses import dataclass

FORMATS = ('srt', 'vtt')
KINDS = ('order', 'overlap', 'short', 'fast', 'long', 'empty')
# option -> 'flag', 'value' (the last counts) or 'repeat'
COMMANDS = {
    'check': {'--max-line': 'value', '--max-rate': 'value', '--min-time': 'value',
              '--ignore': 'repeat'},
    'shift': {'--by': 'value', '--from': 'value', '--until': 'value', '--out': 'value',
              '--in-place': 'flag', '--to': 'value'},
    'stretch': {'--pair': 'repeat', '--out': 'value', '--in-place': 'flag', '--to': 'value'},
    'join': {'--output': 'value', '--length': 'repeat'},
    'split': {'--at': 'repeat', '--keep-times': 'flag', '--out': 'value', '--to': 'value'},
}
FOLDER_COMMANDS = ('check', 'shift', 'stretch')


class UsageError(Exception):
    pass


class Unreadable(Exception):
    """A file that cannot be read (line None) or is faulty."""

    def __init__(self, line=None):
        super().__init__(line)
        self.line = line


def need(condition, message='usage error'):
    if not condition:
        raise UsageError(message)


@dataclass
class Cue:
    start: int  # ms
    end: int
    text: list


# Times

def milliseconds(hours, minutes, seconds, fraction):
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(fraction)


def parse_time(word):
    """A TIME of the command line."""
    match = re.fullmatch(r'([0-9]+)((?::[0-5][0-9]){0,2})(?:[.,]([0-9]{1,3}))?', word)
    need(match, 'wrong time ' + word)
    seconds = int(match[1])
    for part in match[2].split(':')[1:]:
        seconds = seconds * 60 + int(part)
    return seconds * 1000 + int((match[3] or '').ljust(3, '0'))


def show_time(ms, separator=','):
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return '%02d:%02d:%02d%s%03d' % (hours, minutes, seconds, separator, ms)


# Reading

SRT_TIME = r'([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})'
SRT_TIMING = re.compile(SRT_TIME + ' --> ' + SRT_TIME)
VTT_TIME = r'(?:([0-9]{2,}):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})'
VTT_TIMING = re.compile(VTT_TIME + ' --> ' + VTT_TIME + r'(?:[ \t].*)?', re.DOTALL)


def split_lines(content):
    parts = content.split('\n')
    if parts[-1] == '':
        parts.pop()
    return [(p[:-1] if p.endswith('\r') else p).rstrip(' \t') for p in parts]


def split_blocks(lines, first):
    """Yield (number of the first line, lines) from the index `first` on."""
    block = []
    for index in range(first, len(lines)):
        if lines[index]:
            block.append(lines[index])
        elif block:
            yield index - len(block) + 1, block
            block = []
    if block:
        yield len(lines) - len(block) + 1, block


def make_cue(pattern, number, line, text):
    match = pattern.fullmatch(line)
    if not match:
        raise Unreadable(number)
    values = [v or '0' for v in match.groups()]
    start, end = milliseconds(*values[:4]), milliseconds(*values[4:])
    if end < start:
        raise Unreadable(number)
    return Cue(start, end, text)


def parse_srt(lines):
    cues = []
    for number, block in split_blocks(lines, 0):
        if not re.fullmatch(r'[0-9]+', block[0]) or len(block) < 2:
            raise Unreadable(number)
        cues.append(make_cue(SRT_TIMING, number + 1, block[1], block[2:]))
    return cues


def parse_vtt(lines):
    if not lines or not re.fullmatch(r'WEBVTT(?:[ \t].*)?', lines[0], re.DOTALL):
        raise Unreadable(1)
    first = 1
    while first < len(lines) and lines[first]:
        first += 1
    cues = []
    for number, block in split_blocks(lines, first):
        if '-->' not in block[0]:
            if re.split(r'[ \t]+', block[0].lstrip(' \t'))[0] in ('NOTE', 'STYLE', 'REGION'):
                continue
            if len(block) < 2:
                raise Unreadable(number)
            number, block = number + 1, block[1:]
        cues.append(make_cue(VTT_TIMING, number, block[0], block[1:]))
    return cues


def read_cues(path):
    try:
        if not os.path.isfile(path):
            raise Unreadable()
        with open(path, 'rb') as file:
            content = file.read().decode('utf-8', 'surrogateescape')
    except (OSError, ValueError):
        raise Unreadable()
    parse = parse_srt if path.endswith('.srt') else parse_vtt
    return parse(split_lines(content))


def read_all(paths):
    """The cues of every file, or print what is wrong and return None."""
    result, wrong = [], []
    for path in paths:
        try:
            result.append(read_cues(path))
        except Unreadable as error:
            if error.line is None:
                wrong.append('%s: cannot be read' % path)
            else:
                wrong.append('%s: line %d: not understood' % (path, error.line))
    for line in wrong:
        print(line)
    return None if wrong else result


# Writing

def render(cues, form):
    cues = sorted(cues, key=lambda c: c.start)
    separator = ',' if form == 'srt' else '.'
    blocks = []
    for number, cue in enumerate(cues, 1):
        head = [str(number)] if form == 'srt' else []
        times = '%s --> %s' % (show_time(cue.start, separator), show_time(cue.end, separator))
        blocks.append(''.join(line + '\n' for line in head + [times] + cue.text))
    if form == 'srt':
        return '\n'.join(blocks)
    return 'WEBVTT\n' + ''.join('\n' + block for block in blocks)


def check_folder(folder):
    """The folder, or its nearest existing ancestor, must be a folder."""
    while folder and not os.path.exists(folder) and not os.path.islink(folder):
        folder = os.path.dirname(folder)
    need(not folder or os.path.isdir(folder), 'not a folder: ' + folder)


def write_all(outputs):
    """Write [(path, cues)] and report each."""
    for path, _ in outputs:
        need(not os.path.isdir(path), 'a folder is in the way: ' + path)
    try:
        for path, cues in outputs:
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            data = render(cues, path[-3:]).encode('utf-8', 'surrogateescape')
            with open(path, 'wb') as file:
                file.write(data)
            print('wrote %s (%d cues)' % (path, len(cues)))
    except OSError as error:
        raise UsageError('cannot write: %s' % error)


# The command line

def parse_arguments(arguments):
    need(arguments and arguments[0] in COMMANDS, 'unknown or missing command')
    command = arguments[0]
    known = COMMANDS[command]
    options, files = {}, []
    rest = iter(arguments[1:])
    for argument in rest:
        if not argument.startswith('-'):
            files.append(argument)
            continue
        need(argument in known, 'unknown option ' + argument)
        if known[argument] == 'flag':
            options[argument] = True
            continue
        value = next(rest, None)
        need(value is not None, 'missing value for ' + argument)
        if known[argument] == 'repeat':
            options.setdefault(argument, []).append(value)
        else:
            options[argument] = value
    need(files, 'no FILE')
    return command, options, files


def check_names(command, files):
    for path in files:
        if command in FOLDER_COMMANDS and os.path.isdir(path):
            continue
        need(path.endswith(('.srt', '.vtt')), 'wrong ending: ' + path)


def expand(files):
    """Put the files of folders in their place; unlistable folders stay."""
    result = []
    for path in files:
        if not os.path.isdir(path):
            result.append(path)
            continue
        try:
            names = sorted(os.listdir(path))
        except OSError:
            result.append(path)
            continue
        base = path.rstrip('/')
        result += [base + '/' + name for name in names
                   if name.endswith(('.srt', '.vtt')) and os.path.isfile(base + '/' + name)]
    return result


def new_name(path, form):
    name = os.path.basename(path)
    return name[:-3] + form if form else name


def check_distinct(paths):
    normal = [os.path.normpath(p) for p in paths]
    need(len(set(normal)) == len(normal), 'two files would be written to the same PATH')


def output_options(options):
    """Check --out and --to; return (folder or None, format or None)."""
    folder, form = options.get('--out'), options.get('--to')
    if folder is not None:
        need(folder, 'empty DIR')
        check_folder(folder)
        folder = folder.rstrip('/')
    need(form is None or form in FORMATS, 'wrong --to')
    return folder, form


def targets(options, files):
    """For shift and stretch: the files read and the paths to write."""
    need(('--out' in options) != ('--in-place' in options),
         'exactly one of --out and --in-place is needed')
    need('--in-place' not in options or '--to' not in options, '--to needs --out')
    folder, form = output_options(options)
    files = expand(files)
    if folder is None:
        paths = files
    else:
        paths = [folder + '/' + new_name(f, form) for f in files]
    check_distinct(paths)
    return files, paths


# The commands

def problems_of(cues, limits):
    """Yield (number, cue, kind, detail)."""
    previous = None
    for number, cue in enumerate(cues, 1):
        duration = cue.end - cue.start
        characters = sum(map(len, cue.text))
        longest = max(map(len, cue.text), default=0)
        if previous and cue.start < previous.start:
            yield number, cue, 'order', None
        elif previous and cue.start < previous.end:
            yield number, cue, 'overlap', '%d ms' % (previous.end - cue.start)
        if duration < limits['--min-time']:
            yield number, cue, 'short', '%d ms' % duration
        if characters and (duration == 0 or characters * 1000 > limits['--max-rate'] * duration):
            yield number, cue, 'fast', '%d characters in %d ms' % (characters, duration)
        if longest > limits['--max-line']:
            yield number, cue, 'long', '%d characters' % longest
        if not cue.text:
            yield number, cue, 'empty', None
        previous = cue


def check(options, files):
    limits = {'--max-line': 42, '--max-rate': 20, '--min-time': 500}
    for name in limits:
        if name in options:
            need(re.fullmatch(r'[0-9]+', options[name]), 'wrong value for ' + name)
            limits[name] = int(options[name])
    ignored = options.get('--ignore', [])
    need(all(kind in KINDS for kind in ignored), 'wrong KIND')
    files = expand(files)
    all_cues = read_all(files)
    if all_cues is None:
        return 3
    cue_count = problem_count = 0
    for path, cues in zip(files, all_cues):
        found = 0
        for number, cue, kind, detail in problems_of(cues, limits):
            if kind in ignored:
                continue
            found += 1
            print('%s: cue %d at %s: %s%s' % (
                path, number, show_time(cue.start), kind, ', ' + detail if detail else ''))
        print('%s: %d cues, %d problems' % (path, len(cues), found))
        cue_count += len(cues)
        problem_count += found
    print('total: %d files, %d cues, %d problems' % (len(files), cue_count, problem_count))
    return 1 if problem_count else 0


def retime(files, paths, change):
    """Apply change(cue) -> (start, end) or None to all cues and write them."""
    all_cues = read_all(files)
    if all_cues is None:
        return 3
    outputs = []
    for path, cues in zip(paths, all_cues):
        kept = []
        for cue in cues:
            times = change(cue)
            if times is not None:
                start, end = times
                if start < 0:
                    if end <= 0:
                        continue
                    start = 0
                cue = Cue(start, end, cue.text)
            kept.append(cue)
        outputs.append((path, kept))
    write_all(outputs)
    return 0


def shift(options, files):
    need('--by' in options, '--by is needed')
    word = options['--by']
    sign = -1 if word.startswith('-') else 1
    offset = sign * parse_time(word[1:] if word[:1] in ('+', '-') else word)
    first = parse_time(options['--from']) if '--from' in options else None
    last = parse_time(options['--until']) if '--until' in options else None
    files, paths = targets(options, files)

    def change(cue):
        if (first is not None and cue.start < first) or (last is not None and cue.start >= last):
            return None
        return cue.start + offset, cue.end + offset

    return retime(files, paths, change)


def stretch(options, files):
    words = options.get('--pair', [])
    need(len(words) == 2, '--pair is needed exactly twice')
    pairs = []
    for word in words:
        parts = word.split('=')
        need(len(parts) == 2, 'wrong pair ' + word)
        pairs.append((parse_time(parts[0]), parse_time(parts[1])))
    (old1, new1), (old2, new2) = sorted(pairs)
    need(old1 < old2 and new1 < new2, 'wrong pairs')
    files, paths = targets(options, files)
    width = old2 - old1

    def line(t):
        numerator = new1 * width + (t - old1) * (new2 - new1)
        return (2 * numerator + width) // (2 * width)

    return retime(files, paths, lambda cue: (line(cue.start), line(cue.end)))


def join(options, files):
    output = options.get('--output')
    need(output is not None, '--output is needed')
    need(output.endswith(('.srt', '.vtt')), 'wrong ending: ' + output)
    need(not os.path.isdir(output), '--output is a folder')
    check_folder(os.path.dirname(output))
    lengths = [parse_time(word) for word in options.get('--length', [])]
    need(len(files) >= 2, 'join needs two or more FILEs')
    need(len(lengths) < len(files), 'too many --length')
    all_cues = read_all(files)
    if all_cues is None:
        return 3
    joined, offset = [], 0
    for index, cues in enumerate(all_cues):
        joined += [Cue(c.start + offset, c.end + offset, c.text) for c in cues]
        if index < len(lengths):
            offset += lengths[index]
        else:
            offset += max((c.end for c in cues), default=0)
    write_all([(output, joined)])
    return 0


def piece(cues, begin, end, keep_times):
    """The cues between two cuts; end None is the end of all."""
    result = []
    base = 0 if keep_times else begin
    for cue in cues:
        starts_before = end is None or cue.start < end
        instant = cue.start == cue.end and cue.start >= begin
        if starts_before and (cue.end > begin or instant):
            stop = cue.end if end is None else min(cue.end, end)
            result.append(Cue(max(cue.start, begin) - base, stop - base, cue.text))
    return result


def split(options, files):
    need('--at' in options, '--at is needed')
    cuts = [parse_time(word) for word in options['--at']]
    need(all(cut > 0 for cut in cuts), '--at must be above 0')
    need('--out' in options, '--out is needed')
    folder, form = output_options(options)
    need(len(files) == 1, 'split takes one FILE')
    all_cues = read_all(files)
    if all_cues is None:
        return 3
    name = new_name(files[0], form)
    bounds = [0] + sorted(set(cuts)) + [None]
    outputs = []
    for number, (begin, end) in enumerate(zip(bounds, bounds[1:]), 1):
        path = '%s/%s-%d%s' % (folder, name[:-4], number, name[-4:])
        outputs.append((path, piece(all_cues[0], begin, end, '--keep-times' in options)))
    write_all(outputs)
    return 0


def main(arguments):
    sys.stdout.reconfigure(errors='surrogateescape')
    if hasattr(sys, 'set_int_max_str_digits'):
        sys.set_int_max_str_digits(0)
    try:
        command, options, files = parse_arguments(arguments)
        check_names(command, files)
        functions = {'check': check, 'shift': shift, 'stretch': stretch,
                     'join': join, 'split': split}
        return functions[command](options, files)
    except UsageError as error:
        print('subtitles: %s' % error, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
