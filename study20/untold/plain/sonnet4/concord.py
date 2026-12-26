"""Look up words in a collection of texts: python3 concord.py COMMAND [PATTERN ...] [OPTIONS]"""
import bisect
import os
import re
import sys

WORD = r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*"
SPACE = ' \t\r\n'

# option -> (commands that have it, 'flag', 'one' or 'many')
OPTIONS = {
    '--text': ('lcphm', 'many'), '--group': ('lcphm', 'many'),
    '--case': ('lcphm', 'flag'), '--not': ('lm', 'many'),
    '--width': ('l', 'one'), '--sort': ('l', 'one'), '--limit': ('l', 'one'),
    '--stop': ('cph', 'many'), '--min': ('cph', 'one'), '--top': ('cph', 'one'),
    '--format': ('cph', 'one'), '--by-text': ('c', 'flag'),
    '--span': ('p', 'one'), '--length': ('h', 'one'), '--out': ('lcph', 'one'),
    '--into': ('m', 'one'), '--open': ('m', 'one'), '--close': ('m', 'one'),
    '--force': ('m', 'flag'),
}
COMMANDS = {'lines': 'l', 'count': 'c', 'pairs': 'p', 'phrases': 'h', 'mark': 'm'}
NUMBERS = {  # option -> (default, lowest, highest)
    '--width': (30, 0, 200), '--limit': (None, 1, None), '--min': (None, 1, None),
    '--top': (None, 1, None), '--span': (4, 1, 20), '--length': (3, 2, 9),
}


class Error(Exception):
    pass


def check(condition, message):
    if not condition:
        raise Error(message)


def parse_arguments(arguments):
    check(arguments and arguments[0] in COMMANDS, 'unknown or missing command')
    command = arguments[0]
    letter = COMMANDS[command]
    patterns, options = [], {}
    rest = iter(arguments[1:])
    for argument in rest:
        if not argument.startswith('--'):
            patterns.append(argument)
            continue
        check(argument in OPTIONS and letter in OPTIONS[argument][0],
              'unknown option ' + argument)
        kind = OPTIONS[argument][1]
        check(kind == 'many' or argument not in options, 'repeated option ' + argument)
        if kind == 'flag':
            options[argument] = True
            continue
        value = next(rest, None)
        check(value is not None, 'missing value for ' + argument)
        if kind == 'many':
            options.setdefault(argument, []).append(value)
        else:
            options[argument] = value

    for name, (default, low, high) in NUMBERS.items():
        if name in options:
            check(re.fullmatch(r'[0-9]+', options[name]), 'wrong value for ' + name)
            number = int(options[name].lstrip('0')[:18] or 0)
            check(number >= low and (high is None or number <= high),
                  'wrong value for ' + name)
            options[name] = number
        else:
            options[name] = default
    check(options.get('--sort', 'text') in ('text', 'left', 'right'), 'wrong --sort')
    check(options.get('--format', 'table') in ('table', 'csv'), 'wrong --format')
    check('--text' in options, '--text is needed')
    check(letter != 'm' or options.get('--into'), '--into is needed')
    if letter in 'lm':
        check(patterns, 'a PATTERN is needed')
    elif letter == 'p':
        check(len(patterns) == 1, 'exactly one PATTERN is needed')
    return command, patterns, options


def read_file(path):
    try:
        check(os.path.isfile(path), 'cannot read ' + path)
        with open(path, 'rb') as file:
            return file.read().decode('latin-1')
    except (OSError, ValueError):
        raise Error('cannot read ' + path)


# Group files

class Groups:
    def __init__(self, paths, fold):
        self.families = {}  # head -> set of words
        self.head_of = {}
        for path in paths:
            for line in read_file(path).split('\n'):
                if line.startswith('#') or not line.strip(SPACE):
                    continue
                match = re.fullmatch(r'(%s):(.*)' % WORD, line, re.DOTALL)
                check(match, 'malformed group file ' + path)
                words = [w for w in re.split(r'[ \t\r]+', match[2]) if w]
                check(words and all(re.fullmatch(WORD, w) for w in words),
                      'malformed group file ' + path)
                head = fold(match[1])
                check(head not in self.families, 'two lines for ' + head)
                family = {head} | {fold(w) for w in words}
                for word in family:
                    check(word not in self.head_of, 'word in two families: ' + word)
                    self.head_of[word] = head
                self.families[head] = family


# Patterns

def compile_pattern(pattern, groups, fold):
    """A list of predicates on folded words."""
    items = [item for item in pattern.split(' ') if item]
    check(items, 'empty pattern')
    result = []
    for item in items:
        if item.startswith('@'):
            head = fold(item[1:])
            check(head in groups.families, 'no family ' + item)
            result.append(groups.families[head].__contains__)
        else:
            check(re.fullmatch(r"[A-Za-z0-9'*?-]+", item), 'malformed pattern ' + pattern)
            regex = ''.join('.*' if c == '*' else '.' if c == '?' else re.escape(c)
                            for c in fold(item))
            # Runs of * are one, which keeps the matching quick.
            regex = re.sub(r'(?:\.\*)+', '.*', regex)
            result.append(re.compile(regex).fullmatch)
    return result


# Texts

class Text:
    def __init__(self, name, content, fold, groups):
        self.name = name
        self.content = content
        found = list(re.finditer(WORD, content))
        self.spans = [m.span() for m in found]
        self.raw = [m[0] for m in found]
        self.words = [fold(w) for w in self.raw]
        self.keys = [groups.head_of.get(w, w) for w in self.words]
        self.sentence = []
        number = 0
        for i, (start, _) in enumerate(self.spans):
            if i:
                gap = content[self.spans[i - 1][1]:start].replace('\r\n', '\n')
                if re.search(r'[.!?]|\n[ \t]*\n', gap):
                    number += 1
            self.sentence.append(number)

    def find(self, patterns):
        """The occurrences as (first word, number of words), in order."""
        found = set()
        for pattern in patterns:
            size = len(pattern)
            for i in range(len(self.words) - size + 1):
                if (self.sentence[i] == self.sentence[i + size - 1]
                        and all(fits(self.words[i + k]) for k, fits in enumerate(pattern))):
                    found.add((i, size))
        return sorted(found)

    def occurrences(self, patterns, excluded):
        barred = {self.sentence[i] for i, _ in self.find(excluded)}
        return [(i, n) for i, n in self.find(patterns) if self.sentence[i] not in barred]


def clean_name(path):
    while path.startswith('./'):
        path = path[2:]
    return path.rstrip('/') or '.'


def walk_error(error):
    raise Error('cannot read %s' % error.filename)


def collect_texts(paths, fold, groups):
    texts, seen = [], set()

    def add(path, name):
        content = read_file(path)
        status = os.stat(path)
        identity = (status.st_dev, status.st_ino)
        if identity not in seen:
            seen.add(identity)
            texts.append(Text(name, content, fold, groups))

    for path in paths:
        check(path, 'empty path')
        name = clean_name(path)
        if not os.path.isdir(path):
            add(path, name)
            continue
        found = []
        for folder, _, files in os.walk(path, onerror=walk_error):
            below = os.path.relpath(folder, path)
            for file in files:
                if file.endswith('.txt'):
                    relative = file if below == '.' else below + '/' + file
                    full = relative if name == '.' else name + '/' + relative
                    found.append((full, os.path.join(folder, file)))
        for full, real in sorted(found):
            add(real, full)
    check(texts, 'no text')
    return texts


# Commands

def lines_command(texts, patterns, excluded, options):
    width = options['--width']
    order = options.get('--sort', 'text')
    entries = []
    for t, text in enumerate(texts):
        occurrences = text.occurrences(patterns, excluded)
        if not occurrences:
            continue
        chunks = []  # (start in the text, start in the flat form)
        parts = []
        length = 0
        for match in re.finditer(r'[^ \t\r\n]+', text.content):
            chunks.append((match.start(), length))
            parts.append(match[0])
            length += len(match[0]) + 1
        flat = ' '.join(parts)
        starts = [c[0] for c in chunks]

        line, position = 1, 0
        for i, n in occurrences:
            start, end = text.spans[i][0], text.spans[i + n - 1][1]
            line += text.content.count('\n', position, start)
            position = start

            def flatten(offset):
                chunk = chunks[bisect.bisect_right(starts, offset) - 1]
                return chunk[1] + offset - chunk[0]

            a, b = flatten(start), flatten(end - 1) + 1
            shown = '%s:%d: %s[%s]%s' % (
                text.name, line, flat[max(0, a - width):a].rjust(width), flat[a:b],
                flat[b:b + width])

            def word(k):
                return text.words[k] if 0 <= k < len(text.words) else ''

            if order == 'left':
                key = (word(i - 1), word(i - 2), word(i - 3))
            elif order == 'right':
                key = (word(i + n), word(i + n + 1), word(i + n + 2))
            else:
                key = ()
            entries.append(((key, t, i, n), shown.rstrip(' ')))
    entries.sort()
    out = [shown for _, shown in entries[:options['--limit']]]
    out.append('%d occurrences' % len(entries))
    return out, not entries


def hundredths(numerator, denominator):
    value = (numerator * 200 + denominator) // (2 * denominator)
    return '%d.%02d' % divmod(value, 100)


def stop_words(options, fold):
    words = set()
    for path in options.get('--stop', []):
        words.update(fold(w) for w in re.split(r'[ \t\r\n]+', read_file(path)) if w)
    return words


def tabulate(rows, options):
    if options.get('--format') == 'csv':
        def cell(value):
            if ',' in value or '"' in value:
                return '"%s"' % value.replace('"', '""')
            return value
        return [','.join(map(cell, row)) for row in rows]
    widths = [max(len(row[c]) for row in rows) for c in range(len(rows[0]))]
    return ['  '.join([row[0].ljust(widths[0])]
                      + [v.rjust(w) for v, w in zip(row[1:], widths[1:])]).rstrip(' ')
            for row in rows]


def select(numbers, options, default_min):
    """The words or phrases of the rows, in order, from {entry: second column}."""
    least = options['--min'] or default_min
    chosen = sorted((entry for entry, n in numbers.items() if n >= least),
                    key=lambda entry: (-numbers[entry], entry))
    return chosen[:options['--top']]


def count_command(texts, patterns, options, stop):
    check(all(len(p) == 1 for p in patterns), 'count takes patterns of one item')
    size = sum(len(t.words) for t in texts)
    counts = {}  # word -> frequency in each text
    for t, text in enumerate(texts):
        if patterns:
            keys = [text.keys[i] for i, _ in text.find(patterns)]
        else:
            keys = text.keys
        for key in keys:
            counts.setdefault(key, [0] * len(texts))[t] += 1
    totals = {w: sum(c) for w, c in counts.items() if w not in stop}
    header = ['word', 'total', 'rate', 'texts']
    by_text = '--by-text' in options
    if by_text:
        header += [t.name for t in texts]
    rows = [header]
    for word in select(totals, options, 1):
        row = [word, str(totals[word]), hundredths(totals[word] * 1000, size),
               str(sum(1 for n in counts[word] if n))]
        if by_text:
            row += [str(n) for n in counts[word]]
        rows.append(row)
    return tabulate(rows, options), len(rows) == 1


def pairs_command(texts, patterns, options, stop):
    span = options['--span']
    near, total = {}, {}
    for text in texts:
        for key in text.keys:
            total[key] = total.get(key, 0) + 1
        occurrences = text.find(patterns)
        inside = {k for i, n in occurrences for k in range(i, i + n)}
        around = set()
        for i, n in occurrences:
            last = i + n - 1
            for k in range(max(0, i - span), i):
                if text.sentence[k] == text.sentence[i]:
                    around.add(k)
            for k in range(last + 1, min(len(text.words), last + span + 1)):
                if text.sentence[k] == text.sentence[last]:
                    around.add(k)
        for k in around - inside:
            near[text.keys[k]] = near.get(text.keys[k], 0) + 1
    size = sum(total.values())
    all_near = sum(near.values())
    shown = {w: n for w, n in near.items() if w not in stop}
    rows = [['word', 'near', 'total', 'ratio']]
    for word in select(shown, options, 2):
        rows.append([word, str(near[word]), str(total[word]),
                     hundredths(near[word] * size, all_near * total[word])])
    return tabulate(rows, options), len(rows) == 1


def phrases_command(texts, patterns, options, stop):
    length = options['--length']
    counts, places = {}, {}
    for t, text in enumerate(texts):
        if patterns:
            starts = set()
            for i, n in text.find(patterns):
                starts.update(range(max(0, i + n - length), i + 1))
        else:
            starts = range(len(text.words))
        for p in starts:
            last = p + length - 1
            if last >= len(text.words) or text.sentence[p] != text.sentence[last]:
                continue
            words = text.keys[p:last + 1]
            if words[0] in stop or words[-1] in stop:
                continue
            phrase = ' '.join(words)
            counts[phrase] = counts.get(phrase, 0) + 1
            places.setdefault(phrase, set()).add(t)
    rows = [['phrase', 'count', 'texts']]
    for phrase in select(counts, options, 2):
        rows.append([phrase, str(counts[phrase]), str(len(places[phrase]))])
    return tabulate(rows, options), len(rows) == 1


def marked_copy(text, occurrences, opening, closing):
    """Return (the marked content, the number of marks)."""
    pieces, position, free, marks = [], 0, 0, 0
    for i, n in sorted(occurrences, key=lambda o: (o[0], -o[1])):
        if i < free:
            continue
        free = i + n
        marks += 1
        start, end = text.spans[i][0], text.spans[i + n - 1][1]
        pieces += [text.content[position:start].encode('latin-1'), opening,
                   text.content[start:end].encode('latin-1'), closing]
        position = end
    pieces.append(text.content[position:].encode('latin-1'))
    return b''.join(pieces), marks


def check_target(target, force):
    """Make sure the file can be written, without changing anything."""
    if os.path.lexists(target):
        check(not os.path.isdir(target), 'a folder is in the way: ' + target)
        check(force, 'file exists: ' + target)
        check(os.access(target, os.W_OK), 'cannot write ' + target)
        return
    folder = os.path.dirname(target)
    while folder and not os.path.lexists(folder):
        folder = os.path.dirname(folder)
    folder = folder or '.'
    check(os.path.isdir(folder) and os.access(folder, os.W_OK | os.X_OK),
          'cannot write ' + target)


def mark_command(texts, patterns, excluded, options):
    into = options['--into']
    opening = os.fsencode(options.get('--open', '['))
    closing = os.fsencode(options.get('--close', ']'))
    copies, out, total = [], [], 0
    for text in texts:
        occurrences = text.occurrences(patterns, excluded)
        if not occurrences:
            continue
        content, marks = marked_copy(text, occurrences, opening, closing)
        target = os.path.join(into, text.name)
        check_target(target, '--force' in options)
        copies.append((target, content))
        out.append('%s: %d' % (text.name, marks))
        total += marks
    try:
        for target, content in copies:
            os.makedirs(os.path.dirname(target) or '.', exist_ok=True)
            with open(target, 'wb') as file:
                file.write(content)
    except (OSError, ValueError):
        raise Error('cannot write into ' + into)
    out.append('%d marks in %d texts' % (total, len(copies)))
    return out, not copies


def run(arguments):
    command, patterns, options = parse_arguments(arguments)
    fold = (lambda w: w) if '--case' in options else str.lower
    groups = Groups(options.get('--group', []), fold)
    compiled = [compile_pattern(p, groups, fold) for p in patterns]
    excluded = [compile_pattern(p, groups, fold) for p in options.get('--not', [])]
    stop = stop_words(options, fold)
    texts = collect_texts(options['--text'], fold, groups)

    if command == 'lines':
        out, empty = lines_command(texts, compiled, excluded, options)
    elif command == 'mark':
        out, empty = mark_command(texts, compiled, excluded, options)
    else:
        function = {'count': count_command, 'pairs': pairs_command,
                    'phrases': phrases_command}[command]
        out, empty = function(texts, compiled, options, stop)

    data = ''.join(line + '\n' for line in out).encode('utf-8', 'surrogateescape')
    if '--out' in options:
        try:
            with open(options['--out'], 'wb') as file:
                file.write(data)
        except (OSError, ValueError):
            raise Error('cannot write ' + options['--out'])
    else:
        sys.stdout.buffer.write(data)
    return 1 if empty else 0


def main():
    try:
        return run(sys.argv[1:])
    except Error as error:
        print('concord: %s' % error, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
