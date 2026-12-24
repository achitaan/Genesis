"""Expand melodies written in a compact notation.

An expression goes through three stages: tokenize() cuts it into tokens,
check_syntax() verifies their order, and Expander turns them into events.
"""
import re
import sys
from fractions import Fraction
from typing import NamedTuple

MAX_REPEATED_EVENTS = 20000
MAX_PITCH = 127
DEFAULT_DURATION = Fraction(1, 4)
NOTE_VALUES = (1, 2, 4, 8, 16, 32)
PITCH_NAMES = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")
ACCIDENTALS = {"": 0, "#": 1, "b": -1}


class MelodyError(Exception):
    """An error in one input line; the text is the message to print."""


class Event(NamedTuple):
    pitches: tuple  # distinct, from low to high; empty for a rest
    duration: Fraction


class Token(NamedTuple):
    kind: str
    text: str
    column: int


# ---------------------------------------------------------------- tokens

TOKEN_PATTERN = re.compile(
    r"(?P<note>[a-g][#b]?[0-8])"
    r"|(?P<rest>r)"
    r"|(?P<name>\$[a-z]+)"
    r"|(?P<duration>:[0-9]+\.?)"
    r"|(?P<modifier>[*+^/-][0-9]+|~)"
    r"|(?P<bracket>[\[\]()])"
)


def tokenize(line, start):
    """Cut line[start:] into tokens; columns refer to the whole line."""
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        column = position + 1
        match = TOKEN_PATTERN.match(line, position)
        if not match:
            raise MelodyError(f"column {column}: unexpected character {line[position]}")
        text = match.group()
        kind = text if match.lastgroup == "bracket" else match.lastgroup
        if kind == "duration" and int(text[1:].rstrip(".")) not in NOTE_VALUES:
            raise MelodyError(f"column {column}: bad duration")
        if kind == "modifier" and text[0] in "*^/" and int(text[1:]) == 0:
            raise MelodyError(f"column {column}: zero is not allowed")
        tokens.append(Token(kind, text, column))
        position = match.end()
    return tokens


# ---------------------------------------------------------------- syntax

# For each state, the token kinds that may follow and the state they lead to.
# "sound" is the state after a note, rest or chord that may still get a duration.
_ITEM_STARTS = {"note": "sound", "rest": "sound", "name": "item",
                "[": "chord start", "(": "sequence start"}
_AFTER_ITEM = {**_ITEM_STARTS, "modifier": "item", ")": "item"}
TRANSITIONS = {
    "sequence start": _ITEM_STARTS,
    "item": _AFTER_ITEM,
    "sound": {**_AFTER_ITEM, "duration": "item"},
    "chord start": {"note": "chord"},
    "chord": {"note": "chord", "]": "sound"},
}


def check_syntax(tokens):
    state = "sequence start"
    open_groups = 0
    for token in tokens:
        next_state = TRANSITIONS[state].get(token.kind)
        if next_state is None or (token.kind == ")" and open_groups == 0):
            raise MelodyError(f"column {token.column}: unexpected {token.text}")
        open_groups += {"(": 1, ")": -1}.get(token.kind, 0)
        state = next_state
    if open_groups or state not in ("item", "sound"):
        raise MelodyError("unexpected end of line")


# ---------------------------------------------------------------- expansion

def parse_pitch(text):
    letter, accidental, octave = text[0], text[1:-1], int(text[-1])
    return 12 * (octave + 1) + PITCH_NAMES.index(letter) + ACCIDENTALS[accidental]


def parse_duration(text):
    duration = Fraction(1, int(text[1:].rstrip(".")))
    return duration * Fraction(3, 2) if text.endswith(".") else duration


def shift_event(event, semitones):
    pitches = tuple(pitch + semitones for pitch in event.pitches)
    if pitches and (pitches[0] < 0 or pitches[-1] > MAX_PITCH):
        raise MelodyError("pitch out of range")
    return Event(pitches, event.duration)


def modify(events, modifier):
    """Return the events changed by one modifier token such as *3 or ~."""
    if modifier == "~":
        return events[::-1]
    sign, number = modifier[0], int(modifier[1:])
    if sign == "*":
        if len(events) * number > MAX_REPEATED_EVENTS:
            raise MelodyError("passage too long")
        return events * number
    if sign in "+-":
        semitones = number if sign == "+" else -number
        return [shift_event(event, semitones) for event in events]
    factor = Fraction(number) if sign == "^" else Fraction(1, number)
    return [Event(event.pitches, event.duration * factor) for event in events]


class Expander:
    """Evaluates tokens in a valid order, keeping open groups on a stack.

    Every open sequence is a list of items and every item a list of events,
    so that a duration or modifier always applies to the last item.
    """

    def __init__(self, motifs):
        self.motifs = motifs
        self.sequences = [[]]
        self.chord = None  # pitches of the open chord

    def expand(self, tokens):
        for token in tokens:
            self._evaluate(token)
        return self._close_sequence()

    def _close_sequence(self):
        return [event for item in self.sequences.pop() for event in item]

    def _add_sound(self, pitches):
        event = Event(tuple(sorted(set(pitches))), DEFAULT_DURATION)
        self.sequences[-1].append([event])

    def _evaluate(self, token):
        kind, text = token.kind, token.text
        if kind == "note":
            if self.chord is None:
                self._add_sound([parse_pitch(text)])
            else:
                self.chord.append(parse_pitch(text))
        elif kind == "rest":
            self._add_sound([])
        elif kind == "[":
            self.chord = []
        elif kind == "]":
            self._add_sound(self.chord)
            self.chord = None
        elif kind == "(":
            self.sequences.append([])
        elif kind == ")":
            group = self._close_sequence()
            self.sequences[-1].append(group)
        elif kind == "name":
            name = text[1:]
            if name not in self.motifs:
                raise MelodyError(f"unknown motif {name}")
            self.sequences[-1].append(self.motifs[name])
        elif kind == "duration":
            sound = self.sequences[-1][-1][0]
            self.sequences[-1][-1] = [Event(sound.pitches, parse_duration(text))]
        else:
            self.sequences[-1][-1] = modify(self.sequences[-1][-1], text)


# ---------------------------------------------------------------- reports

def pitch_name(pitch):
    return f"{PITCH_NAMES[pitch % 12]}{pitch // 12 - 1}"


def sound_name(event):
    return "+".join(map(pitch_name, event.pitches)) or "r"


def with_starts(events):
    """Yield (start time, event) for the events of a voice."""
    time = Fraction(0)
    for event in events:
        yield time, event
        time += event.duration


def total_length(events):
    return sum((event.duration for event in events), Fraction(0))


def show_lines(voice, events):
    yield f"{voice}: {len(events)} events, length {total_length(events)}"
    for start, event in with_starts(events):
        yield f"  {start} {sound_name(event)} {event.duration}"


def range_line(voice, events):
    pitches = [pitch for event in events for pitch in event.pitches]
    if not pitches:
        return f"{voice}: no notes"
    return (f"{voice}: lowest {pitch_name(min(pitches))}, "
            f"highest {pitch_name(max(pitches))}, {len(pitches)} notes")


def bar_lines(events, bar_length):
    number = 1
    cells = []
    space = bar_length  # still open in the current bar
    for event in events:
        name = sound_name(event)
        rest_of_event = event.duration
        while rest_of_event:
            part = min(rest_of_event, space)
            rest_of_event -= part
            space -= part
            tie = "~" if rest_of_event and event.pitches else ""
            cells.append(f"{name}:{part}{tie}")
            if not space:
                yield f"{number}| {' '.join(cells)}"
                number += 1
                cells = []
                space = bar_length
    if cells:
        yield f"{number}| {' '.join(cells)} (missing {space})"


def score_lines(voices):
    if not voices:
        yield "empty score"
        return
    yield "score: " + " ".join(voices)
    columns = [({start: sound_name(event) for start, event in with_starts(events)},
                total_length(events))
               for events in voices.values()]
    for time in sorted(set().union(*(starts for starts, _ in columns))):
        cells = [starts.get(time, '"' if time < end else "-")
                 for starts, end in columns]
        yield " | ".join([str(time), *cells])


# ---------------------------------------------------------------- commands

class Interpreter:
    LINE_FORMS = {
        "motif": re.compile(r" *motif +([a-z]+) += +([^ ].*)"),
        "play": re.compile(r" *play +([a-z]+) +([^ ].*)"),
        "show": re.compile(r" *show +([a-z]+) *"),
        "range": re.compile(r" *range +([a-z]+) *"),
        "bars": re.compile(r" *bars +([a-z]+) +0*([1-9][0-9]*)/0*(1|2|4|8|16|32) *"),
        "score": re.compile(r" *score *"),
    }

    def __init__(self):
        self.motifs = {}
        self.voices = {}

    def run_line(self, line):
        """Execute one command and return its output lines."""
        word = line.split()[0]
        if word not in self.LINE_FORMS:
            raise MelodyError(f"unknown command {word}")
        match = self.LINE_FORMS[word].fullmatch(line)
        if not match:
            raise MelodyError(f"malformed {word} command")
        return getattr(self, f"_run_{word}")(match)

    def _expand(self, match, group):
        tokens = tokenize(match.string, match.start(group))
        check_syntax(tokens)
        return Expander(self.motifs).expand(tokens)

    def _voice(self, name):
        if name not in self.voices:
            raise MelodyError(f"unknown voice {name}")
        return self.voices[name]

    def _run_motif(self, match):
        self.motifs[match[1]] = self._expand(match, 2)
        return []

    def _run_play(self, match):
        events = self._expand(match, 2)
        self.voices.setdefault(match[1], []).extend(events)
        return []

    def _run_show(self, match):
        return show_lines(match[1], self._voice(match[1]))

    def _run_range(self, match):
        return [range_line(match[1], self._voice(match[1]))]

    def _run_bars(self, match):
        voice, count, unit = match.groups()
        events = self._voice(voice)
        bar_length = Fraction(int(count), int(unit))
        return [f"{voice} in {count}/{unit}", *bar_lines(events, bar_length)]

    def _run_score(self, match):
        return score_lines(self.voices)


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)  # numbers in the input have no size limit
    interpreter = Interpreter()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("%"):
            continue
        try:
            for output in interpreter.run_line(line):
                print(output)
        except MelodyError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
