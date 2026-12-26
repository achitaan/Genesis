#!/usr/bin/env python3
# Transpose chord charts, suggest a capo position and summarise the harmony.
import re
import string
import sys
from itertools import zip_longest

SHARPS = "C C# D D# E F F# G G# A A# B".split()
FLATS = "C Db D Eb E F Gb G Ab A Bb B".split()
FLAT_KEYS = {"F", "Bb", "Eb", "Ab", "Db", "Gb", "Dm", "Gm", "Cm", "Fm", "Bbm", "Ebm"}
OPEN_SHAPES = {"C", "A", "G", "E", "D", "Am", "Em", "Dm", "A7", "D7", "E7", "G7", "C7", "B7",
               "Cmaj7", "Fmaj7", "Am7", "Em7", "Dm7", "Dsus4", "Asus4", "Asus2", "Dsus2", "Cadd9"}
QUALITIES = r"(?:maj7|maj9|m7b5|m7|m6|m9|m|dim7|dim|aug|sus2|sus4|add9|7sus4|6|7|9|11|13)?"
CHORD = re.compile(rf"^([A-G][#b]?)({QUALITIES})(?:/([A-G][#b]?))?$")
ROMAN = ["I", "bII", "II", "bIII", "III", "IV", "#IV", "V", "bVI", "VI", "bVII", "VII"]
INTERVALS = {
    "": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10),
    "maj7": (0, 4, 7, 11), "maj9": (0, 4, 7, 11, 14), "6": (0, 4, 7, 9), "m6": (0, 3, 7, 9),
    "9": (0, 4, 7, 10, 14), "m9": (0, 3, 7, 10, 14), "11": (0, 7, 10, 14, 17),
    "13": (0, 4, 10, 14, 21), "add9": (0, 4, 7, 14), "sus2": (0, 2, 7), "sus4": (0, 5, 7),
    "7sus4": (0, 5, 7, 10), "dim": (0, 3, 6), "dim7": (0, 3, 6, 9), "m7b5": (0, 3, 6, 10),
    "aug": (0, 4, 8),
}
SECTION = re.compile(r"^\[(.+?)\](?:\s*x(\d+))?$")


def pitch(note):
    """Semitone number 0..11 for a note name such as F# or Bb."""
    base = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[note[0]]
    return (base + {"#": 1, "b": -1, "": 0}[note[1:]]) % 12


class Chord:
    def __init__(self, root, quality="", bass=None):
        self.root = root
        self.quality = quality
        self.bass = bass

    @classmethod
    def parse(cls, token):
        match = CHORD.match(token)
        if match is None:
            return None
        root, quality, bass = match.groups()
        return cls(pitch(root), quality, None if bass is None else pitch(bass))

    def shift(self, steps):
        bass = None if self.bass is None else (self.bass + steps) % 12
        return Chord((self.root + steps) % 12, self.quality, bass)

    def name(self, names):
        text = names[self.root] + self.quality
        return text if self.bass is None else f"{text}/{names[self.bass]}"

    def tones(self, names):
        """Note names from the bottom up, with a slash bass placed first."""
        notes = [(self.root + step) % 12 for step in INTERVALS[self.quality]]
        if self.bass is not None:
            notes = [self.bass] + [n for n in notes if n != self.bass]
        return " ".join(names[n] for n in notes)

    def is_minor(self):
        return self.quality.startswith("m") and not self.quality.startswith("maj")

    def degree(self, tonic):
        numeral = ROMAN[(self.root - tonic) % 12]
        if self.is_minor() or self.quality.startswith("dim"):
            numeral = numeral.lower()
        extension = self.quality[1:] if self.is_minor() else self.quality
        return numeral + extension


class Song:
    def __init__(self, title):
        self.title = title
        self.key = None
        self.target = None
        self.tempo = None
        self.beats = 4
        self.sections = []
        self.warnings = []

    def chords(self):
        for _, repeat, bars in self.sections:
            for _ in range(repeat):
                for bar in bars:
                    yield from (c for c in bar if c is not None)


def parse_key(text):
    chord = Chord.parse(text)
    if chord is None or chord.quality not in ("", "m") or chord.bass is not None:
        return None
    return chord


def read_bar(text, song, number):
    bar = []
    for token in text.split():
        if token in ("-", "."):
            bar.append(None)
            continue
        chord = Chord.parse(token)
        if chord is None:
            song.warnings.append(f"line {number}: '{token}' is not a chord")
        bar.append(chord)
    return bar


def read_songs(lines):
    songs, strays = [], []
    song = None
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        label, sep, value = line.partition(":")
        value = value.strip()
        if sep and label.lower() == "title":
            song = Song(string.capwords(value) or "Untitled")
            songs.append(song)
        elif song is None:
            strays.append(number)
        elif sep and label.lower() in ("key", "to"):
            key = parse_key(value)
            if key is None:
                song.warnings.append(f"line {number}: bad key '{value}'")
            elif label.lower() == "key":
                song.key = key
            else:
                song.target = key
        elif sep and label.lower() == "tempo":
            speed, _, meter = value.partition(" ")
            beats = meter.partition("/")[0] or "4"
            if speed.isdigit() and beats.isdigit() and 30 <= int(speed) <= 300 and int(beats):
                song.tempo, song.beats = int(speed), int(beats)
            else:
                song.warnings.append(f"line {number}: bad tempo '{value}'")
        elif match := SECTION.match(line):
            repeat = int(match[2] or 1)
            song.sections.append((match[1], max(repeat, 1), []))
        elif line.startswith("|"):
            if not song.sections:
                song.sections.append(("Intro", 1, []))
            for piece in line.strip("|").split("|"):
                song.sections[-1][2].append(read_bar(piece, song, number))
        else:
            song.warnings.append(f"line {number}: ignored '{line}'")
    return songs, strays


def spelling(key):
    label = key.name(SHARPS)
    flat_label = key.name(FLATS)
    return FLATS if label in FLAT_KEYS or flat_label in FLAT_KEYS else SHARPS


def best_capo(chords, names):
    """Fret 0-7 that turns the most chords into open shapes; lowest fret wins ties."""
    if not chords:
        return 0, 0.0
    scores = []
    for fret in range(8):
        hits = sum(c.shift(-fret).name(SHARPS) in OPEN_SHAPES for c in chords)
        scores.append((hits / len(chords), -fret))
    share, negated = max(scores)
    return -negated, share


def layout(bars, names, per_line=4):
    cells = [" ".join("." if c is None else c.name(names) for c in bar) or "%" for bar in bars]
    if not cells:
        return []
    rows = [cells[i:i + per_line] for i in range(0, len(cells), per_line)]
    widths = [max(map(len, column)) for column in zip_longest(*rows, fillvalue="")]
    return ["| " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)) + " |"
            for row in rows]


def running_time(song):
    bars = sum(repeat * len(section) for _, repeat, section in song.sections)
    seconds = round(bars * song.beats * 60 / song.tempo)
    return f"{bars} bars at {song.tempo} bpm: {seconds // 60}:{seconds % 60:02d}"


def render(song):
    out = [song.title, "=" * len(song.title)]
    everything = list(song.chords())
    key = song.key
    if key is None and everything:
        first = everything[-1]
        key = Chord(first.root, "m" if first.is_minor() else "")
        out.append(f"(no key given; assuming {key.name(spelling(key))} from the last chord)")
    if key is None:
        out.append("(empty chart)")
        return out + [f"  ! {w}" for w in song.warnings]
    target = song.target or key
    if target.quality != key.quality:
        song.warnings.append("cannot change between major and minor; keeping the mode")
        target = Chord(target.root, key.quality)
    steps = (target.root - key.root) % 12
    names = spelling(target)
    signed = steps if steps <= 6 else steps - 12
    out.append(f"Key of {target.name(names)}" + (f" ({signed:+d} from {key.name(spelling(key))})" if steps else ""))
    for label, repeat, bars in song.sections:
        out.append(f"[{label}]" + (f" x{repeat}" if repeat > 1 else ""))
        moved = [[c if c is None else c.shift(steps) for c in bar] for bar in bars]
        out.extend("  " + row for row in layout(moved, names))

    shifted = [c.shift(steps) for c in everything]
    if not shifted:
        return out + [f"  ! {w}" for w in song.warnings]
    counts = {}
    for chord in shifted:
        counts[chord.name(names)] = counts.get(chord.name(names), 0) + 1
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
    if song.tempo:
        out.append(running_time(song))
    distinct = {chord.name(names): chord for chord in shifted}
    out.append("Most used: " + ", ".join(f"{n} ({c})" for n, c in top))
    out.append("Chord notes:")
    out.extend(f"  {name:<7} {distinct[name].tones(names)}" for name, _ in top)
    degrees = []
    for chord in shifted:
        numeral = chord.degree(target.root)
        if not degrees or degrees[-1] != numeral:
            degrees.append(numeral)
    out.append("Progression: " + "-".join(degrees[:12]) + ("..." if len(degrees) > 12 else ""))
    fret, share = best_capo(shifted, names)
    if fret:
        shapes = sorted({c.shift(-fret).name(SHARPS) for c in shifted})
        out.append(f"Capo {fret}: play {', '.join(shapes)} ({share:.0%} open)")
    else:
        out.append(f"No capo needed ({share:.0%} open shapes)")
    out.extend(f"  ! {w}" for w in song.warnings)
    return out


def main():
    songs, strays = read_songs(sys.stdin)
    if not songs:
        print("No songs found.")
    for index, song in enumerate(songs):
        if index:
            print()
        print("\n".join(render(song)))
    if strays:
        print(f"\nLines before the first title: {', '.join(map(str, strays))}")


if __name__ == "__main__":
    main()
