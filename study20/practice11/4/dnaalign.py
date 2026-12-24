"""DNA sequence alignment and motif finding.

    >name                     start a sequence (FASTA; lines follow)
    @score MATCH MISMATCH GAP_OPEN GAP_EXTEND
    @global A B | @local A B  pairwise alignment (affine gaps)
    @motif PATTERN [NAME]     IUPAC pattern search on both strands
    @stats NAME | @orfs NAME [MINCODONS] | @revcomp NAME
    @shared K                 k-mers present in every sequence
"""
import re
import sys
import textwrap
from collections import Counter
from functools import partial, reduce
from itertools import product
from typing import NamedTuple

IUPAC = {
    "A": "A", "C": "C", "G": "G", "T": "T", "R": "AG", "Y": "CT", "S": "CG",
    "W": "AT", "K": "GT", "M": "AC", "B": "CGT", "D": "AGT", "H": "ACT",
    "V": "ACG", "N": "ACGT",
}
COMPLEMENT = str.maketrans("ACGTRYSWKMBDHVN", "TGCAYRSWMKVHDBN")
CODONS = dict(zip(
    map("".join, product("TCAG", repeat=3)),
    "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG"))
LIMIT = 2000
NEG = float("-inf")


class Scoring(NamedTuple):
    match: int = 2
    mismatch: int = -1
    open: int = -4
    extend: int = -1


class Alignment(NamedTuple):
    score: int
    top: str
    bottom: str
    start_a: int
    start_b: int

    @property
    def markers(self):
        return "".join("|" if x == y else " " if "-" in (x, y) else "."
                       for x, y in zip(self.top, self.bottom))


def reverse_complement(sequence):
    return sequence.translate(COMPLEMENT)[::-1]


def align(a, b, scoring, local=False):
    """Gotoh's algorithm: three matrices for match, gap-in-b and gap-in-a."""
    rows, cols = len(a) + 1, len(b) + 1
    M = [[NEG] * cols for _ in range(rows)]
    X = [[NEG] * cols for _ in range(rows)]
    Y = [[NEG] * cols for _ in range(rows)]
    M[0][0] = 0
    first_gap = scoring.open + scoring.extend
    for i in range(1, rows):
        X[i][0] = scoring.open + i * scoring.extend
    for j in range(1, cols):
        Y[0][j] = scoring.open + j * scoring.extend
    if local:
        for i in range(rows):
            M[i][0] = 0
        for j in range(cols):
            M[0][j] = 0
    best = (0, 0, 0)
    for i in range(1, rows):
        for j in range(1, cols):
            pair = scoring.match if a[i - 1] == b[j - 1] else scoring.mismatch
            diagonal = max(M[i-1][j-1], X[i-1][j-1], Y[i-1][j-1]) + pair
            M[i][j] = max(diagonal, 0) if local else diagonal
            X[i][j] = max(M[i-1][j] + first_gap, X[i-1][j] + scoring.extend,
                          Y[i-1][j] + first_gap)
            Y[i][j] = max(M[i][j-1] + first_gap, Y[i][j-1] + scoring.extend,
                          X[i][j-1] + first_gap)
            if local and M[i][j] > best[0]:
                best = (M[i][j], i, j)

    if local:
        score, i, j = best
        layer = "M"
    else:
        i, j = len(a), len(b)
        score, layer = max((M[i][j], "M"), (X[i][j], "X"), (Y[i][j], "Y"),
                           key=lambda item: item[0])
    top, bottom = [], []
    tables = {"M": M, "X": X, "Y": Y}
    while i > 0 or j > 0:
        if local and (i == 0 or j == 0 or (layer == "M" and M[i][j] == 0)):
            break
        value = tables[layer][i][j]
        if layer == "M":
            pair = scoring.match if a[i - 1] == b[j - 1] else scoring.mismatch
            top.append(a[i - 1])
            bottom.append(b[j - 1])
            i, j = i - 1, j - 1
            layer = next((k for k in "MXY" if tables[k][i][j] + pair == value), "M")
        elif layer == "X":
            top.append(a[i - 1])
            bottom.append("-")
            i -= 1
            if j == 0:
                layer = "X" if i else "M"
            elif X[i][j] + scoring.extend != value:
                layer = "M" if M[i][j] + first_gap == value else "Y"
        else:
            top.append("-")
            bottom.append(b[j - 1])
            j -= 1
            if i == 0:
                layer = "Y" if j else "M"
            elif Y[i][j] + scoring.extend != value:
                layer = "M" if M[i][j] + first_gap == value else "X"
    return Alignment(score, "".join(reversed(top)), "".join(reversed(bottom)), i, j)


def find_motif(pattern, sequence):
    """Yield (position, strand, hit); lookahead allows overlapping hits."""
    body = "".join(f"[{IUPAC[base]}]" for base in pattern)
    regex = re.compile(f"(?=({body}))")
    for m in regex.finditer(sequence):
        yield m.start() + 1, "+", m[1]
    mirrored = reverse_complement(sequence)
    for m in regex.finditer(mirrored):
        yield len(sequence) - m.start() - len(pattern) + 1, "-", m[1]


def open_reading_frames(sequence, minimum):
    for strand, text in (("+", sequence), ("-", reverse_complement(sequence))):
        for frame in range(3):
            protein = "".join(CODONS.get(text[i:i + 3], "X")
                              for i in range(frame, len(text) - 2, 3))
            for m in re.finditer(r"M[^*]*\*", protein):
                if len(m[0]) - 1 >= minimum:
                    yield strand, frame + 1, m[0][:-1]


def kmers(k, sequence):
    return Counter(sequence[i:i + k] for i in range(len(sequence) - k + 1))


class Workbench:
    def __init__(self):
        self.sequences = {}
        self.scoring = Scoring()
        self.current = None

    def get(self, name):
        try:
            sequence = self.sequences[name]
        except KeyError:
            raise ValueError(f"no sequence named {name}") from None
        if not sequence:
            raise ValueError(f"sequence {name} is empty")
        return sequence

    def header(self, name):
        if not name or name in self.sequences:
            raise ValueError(f"missing or duplicate sequence name {name!r}")
        self.sequences[name] = ""
        self.current = name

    def data(self, text):
        if self.current is None:
            raise ValueError("sequence data outside a record")
        text = text.upper()
        if bad := sorted(set(text) - set("ACGTN")):
            raise ValueError(f"invalid bases {''.join(bad)} in {self.current}")
        if len(self.sequences[self.current]) + len(text) > LIMIT:
            raise ValueError(f"sequence {self.current} exceeds {LIMIT} bases")
        self.sequences[self.current] += text

    def cmd_score(self, *values):
        if len(values) != 4:
            raise ValueError("@score needs four integers")
        scoring = Scoring(*map(int, values))
        if scoring.open > 0 or scoring.extend > 0:
            raise ValueError("gap penalties must not be positive")
        self.scoring = scoring
        print(f"scoring set: {scoring}")

    def cmd_align(self, first, second, *, local):
        result = align(self.get(first), self.get(second), self.scoring, local)
        kind = "local" if local else "global"
        print(f"{kind} {first} x {second}: score {result.score}")
        if not result.top:
            print("  (no aligned region)")
            return
        identity = result.markers.count("|") / len(result.top)
        print(f"  identity {identity:.1%}, starts {result.start_a + 1}"
              f"/{result.start_b + 1}")
        for offset in range(0, len(result.top), 50):
            for row in (result.top, result.markers, result.bottom):
                print("   ", row[offset:offset + 50].rstrip())

    def cmd_motif(self, pattern, name=None):
        pattern = pattern.upper()
        if unknown := sorted(set(pattern) - IUPAC.keys()):
            raise ValueError(f"unknown IUPAC codes: {', '.join(unknown)}")
        names = [name] if name else list(self.sequences)
        print(f"motif {pattern}:")
        for each in names:
            hits = sorted(find_motif(pattern, self.get(each)))
            shown = ", ".join(f"{pos}{strand}{hit}" for pos, strand, hit in hits[:8])
            more = f" (+{len(hits) - 8} more)" if len(hits) > 8 else ""
            print(f"  {each}: {len(hits)} hit(s) {shown}{more}".rstrip())

    def cmd_stats(self, name):
        sequence = self.get(name)
        counts = Counter(sequence)
        gc = (counts["G"] + counts["C"]) / len(sequence)
        composition = " ".join(f"{b}={counts[b]}" for b in "ACGTN" if counts[b])
        print(f"{name}: length {len(sequence)}, GC {gc:.1%}, {composition}")
        if len(sequence) >= 2:
            word, n = min(kmers(2, sequence).items(), key=lambda kv: (-kv[1], kv[0]))
            print(f"  most frequent dinucleotide {word} x{n}")

    def cmd_orfs(self, name, minimum="3"):
        found = list(open_reading_frames(self.get(name), int(minimum)))
        print(f"ORFs in {name} (>= {minimum} codons): {len(found)}")
        for strand, frame, protein in found:
            print(f"  {strand}{frame} {textwrap.shorten(protein, 60)}")

    def cmd_revcomp(self, name):
        print(f"revcomp {name}:")
        print(textwrap.fill(reverse_complement(self.get(name)), 60,
                            initial_indent="  ", subsequent_indent="  "))

    def cmd_shared(self, k):
        size = int(k)
        tables = [kmers(size, seq) for seq in self.sequences.values() if seq]
        if size < 1 or len(tables) < 2:
            raise ValueError("@shared needs k >= 1 and two or more sequences")
        common = reduce(lambda a, b: a & b, tables)
        words = sorted(common, key=lambda w: (-common[w], w))
        print(f"shared {size}-mers: {len(words)}" +
              (f" -> {' '.join(words[:10])}" if words else ""))

    def run(self, line):
        if line.startswith(">"):
            self.header(line[1:].strip())
        elif line.startswith("@"):
            self.current = None
            verb, *args = line[1:].split() or [""]
            commands = {
                "score": self.cmd_score, "motif": self.cmd_motif,
                "stats": self.cmd_stats, "orfs": self.cmd_orfs,
                "revcomp": self.cmd_revcomp, "shared": self.cmd_shared,
                "global": partial(self.cmd_align, local=False),
                "local": partial(self.cmd_align, local=True),
            }
            if verb not in commands:
                raise ValueError(f"unknown directive @{verb}")
            try:
                commands[verb](*args)
            except TypeError:
                raise ValueError(f"wrong number of arguments for @{verb}") from None
        else:
            self.data(line)


def main():
    bench = Workbench()
    for number, raw in enumerate(sys.stdin, 1):
        if not (line := raw.strip()) or line.startswith(";"):
            continue
        try:
            bench.run(line)
        except ValueError as error:
            print(f"! line {number}: {error}")


if __name__ == "__main__":
    main()
