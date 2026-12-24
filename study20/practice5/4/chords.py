#!/usr/bin/env python3
"""Music theory helper.

    chord SYMBOL...            spell chords such as C, F#m7, Bbmaj7/D
    name NOTE NOTE ...         name the chord made by some notes
    scale TONIC MODE           list a scale
    key TONIC MODE             diatonic triads with roman numerals
    interval NOTE NOTE         the interval going up
    transpose N SYMBOL...      move chords by N semitones
    progression TONIC ROMAN... e.g. progression G I vi IV V
    freq NOTE OCTAVE           equal temperament frequency
"""

import re
import sys
from dataclasses import dataclass
from enum import Enum

LETTERS = "CDEFGAB"
NATURAL = (0, 2, 4, 5, 7, 9, 11)


class TheoryError(Exception):
    pass


@dataclass(frozen=True)
class Note:
    letter: int        # index into LETTERS
    accidental: int    # +1 per sharp, -1 per flat

    @classmethod
    def parse(cls, text: str) -> "Note":
        match = re.fullmatch(r"([A-G])(#{0,2}|b{0,2})", text)
        if not match:
            raise TheoryError(f"not a note: {text}")
        letter, marks = match.groups()
        return cls(LETTERS.index(letter), marks.count("#") - marks.count("b"))

    @property
    def pitch(self) -> int:
        return (NATURAL[self.letter] + self.accidental) % 12

    def up(self, steps: int, semitones: int) -> "Note":
        """The note `steps` letters and `semitones` half steps higher."""
        letter = (self.letter + steps) % 7
        wanted = (self.pitch + semitones) % 12
        accidental = (wanted - NATURAL[letter] + 6) % 12 - 6
        return Note(letter, accidental)

    def __str__(self) -> str:
        mark = "#" if self.accidental > 0 else "b"
        return LETTERS[self.letter] + mark * abs(self.accidental)


class Quality(Enum):
    MAJOR = ("", (0, 4, 7))
    MINOR = ("m", (0, 3, 7))
    DIMINISHED = ("dim", (0, 3, 6))
    AUGMENTED = ("aug", (0, 4, 8))
    SUS2 = ("sus2", (0, 2, 7))
    SUS4 = ("sus4", (0, 5, 7))
    DOMINANT7 = ("7", (0, 4, 7, 10))
    MAJOR7 = ("maj7", (0, 4, 7, 11))
    MINOR7 = ("m7", (0, 3, 7, 10))
    HALF_DIMINISHED = ("m7b5", (0, 3, 6, 10))
    DIMINISHED7 = ("dim7", (0, 3, 6, 9))

    def __init__(self, suffix, semitones):
        self.suffix = suffix
        self.semitones = semitones

    @property
    def letter_steps(self) -> tuple[int, ...]:
        match self:
            case Quality.SUS2:
                return (0, 1, 4)
            case Quality.SUS4:
                return (0, 3, 4)
            case _:
                return (0, 2, 4, 6)[:len(self.semitones)]


BY_SUFFIX = {q.suffix: q for q in Quality}


@dataclass(frozen=True)
class Chord:
    root: Note
    quality: Quality
    bass: Note | None = None

    @classmethod
    def parse(cls, symbol: str) -> "Chord":
        head, slash, bass_text = symbol.partition("/")
        match = re.fullmatch(r"([A-G](?:#{1,2}|b{1,2})?)(.*)", head)
        if not match or match[2] not in BY_SUFFIX:
            raise TheoryError(f"unknown chord: {symbol}")
        chord = cls(Note.parse(match[1]), BY_SUFFIX[match[2]])
        if not slash:
            return chord
        bass = Note.parse(bass_text)
        if bass.pitch not in {n.pitch for n in chord.notes}:
            raise TheoryError(f"{bass} is not part of {head}")
        return cls(chord.root, chord.quality, bass)

    @property
    def notes(self) -> list[Note]:
        pairs = zip(self.quality.letter_steps, self.quality.semitones)
        return [self.root.up(step, semi) for step, semi in pairs]

    def voiced(self) -> list[Note]:
        if self.bass is None:
            return self.notes
        start = next(i for i, n in enumerate(self.notes) if n.pitch == self.bass.pitch)
        return self.notes[start:] + self.notes[:start]

    def __str__(self) -> str:
        slash = f"/{self.bass}" if self.bass else ""
        return f"{self.root}{self.quality.suffix}{slash}"


MODES = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "harmonic": (0, 2, 3, 5, 7, 8, 11),
}

# letter distance -> (name, semitones of the major or perfect form)
INTERVALS = [("unison", 0), ("second", 2), ("third", 4), ("fourth", 5),
             ("fifth", 7), ("sixth", 9), ("seventh", 11)]
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII"]


def scale(tonic: Note, mode: str) -> list[Note]:
    if mode not in MODES:
        raise TheoryError(f"unknown mode: {mode}")
    return [tonic.up(step, semi) for step, semi in enumerate(MODES[mode])]


def triad_at(notes: list[Note], degree: int) -> Chord:
    root, third, fifth = (notes[(degree + i) % 7] for i in (0, 2, 4))
    shape = tuple((n.pitch - root.pitch) % 12 for n in (root, third, fifth))
    for quality in Quality:
        if quality.semitones == shape:
            return Chord(root, quality)
    raise TheoryError(f"no triad on {root}")


def numeral(degree: int, quality: Quality) -> str:
    text = ROMAN[degree]
    match quality:
        case Quality.MINOR:
            return text.lower()
        case Quality.DIMINISHED:
            return text.lower() + "°"
        case Quality.AUGMENTED:
            return text + "+"
        case _:
            return text


def interval_name(low: Note, high: Note) -> str:
    distance = (high.letter - low.letter) % 7
    name, reference = INTERVALS[distance]
    delta = ((high.pitch - low.pitch) % 12 - reference + 6) % 12 - 6
    perfect = distance in (0, 3, 4)
    if perfect:
        words = {-1: "diminished", 0: "perfect", 1: "augmented"}
    else:
        words = {-2: "diminished", -1: "minor", 0: "major", 1: "augmented"}
    if delta not in words:
        raise TheoryError(f"{low} to {high} is too exotic to name")
    return f"{words[delta]} {name}"


def identify(notes: list[Note]) -> list[Chord]:
    pitches = {n.pitch for n in notes}
    found = []
    for root in notes:
        for quality in Quality:
            if {(root.pitch + s) % 12 for s in quality.semitones} == pitches:
                bass = None if root.pitch == notes[0].pitch else notes[0]
                chord = Chord(root, quality, bass)
                if chord not in found:
                    found.append(chord)
    # Root position readings come first.
    return sorted(found, key=lambda c: c.bass is not None)


def cmd_chord(args):
    for symbol in args:
        chord = Chord.parse(symbol)
        print(f"{chord}: {' '.join(map(str, chord.voiced()))}")


def cmd_name(args):
    if len(args) < 3:
        raise TheoryError("name needs at least three notes")
    matches = identify([Note.parse(a) for a in args])
    label = " or ".join(map(str, matches)) if matches else "no known chord"
    print(f"{' '.join(args)} = {label}")


def cmd_scale(args):
    tonic, mode = args
    print(f"{tonic} {mode}: {' '.join(map(str, scale(Note.parse(tonic), mode)))}")


def cmd_key(args):
    tonic, mode = args
    notes = scale(Note.parse(tonic), mode)
    triads = [triad_at(notes, d) for d in range(7)]
    cells = [f"{numeral(d, c.quality)}={c}" for d, c in enumerate(triads)]
    print(f"key of {tonic} {mode}: {'  '.join(cells)}")


def cmd_interval(args):
    low, high = map(Note.parse, args)
    semitones = (high.pitch - low.pitch) % 12
    print(f"{low} up to {high}: {interval_name(low, high)} ({semitones} semitones)")


def cmd_transpose(args):
    offset, *symbols = args
    try:
        semitones = int(offset)
    except ValueError:
        raise TheoryError(f"bad offset: {offset}") from None
    if not symbols:
        raise TheoryError("nothing to transpose")
    # Spell the new root with the fewest accidentals, preferring its usual name.
    names = "C Db D Eb E F F# G Ab A Bb B".split()

    def shift(note):
        return Note.parse(names[(note.pitch + semitones) % 12])

    moved = []
    for chord in map(Chord.parse, symbols):
        bass = shift(chord.bass) if chord.bass else None
        moved.append(Chord(shift(chord.root), chord.quality, bass))
    print(f"{' '.join(symbols)} {semitones:+d} -> {' '.join(map(str, moved))}")


def cmd_progression(args):
    tonic, *numerals = args
    if not numerals:
        raise TheoryError("progression needs at least one roman numeral")
    notes = scale(Note.parse(tonic), "major")
    chords = []
    for text in numerals:
        base = text.rstrip("7")
        if base.upper() not in ROMAN:
            raise TheoryError(f"bad roman numeral: {text}")
        degree = ROMAN.index(base.upper())
        quality = Quality.MINOR if base.islower() else Quality.MAJOR
        if text.endswith("7"):
            if quality is Quality.MINOR:
                quality = Quality.MINOR7
            else:
                quality = Quality.DOMINANT7 if degree == 4 else Quality.MAJOR7
        chords.append(Chord(notes[degree], quality))
    print(f"in {tonic}: {' | '.join(map(str, chords))}")


def cmd_freq(args):
    name, octave_text = args
    note = Note.parse(name)
    if not octave_text.isdigit() or int(octave_text) > 8:
        raise TheoryError(f"octave must be 0-8, got {octave_text}")
    # Count from A4; the octave number follows the letter, so B#3 sounds as C4.
    midi = 12 * (int(octave_text) + 1) + NATURAL[note.letter] + note.accidental
    print(f"{note}{octave_text}: {440 * 2 ** ((midi - 69) / 12):.2f} Hz")


COMMANDS = {
    "chord": cmd_chord,
    "name": cmd_name,
    "scale": cmd_scale,
    "key": cmd_key,
    "interval": cmd_interval,
    "transpose": cmd_transpose,
    "progression": cmd_progression,
    "freq": cmd_freq,
}


def main():
    for lineno, line in enumerate(sys.stdin, 1):
        parts = line.split()
        if not parts or parts[0] == "//":
            continue
        command, args = parts[0], parts[1:]
        try:
            if command not in COMMANDS:
                raise TheoryError(f"unknown command: {command}")
            if not args:
                raise TheoryError(f"{command} needs arguments")
            COMMANDS[command](args)
        except TheoryError as err:
            print(f"line {lineno}: {err}")
        except ValueError:
            print(f"line {lineno}: wrong number of arguments for {command}")


if __name__ == "__main__":
    main()
