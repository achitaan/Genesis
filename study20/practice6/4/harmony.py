"""A music theory assistant.

    scale C# harmonic-minor         spell a scale
    chord Bb7#9                     spell a chord symbol
    name E G# B D                   find chord symbols for some notes
    interval C4 Ab4                 name the interval between two pitches
    transpose -m3 C E G Am7         move notes or chord symbols by an interval
    key C E G A D                   rank the major and minor keys for some notes
    roman Eb-major ii V7 I          turn roman numerals into chords
    analyse G-major Am D7 G         turn chords into roman numerals
    fret EADGBE C                   lowest shape of a chord on a stringed instrument
    freq A4 C4                      equal-tempered frequencies
    melody 3/4 C4:q E4:q. G4:e ...  bar a melody and check that the bars are full
"""
from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from functools import total_ordering

LETTERS = "CDEFGAB"
NATURAL = dict(zip(LETTERS, (0, 2, 4, 5, 7, 9, 11)))


class MusicError(ValueError):
    pass


def accidental_text(alter: int) -> str:
    return "#" * alter if alter >= 0 else "b" * -alter


@dataclass(frozen=True)
class Note:
    """A spelled pitch class: a letter 0-6 and a number of sharps."""

    letter: int
    alter: int = 0

    @classmethod
    def parse(cls, text: str) -> Note:
        found = re.fullmatch(r"([A-G])(#{0,2}|b{0,2})", text)
        if not found:
            raise MusicError(f"{text!r} is not a note")
        return cls(LETTERS.index(found[1]), len(found[2]) * (-1 if "b" in found[2] else 1))

    @property
    def semitone(self) -> int:
        return (NATURAL[LETTERS[self.letter]] + self.alter) % 12

    def __str__(self) -> str:
        return LETTERS[self.letter] + accidental_text(self.alter)

    def __add__(self, interval: Interval) -> Note:
        letter = (self.letter + interval.steps) % 7
        gap = (self.semitone + interval.semitones - NATURAL[LETTERS[letter]] + 6) % 12 - 6
        return Note(letter, gap)


@total_ordering
@dataclass(frozen=True)
class Pitch:
    note: Note
    octave: int

    @classmethod
    def parse(cls, text: str) -> Pitch:
        found = re.fullmatch(r"([A-G][#b]*)(\d)", text)
        if not found:
            raise MusicError(f"{text!r} is not a pitch such as C4")
        return cls(Note.parse(found[1]), int(found[2]))

    @property
    def midi(self) -> int:
        return 12 * (self.octave + 1) + NATURAL[LETTERS[self.note.letter]] + self.note.alter

    @property
    def staff(self) -> int:
        return 7 * self.octave + self.note.letter

    @property
    def frequency(self) -> float:
        return 440 * 2 ** ((self.midi - 69) / 12)

    def __lt__(self, other: Pitch) -> bool:
        return (self.staff, self.midi) < (other.staff, other.midi)

    def __str__(self) -> str:
        return f"{self.note}{self.octave}"


class Interval:
    """Steps on the staff and semitones, for example a minor third is (2, 3)."""

    SIZES = (0, 2, 4, 5, 7, 9, 11)
    PERFECT = (0, 3, 4)
    WORDS = {"P": "perfect", "M": "major", "m": "minor", "A": "augmented", "d": "diminished"}
    ORDINALS = ("unison", "second", "third", "fourth", "fifth", "sixth", "seventh")

    def __init__(self, steps: int, semitones: int) -> None:
        self.steps = steps
        self.semitones = semitones

    @classmethod
    def parse(cls, text: str) -> Interval:
        found = re.fullmatch(r"([+-]?)([PMmAd])([1-9]\d?)", text)
        if not found:
            raise MusicError(f"{text!r} is not an interval such as M3 or -P5")
        sign, quality, number = found[1], found[2], int(found[3]) - 1
        perfect = number % 7 in cls.PERFECT
        offsets = {"d": -1, "P": 0, "A": 1} if perfect else {"d": -2, "m": -1, "M": 0, "A": 1}
        if quality not in offsets:
            raise MusicError(f"there is no {cls.WORDS[quality]} {cls.ORDINALS[number % 7]}")
        size = cls.SIZES[number % 7] + 12 * (number // 7) + offsets[quality]
        return cls(-number, -size) if sign == "-" else cls(number, size)

    @classmethod
    def between(cls, low: Pitch, high: Pitch) -> Interval:
        return cls(high.staff - low.staff, high.midi - low.midi)

    def __str__(self) -> str:
        octaves, step = divmod(self.steps, 7)
        off = self.semitones - 12 * octaves - self.SIZES[step]
        names = {0: "perfect", 1: "augmented", -1: "diminished"} if step in self.PERFECT \
            else {0: "major", -1: "minor", 1: "augmented", -2: "diminished"}
        quality = names.get(off, "wildly altered")
        if octaves and step == 0:
            return f"{quality} octave" + (f" x{octaves}" if octaves > 1 else "")
        plus = {0: "", 1: " plus an octave"}.get(octaves, f" plus {octaves} octaves")
        return f"{quality} {self.ORDINALS[step]}{plus}"


def intervals(text: str) -> tuple[Interval, ...]:
    return tuple(map(Interval.parse, text.split()))


class Scale(Enum):
    MAJOR = "P1 M2 M3 P4 P5 M6 M7"
    MINOR = "P1 M2 m3 P4 P5 m6 m7"
    HARMONIC_MINOR = "P1 M2 m3 P4 P5 m6 M7"
    MELODIC_MINOR = "P1 M2 m3 P4 P5 M6 M7"
    DORIAN = "P1 M2 m3 P4 P5 M6 m7"
    PHRYGIAN = "P1 m2 m3 P4 P5 m6 m7"
    LYDIAN = "P1 M2 M3 A4 P5 M6 M7"
    MIXOLYDIAN = "P1 M2 M3 P4 P5 M6 m7"
    PENTATONIC = "P1 M2 M3 P5 M6"
    BLUES = "P1 m3 P4 d5 P5 m7"

    @classmethod
    def parse(cls, text: str) -> Scale:
        try:
            return cls[text.upper().replace("-", "_")]
        except KeyError:
            raise MusicError(f"unknown scale {text!r}") from None

    def on(self, tonic: Note) -> list[Note]:
        return [tonic + step for step in intervals(self.value)]


QUALITIES = {
    "": "P1 M3 P5", "m": "P1 m3 P5", "dim": "P1 m3 d5", "aug": "P1 M3 A5",
    "sus4": "P1 P4 P5", "sus2": "P1 M2 P5", "6": "P1 M3 P5 M6", "m6": "P1 m3 P5 M6",
    "7": "P1 M3 P5 m7", "maj7": "P1 M3 P5 M7", "m7": "P1 m3 P5 m7", "dim7": "P1 m3 d5 d7",
    "m7b5": "P1 m3 d5 m7", "9": "P1 M3 P5 m7 M9", "maj9": "P1 M3 P5 M7 M9",
    "m9": "P1 m3 P5 m7 M9", "7b9": "P1 M3 P5 m7 m9", "7#9": "P1 M3 P5 m7 A9",
}


@dataclass(frozen=True)
class Chord:
    root: Note
    quality: str
    bass: Note | None = None

    @classmethod
    def parse(cls, text: str) -> Chord:
        found = re.fullmatch(r"([A-G](?:##?|bb?)?)([^/]*)(?:/(.+))?", text)
        if not found or found[2] not in QUALITIES:
            raise MusicError(f"{text!r} is not a chord symbol I know")
        bass = Note.parse(found[3]) if found[3] else None
        return cls(Note.parse(found[1]), found[2], bass)

    @property
    def notes(self) -> list[Note]:
        tones = [self.root + step for step in intervals(QUALITIES[self.quality])]
        if self.bass is None:
            return tones
        return [self.bass] + [n for n in tones if n.semitone != self.bass.semitone]

    def moved(self, by: Interval) -> Chord:
        return Chord(self.root + by, self.quality, self.bass + by if self.bass else None)

    def __str__(self) -> str:
        return f"{self.root}{self.quality}" + (f"/{self.bass}" if self.bass else "")


def spelled(items: Iterable[object]) -> str:
    return " ".join(map(str, items))


# Commands ------------------------------------------------------------------

def scale(tonic: str, name: str = "major") -> str:
    return spelled(Scale.parse(name).on(Note.parse(tonic)))


def chord(symbol: str) -> str:
    return spelled(Chord.parse(symbol).notes)


def name_chord(*texts: str) -> str:
    notes = [Note.parse(text) for text in texts]
    wanted = {note.semitone for note in notes}
    found = []
    for root in dict.fromkeys(notes):
        for quality in QUALITIES:
            candidate = Chord(root, quality)
            if {n.semitone for n in candidate.notes} == wanted:
                inverted = root.semitone != notes[0].semitone
                found.append(Chord(root, quality, notes[0] if inverted else None))
    return ", ".join(map(str, found)) or "no common chord"


def interval(first: str, second: str) -> str:
    low, high = Pitch.parse(first), Pitch.parse(second)
    direction = ""
    if high < low:
        low, high, direction = high, low, " down"
    size = Interval.between(low, high)
    return f"{size}{direction}, {size.semitones} semitones"


def transpose(distance: str, *symbols: str) -> str:
    by = Interval.parse(distance)
    return spelled(Chord.parse(symbol).moved(by) for symbol in symbols)


def parse_key(text: str) -> tuple[Note, Scale]:
    tonic, _, mode = text.partition("-")
    return Note.parse(tonic), Scale.parse(mode or "major")


def guess_key(*texts: str) -> str:
    heard = [Note.parse(text) for text in texts]
    if not heard:
        raise MusicError("play some notes first")
    ranking = []
    for fifths, tonic_text in enumerate("Gb Db Ab Eb Bb F C G D A E B F#".split(), -6):
        for mode in (Scale.MAJOR, Scale.MINOR):
            tonic = Note.parse(tonic_text)
            if mode is Scale.MINOR:
                tonic += Interval.parse("-m3")
            tones = {note.semitone for note in mode.on(tonic)}
            outside = sum(note.semitone not in tones for note in heard)
            anchors = (heard[0] == tonic) + 2 * (heard[-1] == tonic)
            ranking.append((outside, -anchors, abs(fifths), f"{tonic} {mode.name.lower()}"))
    return "; ".join(f"{name} ({outside} outside)"
                     for outside, _, _, name in sorted(ranking)[:3])


ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII")
MINOR_FAMILY = {"m": "", "m7": "7", "m6": "6", "m9": "9", "dim": "o", "dim7": "o7", "m7b5": "h7"}


def roman(key: str, *numerals: str) -> str:
    tonic, mode = parse_key(key)
    degrees = mode.on(tonic)
    chords = []
    for numeral in numerals:
        found = re.fullmatch(r"([#b]?)([ivIV]+)(.*)", numeral)
        if not found or found[2].upper() not in ROMAN or not (
                found[2].isupper() or found[2].islower()):
            raise MusicError(f"{numeral!r} is not a roman numeral")
        position = ROMAN.index(found[2].upper())
        if position >= len(degrees):
            raise MusicError(f"the scale has no degree {found[2].upper()}")
        quality = found[3]
        if found[2].islower():
            quality = next((q for q, tail in MINOR_FAMILY.items() if tail == quality), "?")
        if quality not in QUALITIES:
            raise MusicError(f"unknown chord type in {numeral!r}")
        root = degrees[position]
        shift = {"#": 1, "b": -1, "": 0}[found[1]]
        chords.append(Chord(Note(root.letter, root.alter + shift), quality))
    return spelled(chords)


def analyse(key: str, *symbols: str) -> str:
    tonic, mode = parse_key(key)
    degrees = mode.on(tonic)
    if len(degrees) != 7:
        raise MusicError("analysis needs a seven-note scale")
    numerals = []
    for item in map(Chord.parse, symbols):
        position = next(i for i, note in enumerate(degrees) if note.letter == item.root.letter)
        text = accidental_text(item.root.alter - degrees[position].alter) + ROMAN[position]
        if item.quality in MINOR_FAMILY:
            text = text.replace(ROMAN[position], ROMAN[position].lower())
        numerals.append(text + MINOR_FAMILY.get(item.quality, item.quality))
    return spelled(numerals)


def fret(tuning: str, symbol: str) -> str:
    strings = [Note.parse(t) for t in re.findall(r"[A-G][#b]?", tuning)]
    if "".join(map(str, strings)) != tuning:
        raise MusicError(f"bad tuning {tuning!r}")
    tones = {note.semitone for note in Chord.parse(symbol).notes}
    lowest = [min((tone - s.semitone) % 12 for tone in tones) for s in strings]
    covered = {(s.semitone + f) % 12 for s, f in zip(strings, lowest)}
    missing = "" if covered == tones else f" (misses {len(tones - covered)} tone)"
    return "-".join(map(str, lowest)) + missing


def freq(*pitches: str) -> str:
    return "  ".join(f"{p}={p.frequency:.2f}Hz" for p in map(Pitch.parse, pitches))


LENGTHS = {"w": Fraction(1), "h": Fraction(1, 2), "q": Fraction(1, 4),
           "e": Fraction(1, 8), "s": Fraction(1, 16)}


def melody(meter: str, *events: str) -> str:
    if not re.fullmatch(r"[1-9]\d?/(2|4|8|16)", meter):
        raise MusicError(f"bad time signature {meter!r}")
    full = Fraction(meter)
    bars: list[list[str]] = [[]]
    filled = Fraction(0)
    pitches: list[Pitch] = []
    for event in events:
        pitch, _, length = event.partition(":")
        if length.rstrip(".") not in LENGTHS or length.count(".") > 2:
            raise MusicError(f"bad note length in {event!r}")
        if pitch != "r":
            pitches.append(Pitch.parse(pitch))
        if filled == full:
            bars.append([])
            filled = Fraction(0)
        dots = length.count(".")
        filled += LENGTHS[length[0]] * (2 - Fraction(1, 2 ** dots))
        if filled > full:
            raise MusicError(f"bar {len(bars)} is too long by {filled - full} at {event}")
        bars[-1].append(event)
    text = " | ".join(map(" ".join, bars))
    if filled < full:
        text += f" (last bar lacks {full - filled})"
    if pitches:
        text += f"\n    range {min(pitches)} to {max(pitches)}"
    return text


COMMANDS: dict[str, Callable[..., str]] = {
    "scale": scale, "chord": chord, "name": name_chord, "interval": interval,
    "transpose": transpose, "key": guess_key, "roman": roman, "analyse": analyse,
    "fret": fret, "freq": freq, "melody": melody,
}


def respond(words: Sequence[str]) -> str:
    command = COMMANDS.get(words[0])
    if command is None:
        return f"? no command {words[0]!r}"
    try:
        return command(*words[1:])
    except MusicError as error:
        return f"? {error}"
    except TypeError:
        return f"? {words[0]} was given the wrong number of arguments"


def main() -> None:
    for line in sys.stdin:
        words = line.split()
        if words and words[0] != "%":
            print(*words)
            print("   ", respond(words))


if __name__ == "__main__":
    main()
