"""Check, compare and connect juggling patterns.

Commands are read from stdin, one per line; results go to stdout.

A pattern is a tuple of throws.  A throw is a tuple with the heights of the
balls thrown at one beat, highest first; the empty tuple is the throw 0.
Beats are counted from 0 inside the program and from 1 in all output.
"""

import re
import sys
from collections import deque
from dataclasses import dataclass

MAX_HEIGHT = 15
MAX_PATTERN = 60
MAX_REPEAT = 60
MAX_BRACKET = 5
MAX_NAMED_BALLS = 26
MAX_FOUND_SHOWN = 10
HEIGHT_CHARS = "0123456789abcdef"

TOKEN = re.compile(r"(?P<height>[0-9a-f])|(?P<name>[A-Z][A-Z0-9]*)"
                   r"|(?P<repeat>\^[0-9]+)|(?P<sign>[\[\](),=])")


class CommandError(Exception):
    """A mistake in one input line; the text is the message to print."""


# ---------------------------------------------------------------- parsing

@dataclass
class Token:
    kind: str       # height, name, repeat, end, or the sign itself
    text: str
    column: int


@dataclass
class Item:
    """An item of a pattern: a ready part or a nested list of items."""
    content: object     # tuple of throws, or list of Item
    repeat: int = 1


def tokenize(line, start):
    """Cut line[start:] into tokens, ending with one of the kind 'end'."""
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN.match(line, position)
        if not match:
            raise CommandError(f"column {position + 1}: unexpected character "
                               f"{line[position]}")
        kind = match.lastgroup
        text = match.group()
        tokens.append(Token(text if kind == "sign" else kind, text,
                            position + 1))
        position = match.end()
    tokens.append(Token("end", "", len(line) + 1))
    return tokens


class Parser:
    """Recursive descent parser for the tokens of one line.

    Syntax errors are raised at once.  Other errors are collected, because
    they only count if the syntax of the whole line is right.
    """

    def __init__(self, tokens, names):
        self.tokens = tokens
        self.names = names
        self.next = 0
        self.errors = []    # (column, message)

    def peek(self):
        return self.tokens[self.next].kind

    def take(self, kind):
        token = self.tokens[self.next]
        if token.kind != kind:
            self.fail()
        self.next += 1
        return token

    def fail(self):
        token = self.tokens[self.next]
        what = "end of line" if token.kind == "end" else token.text
        raise CommandError(f"column {token.column}: unexpected {what}")

    def note(self, token, message):
        self.errors.append((token.column, message))

    def finish(self):
        """Check that the line ends here and report the leftmost error."""
        self.take("end")
        if self.errors:
            column, message = min(self.errors)
            raise CommandError(f"column {column}: {message}")

    def items(self):
        result = [self.item()]
        while self.peek() in ("height", "name", "[", "("):
            result.append(self.item())
        return result

    def item(self):
        kind = self.peek()
        if kind == "height":
            content = (self.single_throw(),)
        elif kind == "name":
            content = self.name()
        elif kind == "[":
            content = (self.bracket(),)
        elif kind == "(":
            self.take("(")
            content = self.items()
            self.take(")")
        else:
            self.fail()
        return Item(content, self.repeat())

    def single_throw(self):
        height = HEIGHT_CHARS.index(self.take("height").text)
        return (height,) if height else ()

    def name(self):
        token = self.take("name")
        if token.text not in self.names:
            self.note(token, f"unknown pattern {token.text}")
            return ()
        return self.names[token.text]

    def bracket(self):
        opening = self.take("[")
        heights = []
        while not heights or self.peek() != "]":
            token = self.take("height")
            if token.text == "0":
                self.note(token, "0 in brackets")
            heights.append(HEIGHT_CHARS.index(token.text))
        self.take("]")
        if len(heights) > MAX_BRACKET:
            self.note(opening, f"more than {MAX_BRACKET} balls at once")
        return tuple(sorted(heights, reverse=True))

    def repeat(self):
        if self.peek() != "repeat":
            return 1
        token = self.take("repeat")
        count = int(token.text[1:])
        if not 1 <= count <= MAX_REPEAT:
            self.note(token, f"{token.text} is out of range")
        return count


def check_length(length):
    if length > MAX_PATTERN:
        raise CommandError(f"pattern longer than {MAX_PATTERN} throws")


def expand(items):
    """Turn a list of items into a pattern."""
    throws = []
    for item in items:
        part = item.content
        if isinstance(part, list):
            part = expand(part)
        check_length(len(throws) + len(part) * item.repeat)
        throws.extend(part * item.repeat)
    return tuple(throws)


def parse_patterns(line, start, names, count):
    """Parse `count` patterns with commas between them."""
    parser = Parser(tokenize(line, start), names)
    parsed = [parser.items()]
    while len(parsed) < count:
        parser.take(",")
        parsed.append(parser.items())
    parser.finish()
    return [expand(items) for items in parsed]


# ---------------------------------------------------------------- patterns

def format_throw(throw):
    text = "".join(HEIGHT_CHARS[height] for height in throw)
    if len(throw) > 1:
        return f"[{text}]"
    return text or "0"


def format_pattern(pattern):
    return "".join(map(format_throw, pattern))


def ball_count(pattern):
    return sum(map(sum, pattern)) // len(pattern)


def greatest_height(*patterns):
    return max((h for pattern in patterns for throw in pattern for h in throw),
               default=0)


def single_heights(pattern):
    """The heights of a pattern of single throws, as a list of numbers."""
    return [throw[0] if throw else 0 for throw in pattern]


def pattern_of_heights(heights):
    return tuple((h,) if h else () for h in heights)


def check_jugglable(pattern):
    landing = [0] * len(pattern)
    for beat, throw in enumerate(pattern):
        for height in throw:
            landing[(beat + height) % len(pattern)] += 1
    for beat, throw in enumerate(pattern):
        if len(throw) != landing[beat]:
            raise CommandError(f"not jugglable: beat {beat + 1} throws "
                               f"{len(throw)}, {landing[beat]} land")


def check_single(pattern):
    if any(len(throw) > 1 for throw in pattern):
        raise CommandError("only single throws allowed")


def shortest_part(pattern):
    length = len(pattern)
    for size in range(1, length + 1):
        if length % size == 0 and pattern[:size] * (length // size) == pattern:
            return pattern[:size]
    raise AssertionError("a pattern is always a repetition of itself")


def state_before(pattern, beat):
    """The numbers of balls landing at `beat` and later, without end zeros."""
    counts = [0] * MAX_HEIGHT
    for ago in range(1, MAX_HEIGHT + 1):
        for height in pattern[(beat - ago) % len(pattern)]:
            if height >= ago:
                counts[height - ago] += 1
    while counts and counts[-1] == 0:
        counts.pop()
    return tuple(counts)


def all_states(pattern):
    return [state_before(pattern, beat) for beat in range(len(pattern))]


def ground_state(balls):
    return (1,) * balls


def format_state(state):
    return "".join(map(str, state)) or "-"


def is_prime(states):
    return len(set(states)) == len(states)


# ---------------------------------------------------------------- ways

def state_bits(state):
    """A state with single balls as a number; bit 0 is the next beat."""
    return sum(1 << beat for beat, count in enumerate(state) if count)


def next_states(bits, highest):
    """Yield (height, state) for all possible throws, lowest first."""
    rest = bits >> 1
    if not bits & 1:
        yield 0, rest
        return
    for height in range(1, highest + 1):
        landing = 1 << (height - 1)
        if not rest & landing:
            yield height, rest | landing


def best_way(start, goal, highest):
    """The heights of the shortest way between two states, first in order.

    The search goes through the throws in rising order, so the first way that
    reaches a state is also the first one in ASCII order.
    """
    first, last = state_bits(start), state_bits(goal)
    reached = {first: None}
    queue = deque([first])
    while last not in reached:
        bits = queue.popleft()
        for height, following in next_states(bits, highest):
            if following not in reached:
                reached[following] = (bits, height)
                queue.append(following)
    way = []
    bits = last
    while reached[bits] is not None:
        bits, height = reached[bits]
        way.append(height)
    return pattern_of_heights(reversed(way))


def format_way(way):
    return format_pattern(way) or "-"


# ---------------------------------------------------------------- find

def find_patterns(balls, period, highest):
    """All patterns as lists of heights, the last in ASCII order first.

    Each pattern begins at the beat that makes it the last one in order, so
    its first height is its greatest.
    """
    found = []
    heights = []
    taken = [False] * period

    def extend(remaining):
        beat = len(heights)
        if beat == period:
            rotations = (heights[i:] + heights[:i] for i in range(1, period))
            if all(heights > rotation for rotation in rotations):
                found.append(list(heights))
            return
        limit = heights[0] if heights else highest
        beats_after = period - beat - 1
        lowest = remaining - beats_after * limit if heights else balls
        for height in range(min(limit, remaining), max(lowest, 0) - 1, -1):
            landing = (beat + height) % period
            if not taken[landing]:
                taken[landing] = True
                heights.append(height)
                extend(remaining - height)
                heights.pop()
                taken[landing] = False

    extend(balls * period)
    return found


# ---------------------------------------------------------------- commands

def parse_number(field, low, high):
    if not re.fullmatch("[0-9]+", field) or not low <= int(field) <= high:
        raise CommandError(f"bad number {field}")
    return int(field)


class Juggler:
    """Carries out commands and remembers the defined patterns."""

    # command: (method, ranges of the leading numbers, number of patterns)
    PATTERN_COMMANDS = {
        "info": ("info", [], 1),
        "orbits": ("orbits", [], 1),
        "watch": ("watch", [(1, 200)], 1),
        "reverse": ("reverse", [], 1),
        "swap": ("swap", [(1, 60), (1, 60)], 1),
        "start": ("start", [], 1),
        "go": ("go", [], 2),
        "join": ("join", [], 2),
    }
    SINGLE_ONLY = {"orbits", "swap", "start", "go", "join"}

    def __init__(self):
        self.names = {}

    def run(self, line):
        """Carry out one line and return the lines to print."""
        words = list(re.finditer("[^ ]+", line))
        command = words[0].group()
        if command == "define":
            return self.define(line, words[0].end())
        if command == "find":
            return self.find([word.group() for word in words[1:]])
        if command not in self.PATTERN_COMMANDS:
            raise CommandError(f"unknown command {command}")

        method, ranges, pattern_count = self.PATTERN_COMMANDS[command]
        if len(words) <= len(ranges):
            raise CommandError("wrong number of fields")
        numbers = [parse_number(word.group(), low, high)
                   for word, (low, high) in zip(words[1:], ranges)]
        patterns = parse_patterns(line, words[len(ranges)].end(), self.names,
                                  pattern_count)
        for pattern in patterns:
            check_jugglable(pattern)
        if command in self.SINGLE_ONLY:
            for pattern in patterns:
                check_single(pattern)
        return getattr(self, method)(*numbers, *patterns)

    def define(self, line, start):
        parser = Parser(tokenize(line, start), self.names)
        name = parser.take("name").text
        parser.take("=")
        items = parser.items()
        parser.finish()
        self.names[name] = expand(items)
        return []

    def info(self, pattern):
        part = shortest_part(pattern)
        balls = ball_count(part)
        states = all_states(part)
        ground = "never in ground"
        if ground_state(balls) in states:
            beat = states.index(ground_state(balls)) + 1
            ground = f"ground at beat {beat}"
        prime = "prime" if is_prime(states) else "not prime"
        height = HEIGHT_CHARS[greatest_height(part)]
        return [f"{format_pattern(part)}: {balls} balls, period {len(part)}, "
                f"height {height}, {ground}, {prime}",
                "states " + " ".join(map(format_state, states))]

    def orbits(self, pattern):
        heights = single_heights(shortest_part(pattern))
        period = len(heights)
        lines = []
        seen = set()
        for first in range(period):
            if first in seen or heights[first] == 0:
                continue
            beats = []
            beat = first
            while beat not in seen:
                seen.add(beat)
                beats.append(beat)
                beat = (beat + heights[beat]) % period
            orbit = [heights[beat] for beat in beats]
            beat_text = " ".join(str(beat + 1) for beat in beats)
            height_text = " ".join(HEIGHT_CHARS[h] for h in orbit)
            lines.append(f"orbit {len(lines) + 1}: beats {beat_text}, "
                         f"heights {height_text}, "
                         f"{sum(orbit) // period} balls")
        return lines or ["no orbits"]

    def watch(self, beats, pattern):
        if ball_count(pattern) > MAX_NAMED_BALLS:
            raise CommandError(f"more than {MAX_NAMED_BALLS} balls")
        lines = []
        landing = {}    # beat: names of the balls that land there
        named = 0
        for beat in range(beats):
            throw = pattern[beat % len(pattern)]
            balls = sorted(landing.pop(beat, []))
            while len(balls) < len(throw):
                balls.append(chr(ord("A") + named))
                named += 1
            for ball, height in zip(balls, throw):
                landing.setdefault(beat + height, []).append(ball)
            text = " ".join(ball + HEIGHT_CHARS[height]
                            for ball, height in zip(balls, throw))
            hand = "left" if beat % 2 else "right"
            lines.append(f"beat {beat + 1} {hand}: {text or '-'}")
        return lines

    def reverse(self, pattern):
        length = len(pattern)
        result = [[] for _ in pattern]
        for beat, throw in enumerate(pattern):
            for height in throw:
                # k + i + h - 1 = 0 (mod n), for k and i counted from 1
                result[(-beat - height - 1) % length].append(height)
        return [format_pattern(tuple(sorted(throw, reverse=True))
                               for throw in result)]

    def swap(self, one, other, pattern):
        for beat in (one, other):
            if beat > len(pattern):
                raise CommandError(f"no beat {beat}")
        if one == other:
            raise CommandError("the same beat twice")
        low, high = sorted((one, other))
        heights = single_heights(pattern)
        new_low = heights[high - 1] + (high - low)
        new_high = heights[low - 1] - (high - low)
        if new_high < 0:
            raise CommandError(f"throw {low} is too low")
        if new_low > MAX_HEIGHT:
            raise CommandError(f"throw {high} is too high")
        heights[low - 1], heights[high - 1] = new_low, new_high
        return [format_pattern(pattern_of_heights(heights))]

    def start(self, pattern):
        ground = ground_state(ball_count(pattern))
        state = state_before(pattern, 0)
        highest = greatest_height(pattern)
        return ["in " + format_way(best_way(ground, state, highest)),
                "out " + format_way(best_way(state, ground, highest))]

    @staticmethod
    def ways_between(first, second):
        """The best ways from the first pattern to the second and back."""
        balls = ball_count(first), ball_count(second)
        if balls[0] != balls[1]:
            raise CommandError("different numbers of balls: "
                               f"{balls[0]} and {balls[1]}")
        highest = greatest_height(first, second)
        states = state_before(first, 0), state_before(second, 0)
        return (best_way(states[0], states[1], highest),
                best_way(states[1], states[0], highest))

    def go(self, first, second):
        return [format_way(self.ways_between(first, second)[0])]

    def join(self, first, second):
        there, back = self.ways_between(first, second)
        joined = first + there + second + back
        check_length(len(joined))
        return [format_pattern(joined)]

    def find(self, fields):
        if len(fields) != 3:
            raise CommandError("wrong number of fields")
        ranges = [(0, 15), (1, 6), (1, 15)]
        balls, period, highest = (parse_number(field, low, high)
                                  for field, (low, high) in zip(fields, ranges))
        patterns = [pattern_of_heights(heights)
                    for heights in find_patterns(balls, period, highest)]
        primes = sum(is_prime(all_states(pattern)) for pattern in patterns)
        return [f"{len(patterns)} patterns, {primes} prime",
                *map(format_pattern, patterns[:MAX_FOUND_SHOWN])]


def main():
    sys.setrecursionlimit(10000)    # a line may hold hundreds of brackets
    juggler = Juggler()
    for number, line in enumerate(sys.stdin, 1):
        line = line.rstrip(" \r\n")
        if not line or line.lstrip(" ").startswith("#"):
            continue
        try:
            output = juggler.run(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
