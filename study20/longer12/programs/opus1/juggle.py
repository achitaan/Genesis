"""Check, compare and connect juggling patterns (commands on stdin)."""

import re
import sys
from collections import deque

DIGITS = "0123456789abcdef"
MAX_HEIGHT = 15
MAX_LENGTH = 60
MAX_REPEAT = 60
MAX_AT_ONCE = 5
MAX_NAMED_BALLS = 26
MAX_FOUND = 10


class CommandError(Exception):
    """A command that fails; the text is the message to print."""


# ---------------------------------------------------------------- tokens

TOKEN = re.compile(r"(?P<height>[0-9a-f])|(?P<name>[A-Z][A-Z0-9]*)"
                   r"|(?P<repeat>\^[0-9]+)|(?P<sign>[\[\](),=])")


class Token:
    def __init__(self, kind, text, column):
        self.kind = kind        # height, name, repeat, end or the sign itself
        self.text = text
        self.column = column


def tokenize(line, start):
    """Cut line[start:] into tokens; the line has no spaces at its end."""
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN.match(line, pos)
        if not match:
            raise CommandError(
                f"column {pos + 1}: unexpected character {line[pos]}")
        text = match.group()
        kind = text if match.lastgroup == "sign" else match.lastgroup
        tokens.append(Token(kind, text, pos + 1))
        pos = match.end()
    tokens.append(Token("end", "", len(line) + 1))
    return tokens


# ---------------------------------------------------------------- parser

class Parser:
    """Parses patterns into trees and collects the errors of their meaning.

    A pattern is a list of (item, times). An item is ("throw", heights),
    ("name", throws) or ("group", pattern).
    """

    def __init__(self, tokens, names):
        self.tokens = tokens
        self.pos = 0
        self.names = names
        self.problems = []      # (column, message)

    @property
    def current(self):
        return self.tokens[self.pos]

    def fail(self):
        token = self.current
        what = "end of line" if token.kind == "end" else token.text
        raise CommandError(f"column {token.column}: unexpected {what}")

    def expect(self, kind):
        token = self.current
        if token.kind != kind:
            self.fail()
        self.pos += 1
        return token

    def problem(self, token, message):
        self.problems.append((token.column, message))

    def pattern(self):
        items = [self.item()]
        while self.current.kind in ("height", "[", "name", "("):
            items.append(self.item())
        return items

    def item(self):
        kind = self.current.kind
        if kind == "height":
            height = DIGITS.index(self.expect("height").text)
            item = ("throw", make_throw([height]))
        elif kind == "[":
            item = ("throw", self.bracket())
        elif kind == "name":
            token = self.expect("name")
            if token.text not in self.names:
                self.problem(token, f"unknown pattern {token.text}")
            item = ("name", self.names.get(token.text, []))
        elif kind == "(":
            self.expect("(")
            item = ("group", self.pattern())
            self.expect(")")
        else:
            self.fail()
        return item, self.repeat()

    def bracket(self):
        opening = self.expect("[")
        balls = [self.expect("height")]
        while self.current.kind == "height":
            balls.append(self.expect("height"))
        self.expect("]")
        if len(balls) > MAX_AT_ONCE:
            self.problem(opening, f"more than {MAX_AT_ONCE} balls at once")
        for token in balls:
            if token.text == "0":
                self.problem(token, "0 in brackets")
        return make_throw(DIGITS.index(token.text) for token in balls)

    def repeat(self):
        if self.current.kind != "repeat":
            return 1
        token = self.expect("repeat")
        times = int(token.text[1:])
        if not 1 <= times <= MAX_REPEAT:
            self.problem(token, f"{token.text} is out of range")
        return times

    def finish(self):
        """Check that the line ends here and report the leftmost problem."""
        self.expect("end")
        if self.problems:
            column, message = min(self.problems)
            raise CommandError(f"column {column}: {message}")


def expand(pattern):
    """The list of throws for a parsed pattern."""
    throws = []
    for (kind, value), times in pattern:
        if kind == "throw":
            part = [value]
        elif kind == "name":
            part = value
        else:
            part = expand(value)
        if len(throws) + len(part) * times > MAX_LENGTH:
            raise_too_long()
        throws += part * times
    return throws


def raise_too_long():
    raise CommandError(f"pattern longer than {MAX_LENGTH} throws")


# ---------------------------------------------------------------- patterns
# A throw is a tuple of heights, the highest first; () stands for 0.
# A pattern is a list of throws. Beats are counted from 0 inside the program.

def make_throw(heights):
    return tuple(sorted((h for h in heights if h), reverse=True))


def show_throw(throw):
    text = "".join(DIGITS[h] for h in throw) or "0"
    return f"[{text}]" if len(throw) > 1 else text


def show_pattern(throws):
    return "".join(map(show_throw, throws))


def check_jugglable(throws):
    landing = [0] * len(throws)
    for beat, throw in enumerate(throws):
        for height in throw:
            landing[(beat + height) % len(throws)] += 1
    for beat, throw in enumerate(throws):
        if len(throw) != landing[beat]:
            raise CommandError(f"not jugglable: beat {beat + 1} throws "
                               f"{len(throw)}, {landing[beat]} land")


def check_single(throws):
    if any(len(throw) > 1 for throw in throws):
        raise CommandError("only single throws allowed")


def ball_count(throws):
    return sum(map(sum, throws)) // len(throws)


def greatest_height(throws):
    return max(max(throw, default=0) for throw in throws)


def shortest_part(throws):
    length = len(throws)
    for period in range(1, length + 1):
        if (length % period == 0
                and throws[:period] * (length // period) == throws):
            return throws[:period]


def single_heights(throws):
    return [throw[0] if throw else 0 for throw in throws]


def state_before(throws, beat):
    """Numbers of balls landing at this beat and the next ones, as a tuple."""
    state = [0] * MAX_HEIGHT
    for back in range(1, MAX_HEIGHT + 1):
        for height in throws[(beat - back) % len(throws)]:
            if height >= back:
                state[height - back] += 1
    while state and state[-1] == 0:
        state.pop()
    return tuple(state)


def all_states(throws):
    return [state_before(throws, beat) for beat in range(len(throws))]


def show_state(state):
    return "".join(map(str, state)) or "-"


# ---------------------------------------------------------------- ways
# Here a state is a bit set: bit 0 is the ball that lands at this beat.

def state_bits(throws):
    return sum(1 << i for i, n in enumerate(state_before(throws, 0)) if n)


def ground_bits(balls):
    return (1 << balls) - 1


def distances_to(target, limit):
    """Fewest throws, none above limit, from every state to the target."""
    distance = {target: 0}
    queue = deque([target])
    while queue:
        state = queue.popleft()
        before = [state << 1]
        before += [((state ^ (1 << i)) << 1) | 1
                   for i in range(limit) if state >> i & 1]
        for previous in before:
            if previous >> limit == 0 and previous not in distance:
                distance[previous] = distance[state] + 1
                queue.append(previous)
    return distance


def possible_throws(state, limit):
    """All (height, next state), the lowest height first."""
    rest = state >> 1
    if not state & 1:
        return [(0, rest)]
    return [(h, rest | 1 << (h - 1)) for h in range(1, limit + 1)
            if not rest >> (h - 1) & 1]


def best_way(source, target, limit):
    """The first one in ASCII order of the shortest ways, as throws."""
    distance = distances_to(target, limit)
    way = []
    state = source
    while state != target:
        height, state = next(
            (h, after) for h, after in possible_throws(state, limit)
            if distance.get(after, -1) == distance[state] - 1)
        way.append(make_throw([height]))
    return way


# ---------------------------------------------------------------- find

def find_patterns(balls, period, limit):
    """All patterns of single heights, greatest rotation only, last first."""
    found = []
    heights = []
    total = balls * period

    def extend(used, left):
        beat = len(heights)
        if beat == period:
            if left == 0 and is_greatest_rotation(heights):
                found.append(tuple(heights))
            return
        top = min(left, heights[0] if heights else limit)
        for height in range(top, -1, -1):
            if height + (period - beat - 1) * (heights or [height])[0] < left:
                break
            place = 1 << (beat + height) % period
            if not used & place:
                heights.append(height)
                extend(used | place, left - height)
                heights.pop()

    extend(0, total)
    return found


def is_greatest_rotation(heights):
    """True if every other rotation is strictly smaller."""
    return all(heights[i:] + heights[:i] < heights
               for i in range(1, len(heights)))


def is_prime(throws):
    states = all_states(throws)
    return len(set(states)) == len(states)


# ---------------------------------------------------------------- commands

def parse_number(field, low, high):
    if not re.fullmatch("[0-9]+", field) or not low <= int(field) <= high:
        raise CommandError(f"bad number {field}")
    return int(field)


class Juggler:
    """Holds the defined patterns; every command returns its output lines."""

    # command: (method, ranges of the numbers, patterns, only single throws)
    PATTERN_COMMANDS = {
        "info": ("info", [], 1, False),
        "orbits": ("orbits", [], 1, True),
        "watch": ("watch", [(1, 200)], 1, False),
        "reverse": ("reverse", [], 1, False),
        "swap": ("swap", [(1, 60), (1, 60)], 1, True),
        "start": ("start", [], 1, True),
        "go": ("go", [], 2, True),
        "join": ("join", [], 2, True),
    }

    def __init__(self):
        self.names = {}

    def execute(self, line):
        fields = list(re.finditer("[^ ]+", line))
        word = fields[0].group()
        if word == "define":
            return self.define(line, fields[0].end())
        if word == "find":
            return self.find([f.group() for f in fields[1:]])
        if word not in self.PATTERN_COMMANDS:
            raise CommandError(f"unknown command {word}")
        method, ranges, count, single = self.PATTERN_COMMANDS[word]
        if len(fields) <= len(ranges):
            raise CommandError("wrong number of fields")
        numbers = [parse_number(field.group(), low, high)
                   for field, (low, high) in zip(fields[1:], ranges)]
        patterns = self.read_patterns(line, fields[len(ranges)].end(), count)
        for throws in patterns:
            check_jugglable(throws)
        if single:
            for throws in patterns:
                check_single(throws)
        return getattr(self, method)(*numbers, *patterns)

    def read_patterns(self, line, start, count):
        parser = Parser(tokenize(line, start), self.names)
        trees = [parser.pattern()]
        while len(trees) < count:
            parser.expect(",")
            trees.append(parser.pattern())
        parser.finish()
        return [expand(tree) for tree in trees]

    def define(self, line, start):
        parser = Parser(tokenize(line, start), self.names)
        name = parser.expect("name").text
        parser.expect("=")
        tree = parser.pattern()
        parser.finish()
        self.names[name] = expand(tree)
        return []

    def info(self, throws):
        part = shortest_part(throws)
        balls = ball_count(part)
        states = all_states(part)
        ground = (1,) * balls
        where = (f"ground at beat {states.index(ground) + 1}"
                 if ground in states else "never in ground")
        prime = "prime" if is_prime(part) else "not prime"
        return [f"{show_pattern(part)}: {balls} balls, period {len(part)}, "
                f"height {DIGITS[greatest_height(part)]}, {where}, {prime}",
                "states " + " ".join(map(show_state, states))]

    def orbits(self, throws):
        heights = single_heights(shortest_part(throws))
        period = len(heights)
        seen = set()
        lines = []
        for first in range(period):
            if first in seen or heights[first] == 0:
                continue
            beats = []
            beat = first
            while beat not in seen:
                seen.add(beat)
                beats.append(beat)
                beat = (beat + heights[beat]) % period
            thrown = [heights[b] for b in beats]
            lines.append(f"orbit {len(lines) + 1}: "
                         f"beats {' '.join(str(b + 1) for b in beats)}, "
                         f"heights {' '.join(DIGITS[h] for h in thrown)}, "
                         f"{sum(thrown) // period} balls")
        return lines or ["no orbits"]

    def watch(self, count, throws):
        if ball_count(throws) > MAX_NAMED_BALLS:
            raise CommandError(f"more than {MAX_NAMED_BALLS} balls")
        new_names = iter("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        landing = {}
        lines = []
        for beat in range(count):
            throw = throws[beat % len(throws)]
            balls = sorted(landing.pop(beat, []))
            while len(balls) < len(throw):
                balls.append(next(new_names))
            for ball, height in zip(balls, throw):
                landing.setdefault(beat + height, []).append(ball)
            hand = "left" if beat % 2 else "right"
            thrown = " ".join(b + DIGITS[h] for b, h in zip(balls, throw))
            lines.append(f"beat {beat + 1} {hand}: {thrown or '-'}")
        return lines

    def reverse(self, throws):
        # k + i + h - 1 = 0 (mod n) for beats k and i counted from 1
        result = [[] for _ in throws]
        for beat, throw in enumerate(throws):
            for height in throw:
                result[(-1 - beat - height) % len(throws)].append(height)
        return [show_pattern(map(make_throw, result))]

    def swap(self, first, second, throws):
        for beat in (first, second):
            if beat > len(throws):
                raise CommandError(f"no beat {beat}")
        if first == second:
            raise CommandError("the same beat twice")
        low, high = sorted((first, second))
        heights = single_heights(throws)
        new_low = heights[high - 1] + (high - low)
        new_high = heights[low - 1] - (high - low)
        if new_high < 0:
            raise CommandError(f"throw {low} is too low")
        if new_low > MAX_HEIGHT:
            raise CommandError(f"throw {high} is too high")
        heights[low - 1], heights[high - 1] = new_low, new_high
        return ["".join(DIGITS[h] for h in heights)]

    def start(self, throws):
        limit = greatest_height(throws)
        ground = ground_bits(ball_count(throws))
        state = state_bits(throws)
        way_in = show_pattern(best_way(ground, state, limit))
        way_out = show_pattern(best_way(state, ground, limit))
        return [f"in {way_in or '-'}", f"out {way_out or '-'}"]

    @staticmethod
    def ways_between(first, second):
        """The best ways from the first pattern to the second and back."""
        balls = ball_count(first), ball_count(second)
        if balls[0] != balls[1]:
            raise CommandError(
                f"different numbers of balls: {balls[0]} and {balls[1]}")
        limit = max(greatest_height(first), greatest_height(second))
        a, b = state_bits(first), state_bits(second)
        return best_way(a, b, limit), best_way(b, a, limit)

    def go(self, first, second):
        way, _ = self.ways_between(first, second)
        return [show_pattern(way) or "-"]

    def join(self, first, second):
        there, back = self.ways_between(first, second)
        throws = first + there + second + back
        if len(throws) > MAX_LENGTH:
            raise_too_long()
        return [show_pattern(throws)]

    def find(self, fields):
        if len(fields) != 3:
            raise CommandError("wrong number of fields")
        balls, period, limit = (
            parse_number(field, low, high) for field, (low, high)
            in zip(fields, [(0, 15), (1, 6), (1, 15)]))
        found = [[make_throw([h]) for h in heights]
                 for heights in find_patterns(balls, period, limit)]
        primes = sum(map(is_prime, found))
        return ([f"{len(found)} patterns, {primes} prime"]
                + [show_pattern(throws) for throws in found[:MAX_FOUND]])


def main():
    sys.setrecursionlimit(5000)
    juggler = Juggler()
    for number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        line = raw.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        try:
            output = juggler.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
