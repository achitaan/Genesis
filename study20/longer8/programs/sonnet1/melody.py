"""Expand melodies written in a compact notation and report on the voices.

Layers, in order: tokenizer, parser (tokens -> syntax tree), expander
(tree -> events), reports, and the command interpreter.
"""
import re
import sys
from fractions import Fraction
from typing import NamedTuple

MAX_EVENTS = 20000
DEFAULT_DURATION = Fraction(1, 4)
NOTE_VALUES = (1, 2, 4, 8, 16, 32)
SEMITONES = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
ACCIDENTALS = {"": 0, "#": 1, "b": -1}
PITCH_NAMES = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")


class CommandError(Exception):
    """A command failed; the message is printed with its line number."""


class Event(NamedTuple):
    pitches: tuple  # ascending and distinct; empty for a rest
    length: Fraction


# --- tokenizer -------------------------------------------------------------

TOKEN_PATTERN = re.compile(
    r"(?P<note>[a-g][#b]?[0-8])"
    r"|(?P<rest>r)"
    r"|(?P<motif>\$[a-z]+)"
    r"|(?P<duration>:[0-9]+\.?)"
    r"|(?P<modifier>[*+\-^/][0-9]+|~)"
    r"|(?P<punct>[\[\]()])"
)


class Token(NamedTuple):
    kind: str
    text: str
    column: int


def tokenize(text, first_column):
    tokens = []
    position = 0
    while position < len(text):
        if text[position] == " ":
            position += 1
            continue
        column = first_column + position
        match = TOKEN_PATTERN.match(text, position)
        if not match:
            raise CommandError(
                f"column {column}: unexpected character {text[position]}")
        kind, word = match.lastgroup, match.group()
        if kind == "duration" and int(word[1:].rstrip(".")) not in NOTE_VALUES:
            raise CommandError(f"column {column}: bad duration")
        if kind == "modifier" and word[0] in "*^/" and int(word[1:]) == 0:
            raise CommandError(f"column {column}: zero is not allowed")
        tokens.append(Token(kind, word, column))
        position = match.end()
    return tokens


# --- parser ----------------------------------------------------------------

class Leaf(NamedTuple):
    event: Event


class MotifRef(NamedTuple):
    name: str


class Group(NamedTuple):
    items: list


class Item(NamedTuple):
    primary: object  # Leaf, MotifRef or Group
    modifiers: list


def pitch_of(note):
    letter, accidental, octave = note[0], note[1:-1], int(note[-1])
    return 12 * (octave + 1) + SEMITONES[letter] + ACCIDENTALS[accidental]


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0

    def parse(self):
        items = self._sequence()
        if self._peek() is not None:
            self._fail()
        return Group(items)

    def _peek(self):
        if self.index < len(self.tokens):
            return self.tokens[self.index]
        return None

    def _take(self):
        token = self.tokens[self.index]
        self.index += 1
        return token

    def _fail(self):
        token = self._peek()
        if token is None:
            raise CommandError("unexpected end of line")
        raise CommandError(
            f"column {token.column}: unexpected {token.text}")

    def _starts_item(self):
        token = self._peek()
        return token is not None and (
            token.kind in ("note", "rest", "motif") or token.text in "[(")

    def _sequence(self):
        items = [self._item()]
        while self._starts_item():
            items.append(self._item())
        return items

    def _item(self):
        if not self._starts_item():
            self._fail()
        token = self._take()
        if token.kind == "note":
            primary = self._leaf((pitch_of(token.text),))
        elif token.kind == "rest":
            primary = self._leaf(())
        elif token.kind == "motif":
            primary = MotifRef(token.text[1:])
        elif token.text == "[":
            primary = self._chord()
        else:
            primary = Group(self._sequence())
            self._expect(")")
        modifiers = []
        while self._peek() is not None and self._peek().kind == "modifier":
            modifiers.append(self._take().text)
        return Item(primary, modifiers)

    def _expect(self, text):
        token = self._peek()
        if token is None or token.text != text:
            self._fail()
        self._take()

    def _chord(self):
        pitches = set()
        while True:
            token = self._peek()
            if token is not None and token.kind == "note":
                pitches.add(pitch_of(self._take().text))
                continue
            if not pitches:
                self._fail()
            self._expect("]")
            return self._leaf(tuple(sorted(pitches)))

    def _leaf(self, pitches):
        length = DEFAULT_DURATION
        token = self._peek()
        if token is not None and token.kind == "duration":
            word = self._take().text[1:]
            length = Fraction(1, int(word.rstrip(".")))
            if word.endswith("."):
                length *= Fraction(3, 2)
        return Leaf(Event(pitches, length))


# --- expander --------------------------------------------------------------

def shift(events, amount):
    shifted = []
    for event in events:
        pitches = tuple(pitch + amount for pitch in event.pitches)
        if any(not 0 <= pitch <= 127 for pitch in pitches):
            raise CommandError("pitch out of range")
        shifted.append(Event(pitches, event.length))
    return shifted


def scale(events, factor):
    return [Event(e.pitches, e.length * factor) for e in events]


def modify(events, modifier):
    if modifier == "~":
        return events[::-1]
    operator, number = modifier[0], int(modifier[1:])
    if operator == "*":
        if len(events) * number > MAX_EVENTS:
            raise CommandError("passage too long")
        return events * number
    if operator in "+-":
        return shift(events, number if operator == "+" else -number)
    return scale(events, Fraction(number) if operator == "^"
                 else Fraction(1, number))


def expand(node, motifs):
    if isinstance(node, Leaf):
        return [node.event]
    if isinstance(node, MotifRef):
        if node.name not in motifs:
            raise CommandError(f"unknown motif {node.name}")
        return list(motifs[node.name])
    if isinstance(node, Group):
        events = []
        for child in node.items:
            events.extend(expand(child, motifs))
        return events
    events = expand(node.primary, motifs)
    for modifier in node.modifiers:
        events = modify(events, modifier)
    return events


# --- reports ---------------------------------------------------------------

def pitch_name(pitch):
    return f"{PITCH_NAMES[pitch % 12]}{pitch // 12 - 1}"


def chord_name(pitches):
    return "+".join(map(pitch_name, pitches)) if pitches else "r"


def timed(events):
    """Yield (start time, event) pairs."""
    time = Fraction(0)
    for event in events:
        yield time, event
        time += event.length


def total_length(events):
    return sum((e.length for e in events), Fraction(0))


def show_report(voice, events):
    lines = [f"{voice}: {len(events)} events, length {total_length(events)}"]
    lines += [f"  {start} {chord_name(e.pitches)} {e.length}"
              for start, e in timed(events)]
    return lines


def range_report(voice, events):
    pitches = [pitch for event in events for pitch in event.pitches]
    if not pitches:
        return [f"{voice}: no notes"]
    return [f"{voice}: lowest {pitch_name(min(pitches))}, "
            f"highest {pitch_name(max(pitches))}, {len(pitches)} notes"]


def cut_into_bars(events, bar_length):
    """Split events at bar lines; return the bars and the room left open."""
    bars = []
    room = Fraction(0)
    for event in events:
        remaining = event.length
        while remaining:
            if not room:
                bars.append([])
                room = bar_length
            part = min(remaining, room)
            remaining -= part
            room -= part
            tie = "~" if remaining and event.pitches else ""
            bars[-1].append(f"{chord_name(event.pitches)}:{part}{tie}")
    return bars, room


def bars_report(voice, events, numerator, denominator):
    bars, room = cut_into_bars(events, Fraction(numerator, denominator))
    lines = [f"{voice} in {numerator}/{denominator}"]
    lines += [f"{number}| {' '.join(bar)}"
              for number, bar in enumerate(bars, 1)]
    if room:
        lines[-1] += f" (missing {room})"
    return lines


def score_report(voices):
    if not voices:
        return ["empty score"]
    starts = [{start: e for start, e in timed(events)}
              for events in voices.values()]
    ends = [total_length(events) for events in voices.values()]
    lines = ["score: " + " ".join(voices)]
    for time in sorted(set().union(*starts)):
        cells = []
        for events_at, end in zip(starts, ends):
            if time in events_at:
                cells.append(chord_name(events_at[time].pitches))
            else:
                cells.append('"' if time < end else "-")
        lines.append(" | ".join([str(time)] + cells))
    return lines


# --- commands --------------------------------------------------------------

COMMAND_FORMS = {
    "motif": re.compile(r" *motif +([a-z]+) += +([^ ].*)"),
    "play": re.compile(r" *play +([a-z]+) +([^ ].*)"),
    "show": re.compile(r" *show +([a-z]+) *"),
    "range": re.compile(r" *range +([a-z]+) *"),
    "bars": re.compile(r" *bars +([a-z]+) +([0-9]+)/([0-9]+) *"),
    "score": re.compile(r" *score *"),
}


class Studio:
    def __init__(self):
        self.motifs = {}
        self.voices = {}  # in order of creation

    def execute(self, line):
        """Run one command line and return its output lines."""
        word = line.strip(" ").split(" ")[0]
        if word not in COMMAND_FORMS:
            raise CommandError(f"unknown command {word}")
        match = COMMAND_FORMS[word].fullmatch(line)
        if not match:
            raise CommandError(f"malformed {word} command")
        return getattr(self, "_" + word)(match)

    def _expression(self, match):
        tokens = tokenize(match.group(2), match.start(2) + 1)
        return expand(Parser(tokens).parse(), self.motifs)

    def _voice(self, name):
        if name not in self.voices:
            raise CommandError(f"unknown voice {name}")
        return self.voices[name]

    def _motif(self, match):
        self.motifs[match.group(1)] = self._expression(match)
        return []

    def _play(self, match):
        events = self._expression(match)
        self.voices.setdefault(match.group(1), []).extend(events)
        return []

    def _show(self, match):
        return show_report(match.group(1), self._voice(match.group(1)))

    def _range(self, match):
        return range_report(match.group(1), self._voice(match.group(1)))

    def _bars(self, match):
        name = match.group(1)
        numerator, denominator = int(match.group(2)), int(match.group(3))
        if numerator == 0 or denominator not in NOTE_VALUES:
            raise CommandError("malformed bars command")
        return bars_report(name, self._voice(name), numerator, denominator)

    def _score(self, match):
        return score_report(self.voices)


def main():
    sys.setrecursionlimit(100000)  # deeply nested groups
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    studio = Studio()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip("\r")
        content = line.strip(" ")
        if not content or content.startswith("%"):
            continue
        try:
            for output in studio.execute(line):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
