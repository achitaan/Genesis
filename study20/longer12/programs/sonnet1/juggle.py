#!/usr/bin/env python3
"""Check, compare and connect juggling patterns.

A pattern is a list of throws; a throw is a tuple of heights, highest first
(the empty tuple is the throw 0).  A state is a bit mask / count list saying
when the balls already in the air will land.
"""
import re
import sys

DIGITS = "0123456789abcdef"
MAX_LENGTH = 60
MAX_HEIGHT = 15
TOKEN_RE = re.compile(r"[0-9a-f]|[A-Z][A-Z0-9]*|\^[0-9]+|[\[\](),=]")
NUMBER_RE = re.compile(r"[0-9]+")


class Failure(Exception):
    """An error message to print for the current line."""


def fail_at(column, text):
    raise Failure("column %d: %s" % (column, text))


# ---------------------------------------------------------------- parsing

def tokenize(line, start):
    """Return [(text, column)] for line[start:]."""
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN_RE.match(line, pos)
        if not match:
            fail_at(pos + 1, "unexpected character " + line[pos])
        tokens.append((match.group(), pos + 1))
        pos = match.end()
    return tokens


class Parser:
    """Turns tokens into patterns, remembering the leftmost semantic error."""

    def __init__(self, line, start, names):
        self.tokens = tokenize(line, start)
        self.end_column = len(line.rstrip(" ")) + 1
        self.names = names
        self.pos = 0
        self.errors = []
        self.too_long = False

    def peek(self):
        return self.tokens[self.pos][0] if self.pos < len(self.tokens) else None

    def take(self):
        if self.pos >= len(self.tokens):
            fail_at(self.end_column, "unexpected end of line")
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def unexpected(self, token):
        fail_at(token[1], "unexpected " + token[0])

    def expect(self, text):
        token = self.take()
        if token[0] != text:
            self.unexpected(token)

    def finish(self):
        if self.pos < len(self.tokens):
            self.unexpected(self.tokens[self.pos])
        if self.errors:
            fail_at(*min(self.errors))
        if self.too_long:
            raise Failure("pattern longer than %d throws" % MAX_LENGTH)

    def clip(self, throws):
        """Cut a pattern that is too long, so that it cannot grow without end."""
        if len(throws) > MAX_LENGTH:
            self.too_long = True
            return throws[:MAX_LENGTH + 1]
        return throws

    def pattern(self):
        throws = self.item()
        while True:
            token = self.peek()
            if token is None or not (token in "([" or token[0] in DIGITS
                                     or token[0].isupper()):
                return throws
            throws = self.clip(throws + self.item())

    def item(self):
        text, column = self.take()
        if len(text) == 1 and text in DIGITS:
            height = DIGITS.index(text)
            throws = [(height,) if height else ()]
        elif text == "[":
            throws = [self.bracket(column)]
        elif text == "(":
            throws = self.pattern()
            self.expect(")")
        elif text[0].isupper():
            if text in self.names:
                throws = list(self.names[text])
            else:
                self.errors.append((column, "unknown pattern " + text))
                throws = []
        else:
            self.unexpected((text, column))
        token = self.peek()
        if token is not None and token.startswith("^"):
            text, column = self.take()
            count = int(text[1:])
            if not 1 <= count <= MAX_LENGTH:
                self.errors.append((column, text + " is out of range"))
                count = 1
            throws = self.clip(throws * count)
        return throws

    def bracket(self, column):
        heights = []
        while True:
            text, where = self.take()
            if text == "]" and heights:
                break
            if len(text) != 1 or text not in DIGITS:
                self.unexpected((text, where))
            heights.append(DIGITS.index(text))
            if text == "0":
                self.errors.append((where, "0 in brackets"))
        if len(heights) > 5:
            self.errors.append((column, "more than 5 balls at once"))
        return tuple(sorted((h for h in heights if h), reverse=True))


# ---------------------------------------------------------------- patterns

def show_throw(throw):
    if not throw:
        return "0"
    if len(throw) == 1:
        return DIGITS[throw[0]]
    return "[" + "".join(DIGITS[h] for h in throw) + "]"


def show(pattern):
    return "".join(show_throw(t) for t in pattern)


def check_jugglable(pattern):
    n = len(pattern)
    landing = [0] * n
    for beat, throw in enumerate(pattern):
        for height in throw:
            landing[(beat + height) % n] += 1
    for beat, throw in enumerate(pattern):
        if landing[beat] != len(throw):
            raise Failure("not jugglable: beat %d throws %d, %d land"
                          % (beat + 1, len(throw), landing[beat]))


def check_single(pattern):
    if any(len(t) > 1 for t in pattern):
        raise Failure("only single throws allowed")


def ball_count(pattern):
    return sum(sum(t) for t in pattern) // len(pattern)


def max_height(pattern):
    return max((h for t in pattern for h in t), default=0)


def state_before(pattern, beat):
    """Counts of balls landing at beat, beat+1, ... (beat counted from 0)."""
    counts = [0] * MAX_HEIGHT
    for past in range(beat - MAX_HEIGHT, beat):
        for height in pattern[past % len(pattern)]:
            offset = past + height - beat
            if offset >= 0:
                counts[offset] += 1
    while counts and not counts[-1]:
        counts.pop()
    return tuple(counts)


def show_state(state):
    return "".join(map(str, state)) or "-"


def is_prime(pattern):
    states = [state_before(pattern, i) for i in range(len(pattern))]
    return len(set(states)) == len(states)


def shortest_part(pattern):
    n = len(pattern)
    for size in range(1, n + 1):
        if n % size == 0 and pattern[:size] * (n // size) == pattern:
            return pattern[:size]


def mask_of(pattern):
    """The state before beat 1 of a single-throw pattern, as a bit mask."""
    return sum(1 << i for i, c in enumerate(state_before(pattern, 0)) if c)


def best_way(source, target, top):
    """Fewest throws from one state to another, then first in ASCII order."""
    parents = {source: None}
    queue = [source]
    index = 0
    while target not in parents:
        state = queue[index]
        index += 1
        rest = state >> 1
        if state & 1:
            moves = [(h, rest | 1 << (h - 1)) for h in range(1, top + 1)
                     if not rest >> (h - 1) & 1]
        else:
            moves = [(0, rest)]
        for height, new in moves:
            if new not in parents:
                parents[new] = (state, height)
                queue.append(new)
    way = []
    state = target
    while parents[state] is not None:
        state, height = parents[state]
        way.append((height,) if height else ())
    return way[::-1]


def find_patterns(balls, period, top):
    """All prime-period patterns (largest rotation only), largest first."""
    total = balls * period
    found = []
    heights = []
    used = [False] * period

    def extend(beat, rest):
        if beat == period:
            word = tuple(heights)
            rotations = [word[i:] + word[:i] for i in range(1, period)]
            if all(r < word for r in rotations):
                found.append(word)
            return
        limit = min(top, rest, heights[0] if heights else top)
        left = period - beat - 1
        cap = heights[0] if heights else top
        for height in range(limit, -1, -1):
            if rest - height > left * (cap if heights else height):
                break
            target = (beat + height) % period
            if not used[target]:
                used[target] = True
                heights.append(height)
                extend(beat + 1, rest - height)
                heights.pop()
                used[target] = False

    extend(0, total)
    found.sort(reverse=True)
    return [[(h,) if h else () for h in word] for word in found]


# ---------------------------------------------------------------- commands

class Juggle:
    FIELD_RANGES = {"watch": [(1, 200)], "swap": [(1, 60)] * 2,
                    "find": [(0, 15), (1, 6), (1, 15)]}
    COMMANDS = ("define", "info", "orbits", "watch", "reverse", "swap",
                "start", "go", "join", "find")

    def __init__(self):
        self.names = {}
        self.finds = {}

    def run(self, line):
        """Return the output lines of one command line."""
        words = list(re.finditer(r"[^ ]+", line))
        command = words[0].group()
        if command not in self.COMMANDS:
            raise Failure("unknown command " + command)
        ranges = self.FIELD_RANGES.get(command, [])
        fields = [w.group() for w in words[1:]]
        if len(fields) < len(ranges) or command == "find" and len(fields) != 3:
            raise Failure("wrong number of fields")
        numbers = []
        for field, (low, high) in zip(fields, ranges):
            if not NUMBER_RE.fullmatch(field) or not low <= int(field) <= high:
                raise Failure("bad number " + field)
            numbers.append(int(field))
        if command == "find":
            return self.find(*numbers)
        parser = Parser(line, words[len(ranges)].end(), self.names)
        if command == "define":
            return self.define(parser)
        patterns = [parser.pattern()]
        if command in ("go", "join"):
            parser.expect(",")
            patterns.append(parser.pattern())
        parser.finish()
        for pattern in patterns:
            check_jugglable(pattern)
        if command in ("orbits", "swap", "start", "go", "join"):
            for pattern in patterns:
                check_single(pattern)
        return getattr(self, "do_" + command)(*numbers, *patterns)

    def define(self, parser):
        name, column = parser.take()
        if not name[0].isupper():
            parser.unexpected((name, column))
        parser.expect("=")
        pattern = parser.pattern()
        parser.finish()
        self.names[name] = tuple(pattern)
        return []

    def do_info(self, pattern):
        part = shortest_part(pattern)
        states = [state_before(part, i) for i in range(len(part))]
        balls = ball_count(part)
        ground = (1,) * balls
        where = ("ground at beat %d" % (states.index(ground) + 1)
                 if ground in states else "never in ground")
        prime = "prime" if len(set(states)) == len(states) else "not prime"
        return ["%s: %d balls, period %d, height %s, %s, %s"
                % (show(part), balls, len(part), DIGITS[max_height(part)],
                   where, prime),
                "states " + " ".join(map(show_state, states))]

    def do_orbits(self, pattern):
        part = shortest_part(pattern)
        size = len(part)
        seen = set()
        output = []
        for first in range(size):
            if first in seen or not part[first]:
                continue
            beats, heights = [], []
            beat = first
            while beat not in seen:
                seen.add(beat)
                beats.append(beat)
                heights.append(part[beat][0])
                beat = (beat + part[beat][0]) % size
            output.append("orbit %d: beats %s, heights %s, %d balls" % (
                len(output) + 1, " ".join(str(b + 1) for b in beats),
                " ".join(DIGITS[h] for h in heights), sum(heights) // size))
        return output or ["no orbits"]

    def do_watch(self, count, pattern):
        if ball_count(pattern) > 26:
            raise Failure("more than 26 balls")
        landing = {}
        named = 0
        output = []
        for beat in range(count):
            throw = pattern[beat % len(pattern)]
            balls = sorted(landing.pop(beat, []))
            while len(balls) < len(throw):
                balls.append(chr(ord("A") + named))
                named += 1
            thrown = []
            for ball, height in zip(balls, throw):
                landing.setdefault(beat + height, []).append(ball)
                thrown.append(ball + DIGITS[height])
            hand = "right" if beat % 2 == 0 else "left"
            output.append("beat %d %s: %s"
                          % (beat + 1, hand, " ".join(thrown) or "-"))
        return output

    def do_reverse(self, pattern):
        n = len(pattern)
        result = [[] for _ in range(n)]
        for i, throw in enumerate(pattern, 1):
            for height in throw:
                k = (1 - i - height) % n or n
                result[k - 1].append(height)
        return [show([tuple(sorted(t, reverse=True)) for t in result])]

    def do_swap(self, first, second, pattern):
        for beat in (first, second):
            if beat > len(pattern):
                raise Failure("no beat %d" % beat)
        if first == second:
            raise Failure("the same beat twice")
        i, j = sorted((first, second))
        a = sum(pattern[i - 1])
        b = sum(pattern[j - 1])
        new_i, new_j = b + (j - i), a - (j - i)
        if new_j < 0:
            raise Failure("throw %d is too low" % i)
        if new_i > MAX_HEIGHT:
            raise Failure("throw %d is too high" % j)
        result = list(pattern)
        result[i - 1] = (new_i,) if new_i else ()
        result[j - 1] = (new_j,) if new_j else ()
        return [show(result)]

    def do_start(self, pattern):
        ground = (1 << ball_count(pattern)) - 1
        state = mask_of(pattern)
        top = max_height(pattern)
        return ["in " + (show(best_way(ground, state, top)) or "-"),
                "out " + (show(best_way(state, ground, top)) or "-")]

    def transition(self, first, second):
        balls = ball_count(first), ball_count(second)
        if balls[0] != balls[1]:
            raise Failure("different numbers of balls: %d and %d" % balls)
        top = max(max_height(first), max_height(second))
        return mask_of(first), mask_of(second), top

    def do_go(self, first, second):
        return [show(best_way(*self.transition(first, second))) or "-"]

    def do_join(self, first, second):
        source, target, top = self.transition(first, second)
        result = (first + best_way(source, target, top) + second
                  + best_way(target, source, top))
        if len(result) > MAX_LENGTH:
            raise Failure("pattern longer than %d throws" % MAX_LENGTH)
        return [show(result)]

    def find(self, balls, period, top):
        key = balls, period, top
        if key not in self.finds:
            patterns = find_patterns(balls, period, top)
            primes = sum(map(is_prime, patterns))
            self.finds[key] = (["%d patterns, %d prime" % (len(patterns), primes)]
                               + [show(p) for p in patterns[:10]])
        return self.finds[key]


def main():
    sys.setrecursionlimit(20000)
    program = Juggle()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip("\r")
        text = line.strip(" ")
        if not text or text.startswith("#"):
            continue
        try:
            for out in program.run(line):
                print(out)
        except Failure as error:
            print("line %d: %s" % (number, error))


if __name__ == "__main__":
    main()
