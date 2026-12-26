#!/usr/bin/env python3
"""juggle: check, compare and connect juggling patterns.

A throw is a tuple of heights, highest first; (0,) is an empty beat.
A pattern is a tuple of throws.
"""
import re
import sys

DIGITS = "0123456789abcdef"
MAX_LENGTH = 60
TOKEN = re.compile(r"(?P<height>[0-9a-f])|(?P<name>[A-Z][A-Z0-9]*)"
                   r"|(?P<power>\^[0-9]+)|(?P<sign>[\[\](),=])")


class CommandError(Exception):
    """A command failed; the message is printed with the line number."""


# ---------------------------------------------------------------- parsing

class Token:
    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


def tokenize(line, start):
    """Cut line[start:] into tokens."""
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN.match(line, pos)
        if not match:
            raise CommandError("column %d: unexpected character %s"
                               % (pos + 1, line[pos]))
        tokens.append(Token(match.lastgroup, match.group(), pos + 1))
        pos = match.end()
    return tokens


class Parser:
    """Recursive descent parser.

    An item is (kind, token, argument, power_token) where kind is one of
    "height", "multi", "name" and "group".
    """

    def __init__(self, tokens, end_column):
        self.tokens = tokens
        self.pos = 0
        self.end_column = end_column

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def fail(self):
        token = self.peek()
        if token is None:
            raise CommandError("column %d: unexpected end of line"
                               % self.end_column)
        raise CommandError("column %d: unexpected %s"
                           % (token.column, token.text))

    def at(self, text):
        token = self.peek()
        return token is not None and token.text == text

    def take(self, kind=None, text=None):
        token = self.peek()
        if (token is None or (kind and token.kind != kind)
                or (text and token.text != text)):
            self.fail()
        self.pos += 1
        return token

    def starts_item(self):
        token = self.peek()
        return token is not None and (token.kind in ("height", "name")
                                      or token.text in ("[", "("))

    def pattern(self):
        items = [self.item()]
        while self.starts_item():
            items.append(self.item())
        return items

    def item(self):
        if not self.starts_item():
            self.fail()
        token = self.take()
        if token.kind == "height":
            kind, argument = "height", None
        elif token.kind == "name":
            kind, argument = "name", None
        elif token.text == "[":
            kind, argument = "multi", [self.take("height")]
            while self.peek() is not None and self.peek().kind == "height":
                argument.append(self.take())
            self.take(text="]")
        else:
            kind, argument = "group", self.pattern()
            self.take(text=")")
        power = None
        if self.peek() is not None and self.peek().kind == "power":
            power = self.take()
        return (kind, token, argument, power)

    def finish(self):
        if self.peek() is not None:
            self.fail()


def semantic_errors(items, names, errors):
    """Collect (column, message) pairs for all errors in the items."""
    for kind, token, argument, power in items:
        if kind == "name" and token.text not in names:
            errors.append((token.column, "unknown pattern " + token.text))
        elif kind == "multi":
            if len(argument) > 5:
                errors.append((token.column, "more than 5 balls at once"))
            errors.extend((t.column, "0 in brackets")
                          for t in argument if t.text == "0")
        elif kind == "group":
            semantic_errors(argument, names, errors)
        if power is not None and not 1 <= int(power.text[1:]) <= MAX_LENGTH:
            errors.append((power.column, power.text + " is out of range"))


def expand(items, names):
    """The throws of the items; raises if there are more than 60."""
    throws = []
    for kind, token, argument, power in items:
        if kind == "height":
            part = [(DIGITS.index(token.text),)]
        elif kind == "multi":
            heights = sorted((DIGITS.index(t.text) for t in argument),
                             reverse=True)
            part = [tuple(heights)]
        elif kind == "name":
            part = names[token.text]
        else:
            part = expand(argument, names)
        times = int(power.text[1:]) if power is not None else 1
        if len(throws) + len(part) * times > MAX_LENGTH:
            raise CommandError("pattern longer than 60 throws")
        throws.extend(list(part) * times)
    return tuple(throws)


def evaluate(parsed, names):
    errors = []
    for items in parsed:
        semantic_errors(items, names, errors)
    if errors:
        column, message = min(errors)
        raise CommandError("column %d: %s" % (column, message))
    return [expand(items, names) for items in parsed]


# ---------------------------------------------------------------- patterns

def format_throw(throw):
    text = "".join(DIGITS[h] for h in throw)
    return "[%s]" % text if len(throw) > 1 else text


def format_pattern(pattern):
    return "".join(format_throw(t) for t in pattern)


def check_jugglable(pattern):
    n = len(pattern)
    lands = [0] * n
    for i, throw in enumerate(pattern):
        for h in throw:
            if h:
                lands[(i + h) % n] += 1
    for k, throw in enumerate(pattern):
        thrown = sum(1 for h in throw if h)
        if thrown != lands[k]:
            raise CommandError("not jugglable: beat %d throws %d, %d land"
                               % (k + 1, thrown, lands[k]))


def check_single(pattern):
    if any(len(throw) > 1 for throw in pattern):
        raise CommandError("only single throws allowed")


def ball_count(pattern):
    return sum(map(sum, pattern)) // len(pattern)


def max_height(pattern):
    return max(throw[0] for throw in pattern)


def state_before(pattern, beat):
    """Tuple of landing counts from this beat on, without trailing zeros."""
    n = len(pattern)
    counts = [0] * 15
    for h in range(1, 16):
        for j in range(h):
            counts[j] += pattern[(beat + j - h) % n].count(h)
    while counts and not counts[-1]:
        counts.pop()
    return tuple(counts)


def all_states(pattern):
    return [state_before(pattern, b) for b in range(len(pattern))]


def format_state(state):
    return "".join(map(str, state)) or "-"


def shortest_part(pattern):
    n = len(pattern)
    for d in range(1, n + 1):
        if n % d == 0 and pattern == pattern[:d] * (n // d):
            return pattern[:d]
    return pattern


# ------------------------------------------------------------------- ways

def state_bits(pattern):
    """State of a single-throw pattern as a bit mask."""
    return sum(1 << j for j, c in enumerate(state_before(pattern, 0)) if c)


def best_way(start, goal, highest):
    """Fewest throws from start to goal, first in ASCII order (BFS)."""
    paths = {start: ""}
    queue = [start]
    for state in queue:
        if goal in paths:
            break
        rest = state >> 1
        if state & 1:
            moves = [(rest | 1 << (h - 1), DIGITS[h])
                     for h in range(1, highest + 1)
                     if not rest >> (h - 1) & 1]
        else:
            moves = [(rest, "0")]
        for target, char in moves:
            if target not in paths:
                paths[target] = paths[state] + char
                queue.append(target)
    return paths[goal]


# ------------------------------------------------------------------- find

def find_patterns(balls, period, highest):
    """All patterns for find, last in ASCII order first."""
    found = []
    seq = []
    used = [False] * period

    def extend(remaining):
        i = len(seq)
        if i == period:
            rotations = [seq[k:] + seq[:k] for k in range(1, period)]
            # A repeated pattern equals one of its own rotations.
            if all(r < seq for r in rotations):
                found.append(tuple(seq))
            return
        left = period - i - 1
        low = max(0, remaining - left * highest)
        for h in range(min(highest, remaining), low - 1, -1):
            target = (i + h) % period
            if used[target] or (seq and h > seq[0]):
                continue
            used[target] = True
            seq.append(h)
            extend(remaining - h)
            seq.pop()
            used[target] = False

    extend(balls * period)
    return found


def is_prime(pattern):
    states = all_states(pattern)
    return len(set(states)) == len(states)


# --------------------------------------------------------------- commands

def number(field, low, high):
    if not re.fullmatch(r"[0-9]+", field) or not low <= int(field) <= high:
        raise CommandError("bad number " + field)
    return int(field)


class Juggler:
    # command -> (number of leading fields, number of patterns)
    PATTERN_COMMANDS = {
        "info": (0, 1), "orbits": (0, 1), "watch": (1, 1),
        "reverse": (0, 1), "swap": (2, 1), "start": (0, 1),
        "go": (0, 2), "join": (0, 2),
    }
    SINGLE_ONLY = {"orbits", "swap", "start", "go", "join"}
    RANGES = {"watch": [(1, 200)], "swap": [(1, 60), (1, 60)]}

    def __init__(self):
        self.names = {}
        self.found = {}

    def run(self, line):
        """Run one line and return the lines of output."""
        fields = list(re.finditer(r"[^ ]+", line))
        command = fields[0].group()
        end_column = len(line.rstrip()) + 1
        if command == "define":
            return self.define(line, fields[0].end(), end_column)
        if command == "find":
            return self.find(fields[1:])
        if command not in self.PATTERN_COMMANDS:
            raise CommandError("unknown command " + command)
        leading, count = self.PATTERN_COMMANDS[command]
        if len(fields) - 1 < leading:
            raise CommandError("wrong number of fields")
        numbers = [number(f.group(), *limits) for f, limits in
                   zip(fields[1:], self.RANGES.get(command, []))]
        parser = Parser(tokenize(line, fields[leading].end()), end_column)
        parsed = [parser.pattern()]
        for _ in range(count - 1):
            parser.take(text=",")
            parsed.append(parser.pattern())
        parser.finish()
        patterns = evaluate(parsed, self.names)
        for pattern in patterns:
            check_jugglable(pattern)
        if command in self.SINGLE_ONLY:
            for pattern in patterns:
                check_single(pattern)
        return getattr(self, "do_" + command)(*numbers, *patterns)

    def define(self, line, start, end_column):
        parser = Parser(tokenize(line, start), end_column)
        name = parser.take("name")
        parser.take(text="=")
        items = parser.pattern()
        parser.finish()
        self.names[name.text] = evaluate([items], self.names)[0]
        return []

    def find(self, fields):
        if len(fields) != 3:
            raise CommandError("wrong number of fields")
        key = tuple(number(f.group(), *limits) for f, limits in
                    zip(fields, ((0, 15), (1, 6), (1, 15))))
        if key not in self.found:
            patterns = find_patterns(*key)
            primes = sum(is_prime(tuple((h,) for h in p)) for p in patterns)
            lines = ["%d patterns, %d prime" % (len(patterns), primes)]
            lines += ["".join(DIGITS[h] for h in p)
                      for p in sorted(patterns, reverse=True)[:10]]
            self.found[key] = lines
        return self.found[key]

    def do_info(self, pattern):
        part = shortest_part(pattern)
        states = all_states(part)
        balls = ball_count(part)
        ground = (1,) * balls
        if ground in states:
            where = "ground at beat %d" % (states.index(ground) + 1)
        else:
            where = "never in ground"
        prime = "prime" if len(set(states)) == len(states) else "not prime"
        return ["%s: %d balls, period %d, height %s, %s, %s"
                % (format_pattern(part), balls, len(part),
                   DIGITS[max_height(part)], where, prime),
                "states " + " ".join(map(format_state, states))]

    def do_orbits(self, pattern):
        part = shortest_part(pattern)
        period = len(part)
        seen = set()
        lines = []
        for first in range(period):
            if first in seen or part[first] == (0,):
                continue
            beats = []
            beat = first
            while beat not in seen:
                seen.add(beat)
                beats.append(beat)
                beat = (beat + part[beat][0]) % period
            heights = [part[b][0] for b in beats]
            lines.append("orbit %d: beats %s, heights %s, %d balls" % (
                len(lines) + 1, " ".join(str(b + 1) for b in beats),
                " ".join(DIGITS[h] for h in heights),
                sum(heights) // period))
        return lines or ["no orbits"]

    def do_watch(self, count, pattern):
        if ball_count(pattern) > 26:
            raise CommandError("more than 26 balls")
        landing = {}
        named = 0
        lines = []
        for beat in range(count):
            throw = [h for h in pattern[beat % len(pattern)] if h]
            balls = sorted(landing.pop(beat, []))
            while len(balls) < len(throw):
                balls.append(chr(ord("A") + named))
                named += 1
            for ball, h in zip(balls, throw):
                landing.setdefault(beat + h, []).append(ball)
            text = " ".join(b + DIGITS[h] for b, h in zip(balls, throw))
            lines.append("beat %d %s: %s" % (
                beat + 1, "right" if beat % 2 == 0 else "left", text or "-"))
        return lines

    def do_reverse(self, pattern):
        n = len(pattern)
        beats = [[] for _ in range(n)]
        for i, throw in enumerate(pattern, 1):
            for h in throw:
                if h:
                    k = (-(i + h - 1)) % n or n
                    beats[k - 1].append(h)
        return [format_pattern(
            tuple(sorted(b, reverse=True)) or (0,) for b in beats)]

    def do_swap(self, first, second, pattern):
        for beat in (first, second):
            if beat > len(pattern):
                raise CommandError("no beat %d" % beat)
        if first == second:
            raise CommandError("the same beat twice")
        i, j = sorted((first, second))
        low = pattern[i - 1][0] - (j - i)
        high = pattern[j - 1][0] + (j - i)
        if low < 0:
            raise CommandError("throw %d is too low" % i)
        if high > 15:
            raise CommandError("throw %d is too high" % j)
        result = list(pattern)
        result[i - 1] = (high,)
        result[j - 1] = (low,)
        return [format_pattern(result)]

    def do_start(self, pattern):
        highest = max_height(pattern)
        ground = (1 << ball_count(pattern)) - 1
        state = state_bits(pattern)
        return ["in " + (best_way(ground, state, highest) or "-"),
                "out " + (best_way(state, ground, highest) or "-")]

    @staticmethod
    def check_same_balls(first, second):
        if ball_count(first) != ball_count(second):
            raise CommandError("different numbers of balls: %d and %d"
                               % (ball_count(first), ball_count(second)))

    def do_go(self, first, second):
        self.check_same_balls(first, second)
        highest = max(max_height(first), max_height(second))
        way = best_way(state_bits(first), state_bits(second), highest)
        return [way or "-"]

    def do_join(self, first, second):
        self.check_same_balls(first, second)
        highest = max(max_height(first), max_height(second))
        a, b = state_bits(first), state_bits(second)
        there = best_way(a, b, highest)
        back = best_way(b, a, highest)
        if len(first) + len(there) + len(second) + len(back) > MAX_LENGTH:
            raise CommandError("pattern longer than 60 throws")
        return [format_pattern(first) + there + format_pattern(second) + back]


def main():
    sys.setrecursionlimit(10000)
    juggler = Juggler()
    for number_, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            for text in juggler.run(line):
                print(text)
        except CommandError as error:
            print("line %d: %s" % (number_, error))


if __name__ == "__main__":
    main()
