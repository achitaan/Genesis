"""Expand melodies written in a compact notation.

Pipeline for one expression: tokenize -> parse (into a small tree) -> expand
(into a list of events).  The Studio class holds motifs and voices and runs the
commands.
"""

import re
import sys
from fractions import Fraction
from typing import NamedTuple

MAX_EVENTS = 20000
DEFAULT_DURATION = Fraction(1, 4)
DURATION_VALUES = (1, 2, 4, 8, 16, 32)
SEMITONES = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
PITCH_NAMES = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")


class MelodyError(Exception):
    """A failed command; the message is printed after the line number."""


# ---------------------------------------------------------------- tokenizer

class Token(NamedTuple):
    kind: str
    text: str
    column: int


TOKEN_PATTERN = re.compile(
    r"(?P<space> +)"
    r"|(?P<note>[a-g][#b]?[0-8])"
    r"|(?P<rest>r)"
    r"|(?P<motif>\$[a-z]+)"
    r"|(?P<duration>:[0-9]+\.?)"
    r"|(?P<modifier>[*+\-^/][0-9]+|~)"
    r"|(?P<punct>[\[\]()])"
)


def tokenize(line, start):
    """Cut line[start:] into tokens; columns refer to the whole line."""
    tokens = []
    position = start
    while position < len(line):
        match = TOKEN_PATTERN.match(line, position)
        column = position + 1
        if match is None:
            raise MelodyError(
                f"column {column}: unexpected character {line[position]}")
        kind, text = match.lastgroup, match.group()
        if kind == "duration" and int(text[1:].rstrip(".")) not in DURATION_VALUES:
            raise MelodyError(f"column {column}: bad duration")
        if kind == "modifier" and text[0] in "*^/" and int(text[1:]) == 0:
            raise MelodyError(f"column {column}: zero is not allowed")
        if kind == "punct":
            kind = text
        if kind != "space":
            tokens.append(Token(kind, text, column))
        position = match.end()
    return tokens


# ------------------------------------------------------------------- parser

class Event(NamedTuple):
    pitches: tuple      # sorted, without repeats; empty for a rest
    duration: Fraction


class Leaf(NamedTuple):
    """A note, rest or chord."""
    event: Event


class MotifRef(NamedTuple):
    name: str


class Group(NamedTuple):
    items: list


class Item(NamedTuple):
    atom: object        # Leaf, MotifRef or Group
    modifiers: list     # modifier token texts, in order


def pitch_of(note):
    accidental = {"#": 1, "b": -1}.get(note[1:-1], 0)
    return (int(note[-1]) + 1) * 12 + SEMITONES[note[0]] + accidental


def duration_of(text):
    value = Fraction(1, int(text[1:].rstrip(".")))
    return value * Fraction(3, 2) if text.endswith(".") else value


class Parser:
    """Recursive descent over the token list of one expression."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0

    def peek_kind(self):
        if self.index < len(self.tokens):
            return self.tokens[self.index].kind
        return None

    def take(self):
        if self.index >= len(self.tokens):
            raise MelodyError("unexpected end of line")
        token = self.tokens[self.index]
        self.index += 1
        return token

    @staticmethod
    def unexpected(token):
        return MelodyError(f"column {token.column}: unexpected {token.text}")

    def parse(self):
        items = self.sequence()
        if self.index < len(self.tokens):
            raise self.unexpected(self.tokens[self.index])
        return items

    def sequence(self):
        items = [self.item()]
        while self.peek_kind() in ("note", "rest", "motif", "[", "("):
            items.append(self.item())
        return items

    def item(self):
        atom = self.atom()
        modifiers = []
        while self.peek_kind() == "modifier":
            modifiers.append(self.take().text)
        return Item(atom, modifiers)

    def atom(self):
        token = self.take()
        if token.kind == "note":
            return self.leaf((pitch_of(token.text),))
        if token.kind == "rest":
            return self.leaf(())
        if token.kind == "[":
            return self.chord()
        if token.kind == "(":
            items = self.sequence()
            closing = self.take()
            if closing.kind != ")":
                raise self.unexpected(closing)
            return Group(items)
        if token.kind == "motif":
            return MotifRef(token.text[1:])
        raise self.unexpected(token)

    def chord(self):
        pitches = set()
        while True:
            token = self.take()
            if token.kind == "note":
                pitches.add(pitch_of(token.text))
            elif token.kind == "]" and pitches:
                return self.leaf(tuple(sorted(pitches)))
            else:
                raise self.unexpected(token)

    def leaf(self, pitches):
        duration = DEFAULT_DURATION
        if self.peek_kind() == "duration":
            duration = duration_of(self.take().text)
        return Leaf(Event(pitches, duration))


# ---------------------------------------------------------------- expansion

def shift(events, semitones):
    shifted = []
    for event in events:
        pitches = tuple(p + semitones for p in event.pitches)
        if any(not 0 <= p <= 127 for p in pitches):
            raise MelodyError("pitch out of range")
        shifted.append(Event(pitches, event.duration))
    return shifted


def apply_modifier(events, modifier):
    if modifier == "~":
        return events[::-1]
    operator, number = modifier[0], int(modifier[1:])
    if operator == "*":
        if len(events) * number > MAX_EVENTS:
            raise MelodyError("passage too long")
        return events * number
    if operator in "+-":
        return shift(events, number if operator == "+" else -number)
    factor = Fraction(number) if operator == "^" else Fraction(1, number)
    return [Event(e.pitches, e.duration * factor) for e in events]


def expand(items, motifs):
    events = []
    for item in items:
        atom = item.atom
        if isinstance(atom, Leaf):
            part = [atom.event]
        elif isinstance(atom, Group):
            part = expand(atom.items, motifs)
        elif atom.name in motifs:
            part = motifs[atom.name]
        else:
            raise MelodyError(f"unknown motif {atom.name}")
        for modifier in item.modifiers:
            part = apply_modifier(part, modifier)
        events.extend(part)
    return events


# --------------------------------------------------------------- formatting

def pitch_name(pitch):
    return f"{PITCH_NAMES[pitch % 12]}{pitch // 12 - 1}"


def chord_name(pitches):
    return "+".join(map(pitch_name, pitches)) if pitches else "r"


def timed(events):
    """Yield (start time, event) pairs."""
    time = Fraction(0)
    for event in events:
        yield time, event
        time += event.duration


def total_length(events):
    return sum((e.duration for e in events), Fraction(0))


def format_bars(events, bar_length):
    lines = []
    cells = []
    room = bar_length
    for event in events:
        left = event.duration
        while left > 0:
            part = min(left, room)
            left -= part
            room -= part
            tie = "~" if left > 0 and event.pitches else ""
            cells.append(f"{chord_name(event.pitches)}:{part}{tie}")
            if room == 0:
                lines.append(f"{len(lines) + 1}| {' '.join(cells)}")
                cells = []
                room = bar_length
    if cells:
        lines.append(
            f"{len(lines) + 1}| {' '.join(cells)} (missing {room})")
    return lines


def format_score(voices):
    if not voices:
        return ["empty score"]
    starts = [dict(timed(events)) for events in voices.values()]
    lengths = [total_length(events) for events in voices.values()]
    lines = ["score: " + " ".join(voices)]
    for time in sorted(set().union(*starts)):
        cells = []
        for by_time, length in zip(starts, lengths):
            if time in by_time:
                cells.append(chord_name(by_time[time].pitches))
            else:
                cells.append('"' if time < length else "-")
        lines.append(" | ".join([str(time)] + cells))
    return lines


# ----------------------------------------------------------------- commands

# One pattern per command; a line that does not match is malformed.
COMMAND_PATTERNS = {
    "motif": re.compile(r" *motif +(?P<name>[a-z]+) += (?P<expr> *[^ ].*)"),
    "play": re.compile(r" *play +(?P<name>[a-z]+) (?P<expr> *[^ ].*)"),
    "show": re.compile(r" *show +(?P<name>[a-z]+) *"),
    "range": re.compile(r" *range +(?P<name>[a-z]+) *"),
    "bars": re.compile(
        r" *bars +(?P<name>[a-z]+) +(?P<num>[0-9]+)/(?P<den>[0-9]+) *"),
    "score": re.compile(r" *score *"),
}


class Studio:
    def __init__(self):
        self.motifs = {}
        self.voices = {}    # insertion order is order of creation
        self.output = []

    def run(self, line):
        word = line.strip(" ").split(" ")[0]
        pattern = COMMAND_PATTERNS.get(word)
        if pattern is None:
            raise MelodyError(f"unknown command {word}")
        match = pattern.fullmatch(line)
        if match is None:
            raise MelodyError(f"malformed {word} command")
        getattr(self, "do_" + word)(match)

    def expression(self, match):
        tokens = tokenize(match.string, match.start("expr"))
        return expand(Parser(tokens).parse(), self.motifs)

    def voice(self, name):
        if name not in self.voices:
            raise MelodyError(f"unknown voice {name}")
        return self.voices[name]

    def do_motif(self, match):
        self.motifs[match["name"]] = self.expression(match)

    def do_play(self, match):
        events = self.expression(match)
        self.voices.setdefault(match["name"], []).extend(events)

    def do_show(self, match):
        events = self.voice(match["name"])
        self.output.append(f"{match['name']}: {len(events)} events, "
                           f"length {total_length(events)}")
        for time, event in timed(events):
            self.output.append(
                f"  {time} {chord_name(event.pitches)} {event.duration}")

    def do_range(self, match):
        events = self.voice(match["name"])
        pitches = [p for event in events for p in event.pitches]
        if pitches:
            self.output.append(
                f"{match['name']}: lowest {pitch_name(min(pitches))}, "
                f"highest {pitch_name(max(pitches))}, {len(pitches)} notes")
        else:
            self.output.append(f"{match['name']}: no notes")

    def do_bars(self, match):
        numerator, denominator = int(match["num"]), int(match["den"])
        if numerator == 0 or denominator not in DURATION_VALUES:
            raise MelodyError("malformed bars command")
        events = self.voice(match["name"])
        self.output.append(f"{match['name']} in {numerator}/{denominator}")
        self.output.extend(
            format_bars(events, Fraction(numerator, denominator)))

    def do_score(self, match):
        self.output.extend(format_score(self.voices))


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.setrecursionlimit(100000)   # deeply nested groups
    studio = Studio()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip("\r")
        content = line.strip()
        if not content or content.startswith("%"):
            continue
        try:
            studio.run(line)
        except MelodyError as error:
            studio.output.append(f"line {number}: {error}")
        for text in studio.output:
            print(text)
        studio.output.clear()


if __name__ == "__main__":
    main()
