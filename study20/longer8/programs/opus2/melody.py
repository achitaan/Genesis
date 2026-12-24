"""Expand melodies written in a compact notation and report on the voices."""

import re
import sys
from fractions import Fraction
from typing import NamedTuple

MAX_REPEATED_EVENTS = 20000
MIN_PITCH, MAX_PITCH = 0, 127
NOTE_LENGTHS = (1, 2, 4, 8, 16, 32)
DEFAULT_DURATION = Fraction(1, 4)
PITCH_NAMES = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")


class MelodyError(Exception):
    """An error to be reported for the current input line."""


class Event(NamedTuple):
    """A note, chord or rest; a rest has no pitches."""

    pitches: tuple  # distinct, ascending
    duration: Fraction

    def label(self):
        return "+".join(map(pitch_name, self.pitches)) or "r"


def pitch_name(pitch):
    octave, step = divmod(pitch, 12)
    return f"{PITCH_NAMES[step]}{octave - 1}"


# --- Tokens ---------------------------------------------------------------

TOKEN = re.compile(
    r"""(?P<note>[a-g][#b]?[0-8])
      | (?P<rest>r)
      | (?P<name>\$[a-z]+)
      | (?P<duration>:[0-9]+\.?)
      | (?P<modifier>[*+^/-][0-9]+|~)
      | (?P<bracket>[()\[\]])""",
    re.VERBOSE,
)


class Token(NamedTuple):
    kind: str  # a group name of TOKEN; for brackets the bracket itself
    text: str
    column: int


END_KIND = "end"


def tokenize(line, start):
    """Cut line[start:] into tokens, closed by one token of kind END_KIND."""
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        column = position + 1
        match = TOKEN.match(line, position)
        if not match:
            raise MelodyError(
                f"column {column}: unexpected character {line[position]}")
        text = match.group()
        kind = text if match.lastgroup == "bracket" else match.lastgroup
        token = Token(kind, text, column)
        check_number(token)
        tokens.append(token)
        position = match.end()
    tokens.append(Token(END_KIND, "", len(line) + 1))
    return tokens


def check_number(token):
    if token.kind == "duration":
        if int(token.text[1:].rstrip(".")) not in NOTE_LENGTHS:
            raise MelodyError(f"column {token.column}: bad duration")
    elif token.kind == "modifier" and token.text[0] in "*^/":
        if int(token.text[1:]) == 0:
            raise MelodyError(f"column {token.column}: zero is not allowed")


def note_pitch(text):
    step = PITCH_NAMES.index(text[0])
    accidental = {"#": 1, "b": -1}.get(text[1:-1], 0)
    return (int(text[-1]) + 1) * 12 + step + accidental


def duration_value(text):
    length = Fraction(1, int(text[1:].rstrip(".")))
    return length * Fraction(3, 2) if text.endswith(".") else length


# --- Parsing --------------------------------------------------------------
#
# A parsed expression is a flat list of steps (action, argument) for the
# Expander, so that nesting is not limited by Python's recursion depth.

EVENT, MOTIF, OPEN, CLOSE, MODIFY = "event", "motif", "open", "close", "modify"


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def parse(self):
        steps = []
        depth = 0
        need_item = True  # the innermost sequence is still empty
        while True:
            token = self.take()
            if token.kind in ("note", "rest", "["):
                steps.append((EVENT, self.event(token)))
                need_item = False
            elif token.kind == "name":
                steps.append((MOTIF, token.text[1:]))
                need_item = False
            elif token.kind == "(":
                steps.append((OPEN, None))
                depth += 1
                need_item = True
            elif token.kind == ")" and depth and not need_item:
                steps.append((CLOSE, None))
                depth -= 1
            elif token.kind == "modifier" and not need_item:
                steps.append((MODIFY, token.text))
            elif token.kind == END_KIND and not depth and not need_item:
                return steps
            else:
                self.fail(token)

    def event(self, first):
        """Parse the note, rest or chord that starts with the token first."""
        if first.kind == "[":
            pitches = self.chord_pitches()
        elif first.kind == "note":
            pitches = {note_pitch(first.text)}
        else:
            pitches = ()
        duration = DEFAULT_DURATION
        if self.tokens[self.position].kind == "duration":
            duration = duration_value(self.take().text)
        return Event(tuple(sorted(pitches)), duration)

    def chord_pitches(self):
        pitches = set()
        while True:
            token = self.take()
            if token.kind == "note":
                pitches.add(note_pitch(token.text))
            elif token.kind == "]" and pitches:
                return pitches
            else:
                self.fail(token)

    def take(self):
        token = self.tokens[self.position]
        self.position += 1
        return token

    @staticmethod
    def fail(token):
        if token.kind == END_KIND:
            raise MelodyError("unexpected end of line")
        raise MelodyError(f"column {token.column}: unexpected {token.text}")


# --- Expansion ------------------------------------------------------------


def expand(steps, motifs):
    """Carry out the steps of a parsed expression; return its events."""
    enclosing = []  # finished events of the sequences around this one
    finished = []  # events of the current sequence before its last item
    item = []  # events of its last item, which modifiers apply to
    for action, argument in steps:
        if action == MODIFY:
            item = modify(item, argument)
        elif action == CLOSE:
            item = finished + item
            finished = enclosing.pop()
        else:
            finished.extend(item)
            item = []
            if action == OPEN:
                enclosing.append(finished)
                finished = []
            elif action == EVENT:
                item = [argument]
            elif argument in motifs:
                item = motifs[argument]
            else:
                raise MelodyError(f"unknown motif {argument}")
    return finished + item


def modify(events, modifier):
    """Return a new event list with one modifier applied."""
    if modifier == "~":
        return events[::-1]
    sign, number = modifier[0], int(modifier[1:])
    if sign == "*":
        if len(events) * number > MAX_REPEATED_EVENTS:
            raise MelodyError("passage too long")
        return events * number
    if sign == "^":
        return scale(events, Fraction(number))
    if sign == "/":
        return scale(events, Fraction(1, number))
    return shift(events, number if sign == "+" else -number)


def scale(events, factor):
    return [Event(e.pitches, e.duration * factor) for e in events]


def shift(events, semitones):
    shifted = []
    for event in events:
        pitches = tuple(pitch + semitones for pitch in event.pitches)
        if pitches and (pitches[0] < MIN_PITCH or pitches[-1] > MAX_PITCH):
            raise MelodyError("pitch out of range")
        shifted.append(Event(pitches, event.duration))
    return shifted


# --- Voices and reports ---------------------------------------------------


class Voice:
    def __init__(self, name):
        self.name = name
        self.timeline = []  # (start, event)
        self.length = Fraction(0)

    def append(self, events):
        for event in events:
            self.timeline.append((self.length, event))
            self.length += event.duration


def show_report(voice):
    yield f"{voice.name}: {len(voice.timeline)} events, length {voice.length}"
    for start, event in voice.timeline:
        yield f"  {start} {event.label()} {event.duration}"


def range_report(voice):
    pitches = [p for _, event in voice.timeline for p in event.pitches]
    if not pitches:
        yield f"{voice.name}: no notes"
        return
    lowest, highest = pitch_name(min(pitches)), pitch_name(max(pitches))
    yield (f"{voice.name}: lowest {lowest}, highest {highest}, "
           f"{len(pitches)} notes")


def bars_report(voice, count, unit):
    yield f"{voice.name} in {count}/{unit}"
    bar_length = Fraction(count, unit)
    number = 1
    space = bar_length  # still open in the current bar
    parts = []
    for _, event in voice.timeline:
        label = event.label()
        rest = event.duration
        while rest:
            part = min(rest, space)
            rest -= part
            space -= part
            tie = "~" if rest and event.pitches else ""
            parts.append(f"{label}:{part}{tie}")
            if not space:
                yield f"{number}| {' '.join(parts)}"
                number += 1
                space = bar_length
                parts = []
    if parts:
        yield f"{number}| {' '.join(parts)} (missing {space})"


def score_report(voices):
    if not voices:
        yield "empty score"
        return
    yield "score: " + " ".join(voice.name for voice in voices)
    starts = [dict(voice.timeline) for voice in voices]
    for time in sorted(set().union(*starts)):
        cells = [str(time)]
        for voice, events in zip(voices, starts):
            if time in events:
                cells.append(events[time].label())
            else:
                cells.append('"' if time < voice.length else "-")
        yield " | ".join(cells)


# --- Commands -------------------------------------------------------------


class Studio:
    """The stored motifs and voices, and the commands that work on them."""

    def __init__(self):
        self.motifs = {}
        self.voices = {}
        # command: (form of the rest of the line, handler)
        self.commands = {
            "motif": (r" +([a-z]+) += +([^ ].*)", self.motif),
            "play": (r" +([a-z]+) +([^ ].*)", self.play),
            "show": (r" +([a-z]+) *", self.show),
            "range": (r" +([a-z]+) *", self.range),
            "bars": (r" +([a-z]+) +([0-9]+)/([0-9]+) *", self.bars),
            "score": (r" *", self.score),
        }

    def execute(self, line):
        """Run one command line and return its output lines."""
        word = line.lstrip(" ").split(" ")[0]
        if word not in self.commands:
            raise MelodyError(f"unknown command {word}")
        form, handler = self.commands[word]
        word_end = line.index(word) + len(word)
        match = re.compile(form, re.DOTALL).fullmatch(line, word_end)
        if not match:
            raise malformed(word)
        return handler(match) or ()

    def motif(self, match):
        self.motifs[match[1]] = self.evaluate(match)

    def play(self, match):
        events = self.evaluate(match)
        name = match[1]
        if name not in self.voices:
            self.voices[name] = Voice(name)
        self.voices[name].append(events)

    def show(self, match):
        return show_report(self.voice(match[1]))

    def range(self, match):
        return range_report(self.voice(match[1]))

    def bars(self, match):
        count, unit = int(match[2]), int(match[3])
        if count == 0 or unit not in NOTE_LENGTHS:
            raise malformed("bars")
        return bars_report(self.voice(match[1]), count, unit)

    def score(self, _match):
        return score_report(list(self.voices.values()))

    def evaluate(self, match):
        """Expand the expression in group 2, which ends the line."""
        tokens = tokenize(match.string, match.start(2))
        return expand(Parser(tokens).parse(), self.motifs)

    def voice(self, name):
        if name not in self.voices:
            raise MelodyError(f"unknown voice {name}")
        return self.voices[name]


def malformed(word):
    return MelodyError(f"malformed {word} command")


def main():
    sys.set_int_max_str_digits(0)
    studio = Studio()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        content = line.strip(" ")
        if not content or content.startswith("%"):
            continue
        try:
            for output in studio.execute(line):
                print(output)
        except MelodyError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
