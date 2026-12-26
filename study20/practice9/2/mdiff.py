"""mdiff: compare, patch and merge small documents held in one input stream.

Documents are written between "<<< name" and ">>>" lines. Commands:

    diff A B [context]     show a unified diff
    save P A B             keep the diff of A and B as patch P
    apply P A OUT          apply patch P to A, storing the result as OUT
    revert P A OUT         apply patch P backwards
    merge BASE X Y OUT     three-way merge
    words A B              inline word-level differences
    show A / stat A B
"""
import re
import sys
from collections import Counter, namedtuple

Hunk = namedtuple("Hunk", "old_start new_start lines")


class CommandError(Exception):
    pass


def shortest_edit(a, b):
    """Myers' algorithm: yield (op, item) pairs with op in ' ', '-', '+'."""
    frontier = {1: 0}
    history = []
    n, m = len(a), len(b)
    for depth in range(n + m + 1):
        history.append(frontier.copy())
        for k in range(-depth, depth + 1, 2):
            if k == -depth or (k != depth and frontier[k - 1] < frontier[k + 1]):
                x = frontier[k + 1]
            else:
                x = frontier[k - 1] + 1
            y = x - k
            while x < n and y < m and a[x] == b[y]:
                x, y = x + 1, y + 1
            frontier[k] = x
            if x >= n and y >= m:
                return _backtrack(history, a, b)
    return []


def _backtrack(history, a, b):
    script = []
    x, y = len(a), len(b)
    for depth in range(len(history) - 1, 0, -1):
        frontier = history[depth]
        k = x - y
        down = k == -depth or (k != depth and frontier[k - 1] < frontier[k + 1])
        prev_k = k + 1 if down else k - 1
        prev_x = frontier[prev_k]
        prev_y = prev_x - prev_k
        while x > prev_x and y > prev_y:
            x, y = x - 1, y - 1
            script.append((" ", a[x]))
        if down:
            y -= 1
            script.append(("+", b[y]))
        else:
            x -= 1
            script.append(("-", a[x]))
    while x > 0 and y > 0:
        x, y = x - 1, y - 1
        script.append((" ", a[x]))
    script.reverse()
    return script


def make_hunks(script, context):
    changed = [i for i, (op, _) in enumerate(script) if op != " "]
    if not changed:
        return []
    groups = [[changed[0], changed[0]]]
    for i in changed[1:]:
        if i - groups[-1][1] <= 2 * context + 1:
            groups[-1][1] = i
        else:
            groups.append([i, i])
    hunks = []
    for first, last in groups:
        low = max(0, first - context)
        high = min(len(script), last + context + 1)
        old_before = sum(op != "+" for op, _ in script[:low])
        new_before = sum(op != "-" for op, _ in script[:low])
        hunks.append(Hunk(old_before, new_before, script[low:high]))
    return hunks


def hunk_header(hunk):
    def span(start, length):
        # An empty range names the line *before* it, as diff(1) does.
        first = start + 1 if length else start
        return f"{first}" if length == 1 else f"{first},{length}"

    old = sum(op != "+" for op, _ in hunk.lines)
    new = sum(op != "-" for op, _ in hunk.lines)
    return f"@@ -{span(hunk.old_start, old)} +{span(hunk.new_start, new)} @@"


def format_patch(hunks, old_name, new_name):
    if not hunks:
        return []
    out = [f"--- {old_name}", f"+++ {new_name}"]
    for hunk in hunks:
        out.append(hunk_header(hunk))
        out.extend(op + text for op, text in hunk.lines)
    return out


def invert(hunks):
    swap = {"+": "-", "-": "+", " ": " "}
    return [
        Hunk(h.new_start, h.old_start, [(swap[op], text) for op, text in h.lines])
        for h in hunks
    ]


def find_position(lines, wanted, guess):
    """Nearest index to guess at which the wanted lines occur, else None."""
    limit = len(lines) - len(wanted)
    for distance in range(len(lines) + 1):
        for index in (guess - distance, guess + distance):
            if 0 <= index <= limit and lines[index:index + len(wanted)] == wanted:
                return index
    return None


def apply_patch(lines, hunks):
    result = list(lines)
    drift = 0
    notes = []
    for number, hunk in enumerate(hunks, 1):
        before = [text for op, text in hunk.lines if op != "+"]
        after = [text for op, text in hunk.lines if op != "-"]
        guess = hunk.old_start + drift
        where = find_position(result, before, guess)
        if where is None:
            raise CommandError(f"hunk #{number} does not apply")
        if where != guess:
            notes.append(f"hunk #{number} applied at offset {where - guess:+d}")
        result[where:where + len(before)] = after
        drift += where - guess + len(after) - len(before)
    return result, notes


def changes_against(base, other):
    """Changed regions as (start, end, replacement) over base line numbers."""
    regions = []
    position = 0
    current = None
    for op, text in shortest_edit(base, other):
        if op == " ":
            if current:
                regions.append(tuple(current))
                current = None
            position += 1
            continue
        if current is None:
            current = [position, position, []]
        if op == "-":
            position += 1
            current[1] = position
        else:
            current[2].append(text)
    if current:
        regions.append(tuple(current))
    return regions


def merge3(base, ours, theirs, our_name, their_name):
    pending = sorted(
        [(*region, 0) for region in changes_against(base, ours)]
        + [(*region, 1) for region in changes_against(base, theirs)],
        key=lambda r: (r[0], r[1], r[3]),
    )
    output, done, conflicts, i = [], 0, 0, 0
    while i < len(pending):
        start, end = pending[i][0], pending[i][1]
        cluster = [pending[i]]
        i += 1
        while i < len(pending) and pending[i][0] <= end:
            end = max(end, pending[i][1])
            cluster.append(pending[i])
            i += 1
        versions = []
        for side in (0, 1):
            text, at = [], start
            for low, high, replacement, owner in cluster:
                if owner == side:
                    text += base[at:low] + replacement
                    at = high
            versions.append(text + base[at:end])
        output += base[done:start]
        done = end
        sides = {owner for *_, owner in cluster}
        if sides == {0} or versions[0] == versions[1]:
            output += versions[0]
        elif sides == {1}:
            output += versions[1]
        else:
            conflicts += 1
            output += [f"<<<<<<< {our_name}", *versions[0], "=======",
                       *versions[1], f">>>>>>> {their_name}"]
    return output + base[done:], conflicts


def word_diff(a, b):
    split = re.compile(r"\w+|\s+|[^\w\s]")
    script = shortest_edit(split.findall("\n".join(a)), split.findall("\n".join(b)))
    pieces, run, mode = [], [], " "
    marks = {" ": "{}", "-": "[-{}-]", "+": "{{+{}+}}"}
    for op, token in [*script, (None, "")]:
        if op != mode:
            if run:
                pieces.append(marks[mode].format("".join(run)))
            run, mode = [], op
        run.append(token)
    return "".join(pieces).split("\n")


class Workspace:
    def __init__(self):
        self.documents = {}
        self.patches = {}

    def document(self, name):
        try:
            return self.documents[name]
        except KeyError:
            raise CommandError(f"no document named {name!r}") from None

    def patch(self, name):
        try:
            return self.patches[name]
        except KeyError:
            raise CommandError(f"no patch named {name!r}") from None

    def do_show(self, name):
        for number, line in enumerate(self.document(name), 1):
            print(f"{number:>3} | {line}".rstrip())

    def do_diff(self, old, new, context="3"):
        if not context.isdigit():
            raise CommandError("context must be a non-negative integer")
        script = shortest_edit(self.document(old), self.document(new))
        patch = format_patch(make_hunks(script, int(context)), old, new)
        print("\n".join(patch) if patch else "no differences")

    def do_save(self, label, old, new):
        script = shortest_edit(self.document(old), self.document(new))
        self.patches[label] = make_hunks(script, 2)
        print(f"saved {label}: {len(self.patches[label])} hunk(s)")

    def do_apply(self, label, source, target, reverse=False):
        hunks = self.patch(label)
        if reverse:
            hunks = invert(hunks)
        result, notes = apply_patch(self.document(source), hunks)
        for note in notes:
            print(note)
        self.documents[target] = result
        print(f"{target}: {len(result)} line(s)")

    def do_revert(self, label, source, target):
        self.do_apply(label, source, target, reverse=True)

    def do_merge(self, base, ours, theirs, target):
        merged, conflicts = merge3(
            self.document(base), self.document(ours), self.document(theirs), ours, theirs
        )
        self.documents[target] = merged
        print(f"{target}: {len(merged)} line(s), {conflicts} conflict(s)")

    def do_words(self, old, new):
        for line in word_diff(self.document(old), self.document(new)):
            print(line)

    def do_stat(self, old, new):
        script = shortest_edit(self.document(old), self.document(new))
        counts = Counter(op for op, _ in script)
        total = counts[" "] * 2 + counts["-"] + counts["+"]
        similarity = 2 * counts[" "] / total if total else 1.0
        print(f"+{counts['+']} -{counts['-']} ={counts[' ']} similarity {similarity:.0%}")

    def do_same(self, first, second):
        same = self.document(first) == self.document(second)
        print("identical" if same else "different")

    def execute(self, words):
        name, *args = words
        handler = getattr(self, f"do_{name}", None)
        if handler is None:
            raise CommandError(f"unknown command {name!r}")
        # Check the argument count up front so that real TypeErrors stay visible.
        code = handler.__func__.__code__
        most = code.co_argcount - 1
        least = most - len(handler.__func__.__defaults__ or ())
        if not least <= len(args) <= most:
            raise CommandError(f"{name}: wrong number of arguments")
        handler(*args)


def main():
    space = Workspace()
    open_name, body = None, []
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        if open_name is not None:
            if line == ">>>":
                space.documents[open_name] = body
                open_name, body = None, []
            else:
                body.append(line)
        elif line.startswith("<<<"):
            open_name = line[3:].strip()
            if not open_name:
                print(f"line {number}: document without a name")
                open_name = "_"
        elif line.strip() and not line.startswith("#"):
            print(f"$ {line.strip()}")
            try:
                space.execute(line.split())
            except CommandError as exc:
                print(f"error: {exc}")
    if open_name is not None:
        print(f"error: document {open_name!r} is never closed")


if __name__ == "__main__":
    main()
