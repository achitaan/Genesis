"""Sequence analysis over FASTA records.

Records (">name description", then sequence lines) and analysis requests
("@tool arguments") may be interleaved.  Requests run after all the records
have been read, in order.
"""
import re
import sys
from collections import Counter, OrderedDict
from functools import lru_cache
from itertools import groupby, product, takewhile, zip_longest

BASES = "TCAG"
AMINO = "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG"
CODON_TABLE = dict(zip(map("".join, product(BASES, repeat=3)), AMINO))
COMPLEMENT = str.maketrans("ACGTN", "TGCAN")

# Degenerate letters allowed in motifs and restriction sites.
IUPAC = {
    "A": "A", "C": "C", "G": "G", "T": "T", "R": "[AG]", "Y": "[CT]", "S": "[CG]",
    "W": "[AT]", "K": "[GT]", "M": "[AC]", "N": "[ACGT]",
}

ENZYMES = {            # site, offset of the cut on the forward strand
    "EcoRI": ("GAATTC", 1),
    "BamHI": ("GGATCC", 1),
    "SmaI": ("CCCGGG", 3),
    "HinfI": ("GANTC", 1),
}

# Average residue masses in daltons.
RESIDUE_MASS = {
    "G": 57.0519, "A": 71.0788, "S": 87.0782, "P": 97.1167, "V": 99.1326, "T": 101.1051,
    "C": 103.1388, "L": 113.1594, "I": 113.1594, "N": 114.1038, "D": 115.0886,
    "Q": 128.1307, "K": 128.1741, "E": 129.1155, "M": 131.1926, "H": 137.1411,
    "F": 147.1766, "R": 156.1875, "Y": 163.1760, "W": 186.2132, "X": 110.0,
}
WATER = 18.0153


class ToolError(Exception):
    pass


# Reading

def read_input(stream):
    """Split the stream into an ordered name -> sequence map and a request list."""
    records, requests = OrderedDict(), []
    name = None
    for number, raw in enumerate(stream, 1):
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("@"):
            requests.append(line[1:].split())
        elif line.startswith(">"):
            name = (line[1:].split() or [f"unnamed{number}"])[0]
            if name in records:
                warn(number, f"duplicate record {name}, keeping the first")
                name = None
            else:
                records[name] = []
        elif name is None:
            warn(number, "sequence data outside a usable record")
        else:
            letters = re.sub(r"[\s\d]", "", line).upper().replace("U", "T")
            unknown = set(letters) - set("ACGTN")
            if unknown:
                warn(number, f"{name}: replaced {''.join(sorted(unknown))} by N")
                letters = re.sub("[^ACGTN]", "N", letters)
            records[name].append(letters)
    return {n: "".join(parts) for n, parts in records.items()}, requests


def warn(number, text):
    print(f"warning, line {number}: {text}")


# Building blocks

def reverse_complement(dna):
    return dna.translate(COMPLEMENT)[::-1]


def codons(dna, frame=0):
    return (dna[i:i + 3] for i in range(frame, len(dna) - 2, 3))


def translate(dna, frame=0):
    return "".join(CODON_TABLE.get(codon, "X") for codon in codons(dna, frame))


def open_frames(dna, shortest):
    """Yield (strand, start, end, protein) in forward coordinates, from 1."""
    size = len(dna)
    for strand, text in (("+", dna), ("-", reverse_complement(dna))):
        for frame in range(3):
            protein = translate(text, frame)
            for hit in re.finditer(r"M[^*]*\*", protein):
                if hit.end() - hit.start() - 1 < shortest:
                    continue
                start, end = frame + 3 * hit.start(), frame + 3 * hit.end()
                if strand == "-":
                    start, end = size - end, size - start
                yield strand, start + 1, end, hit.group()[:-1]


def motif_positions(motif, dna):
    try:
        pattern = "".join(IUPAC[letter] for letter in motif.upper())
    except KeyError as missing:
        raise ToolError(f"bad motif letter {missing}") from None
    return [m.start() for m in re.finditer(f"(?={pattern})", dna)]


def align(a, b, match=2, mismatch=-1, gap=-2, local=False):
    """Needleman-Wunsch, or Smith-Waterman when local; returns score and rows."""
    floor = 0 if local else float("-inf")
    grid = [[0 if local else j * gap for j in range(len(b) + 1)]]
    for i, x in enumerate(a, 1):
        above = grid[-1]
        row = [0 if local else i * gap]
        for j, y in enumerate(b, 1):
            row.append(max(floor,
                           above[j - 1] + (match if x == y else mismatch),
                           above[j] + gap,
                           row[j - 1] + gap))
        grid.append(row)
    if local:
        score, i, j = max((value, -i, -j) for i, row in enumerate(grid)
                          for j, value in enumerate(row))
        i, j = -i, -j
    else:
        i, j = len(a), len(b)
        score = grid[i][j]
    top, bottom = [], []
    while (i or j) and not (local and grid[i][j] == 0):
        here = grid[i][j]
        if i and j and here == grid[i - 1][j - 1] + (match if a[i - 1] == b[j - 1] else mismatch):
            i, j = i - 1, j - 1
            top.append(a[i])
            bottom.append(b[j])
        elif i and here == grid[i - 1][j] + gap:
            i -= 1
            top.append(a[i])
            bottom.append("-")
        else:
            j -= 1
            top.append("-")
            bottom.append(b[j])
    return score, "".join(reversed(top)), "".join(reversed(bottom))


def distance(a, b):
    """Edit distance by memoised recursion on the suffixes."""
    @lru_cache(maxsize=None)
    def go(i, j):
        if i == len(a) or j == len(b):
            return len(a) - i + len(b) - j
        if a[i] == b[j]:
            return go(i + 1, j + 1)
        return 1 + min(go(i + 1, j), go(i, j + 1), go(i + 1, j + 1))
    return go(0, 0)


def cluster(names, gap):
    """Average-linkage (UPGMA) clustering; returns the tree in Newick form."""
    groups = {name: (name, 1, 0.0) for name in names}
    gaps = {frozenset((a, b)): gap(a, b) for a in names for b in names if a < b}
    while len(groups) > 1:
        pair = min(gaps, key=lambda p: (gaps[p], sorted(p)))
        a, b = sorted(pair)
        height = gaps.pop(pair) / 2
        (left, n, low_a), (right, m, low_b) = groups.pop(a), groups.pop(b)
        joined = f"({left}:{height - low_a:.2f},{right}:{height - low_b:.2f})"
        for other in groups:
            total = n * gaps.pop(frozenset((a, other))) + m * gaps.pop(frozenset((b, other)))
            gaps[frozenset((joined, other))] = total / (n + m)
        groups[joined] = (joined, n + m, height)
    return next(iter(groups)) + ";"


# Tools: each yields lines of output

def tool_stats(records, *names):
    yield f"{'name':<10}{'length':>7}{'GC%':>7}{'Tm':>7}  composition"
    for name in names or records:
        dna = fetch(records, name)
        counts = Counter(dna)
        known = len(dna) - counts["N"]
        gc = counts["G"] + counts["C"]
        share = f"{100 * gc / known:.1f}" if known else "-"
        # Wallace rule for short oligos, the GC formula otherwise.
        if known < 14:
            melting = 2 * (known - gc) + 4 * gc
        else:
            melting = 64.9 + 41 * (gc - 16.4) / known
        makeup = " ".join(f"{base}{counts[base]}" for base in "ACGTN" if counts[base])
        yield f"{name:<10}{len(dna):>7}{share:>7}{melting:>7.1f}  {makeup}"


def tool_revcomp(records, name):
    yield from wrap(reverse_complement(fetch(records, name)))


def tool_translate(records, name, frame="1"):
    if frame not in ("1", "2", "3", "-1", "-2", "-3"):
        raise ToolError(f"frame {frame} is not one of 1 2 3 -1 -2 -3")
    dna = fetch(records, name)
    if frame.startswith("-"):
        dna = reverse_complement(dna)
    yield from wrap(translate(dna, abs(int(frame)) - 1))


def tool_orfs(records, name, shortest="3"):
    found = sorted(open_frames(fetch(records, name), number(shortest)),
                   key=lambda orf: (-len(orf[3]), orf[1]))
    for strand, start, end, protein in found:
        mass = WATER + sum(RESIDUE_MASS[residue] for residue in protein)
        yield f"{strand} {start}..{end} {len(protein)} aa {mass:.1f} Da {protein}"
    if not found:
        yield "none"


def tool_find(records, motif):
    found = False
    for name, dna in records.items():
        forward = motif_positions(motif, dna)
        backward = motif_positions(motif, reverse_complement(dna))
        backward = sorted(len(dna) - p - len(motif) for p in backward)
        if forward or backward:
            found = True
            show = lambda hits: ",".join(str(p + 1) for p in hits) or "-"
            yield f"{name}: + {show(forward)}  - {show(backward)}"
    if not found:
        yield "no matches"


def tool_digest(records, name, *enzymes):
    dna = fetch(records, name)
    cuts = {0, len(dna)}
    for enzyme in enzymes or ENZYMES:
        if enzyme not in ENZYMES:
            raise ToolError(f"unknown enzyme {enzyme}")
        site, offset = ENZYMES[enzyme]
        cuts.update(p + offset for p in motif_positions(site, dna))
    cuts = sorted(cuts)
    yield f"{len(cuts) - 1} fragments: " + " ".join(
        str(end - start) for start, end in zip(cuts, cuts[1:]))


def tool_align(records, first, second, mode="global"):
    if mode not in ("global", "local"):
        raise ToolError(f"unknown mode {mode}")
    score, top, bottom = align(fetch(records, first), fetch(records, second),
                               local=mode == "local")
    same = sum(x == y for x, y in zip(top, bottom))
    yield f"score {score}, identity {same}/{len(top)}"
    middle = "".join("|" if x == y else " " if "-" in (x, y) else "." for x, y in zip(top, bottom))
    for rows in zip_longest(*map(wrap, (top, middle, bottom)), fillvalue=""):
        yield from (row.rstrip() for row in rows)


def tool_tree(records, *names):
    names = list(dict.fromkeys(names or records))
    if len(names) < 2:
        raise ToolError("a tree needs two sequences")
    sequences = {name: fetch(records, name) for name in names}
    if max(map(len, sequences.values())) > 200:
        raise ToolError("sequences longer than 200 bases")
    yield cluster(names, lambda a, b: distance(sequences[a], sequences[b]))


def tool_usage(records, name):
    counts = Counter(codon for codon in codons(fetch(records, name)) if codon in CODON_TABLE)
    by_amino = sorted(counts, key=lambda codon: (CODON_TABLE[codon], codon))
    for amino, group in groupby(by_amino, key=CODON_TABLE.get):
        yield f"{amino}: " + " ".join(f"{codon}={counts[codon]}" for codon in group)


def tool_primer(records, name, size="10"):
    """The longest common start of the record with every other, and end primers."""
    dna, size = fetch(records, name), number(size)
    if not 0 < size <= len(dna):
        raise ToolError(f"primer size must be 1 to {len(dna)}")
    yield f"forward {dna[:size]}  reverse {reverse_complement(dna)[:size]}"
    for other, text in records.items():
        if other != name:
            shared = sum(1 for _ in takewhile(lambda pair: pair[0] == pair[1], zip(dna, text)))
            if shared >= size:
                yield f"forward primer also fits {other}"


def fetch(records, name):
    if name not in records:
        raise ToolError(f"no record named {name}")
    return records[name]


def number(text):
    if not text.isdecimal():
        raise ToolError(f"{text!r} is not a number")
    return int(text)


def wrap(text, width=60):
    return [text[i:i + width] for i in range(0, len(text), width)] or [""]


def main():
    records, requests = read_input(sys.stdin)
    print(f"{len(records)} records, {sum(map(len, records.values()))} bases")
    for name, *args in filter(None, requests):
        print(f"\n[{' '.join([name, *args])}]")
        tool = globals().get(f"tool_{name}")
        if tool is None:
            print("no such tool")
            continue
        try:
            for line in tool(records, *args):
                print(line)
        except ToolError as error:
            print(f"error: {error}")
        except TypeError:
            print(f"error: wrong number of arguments for {name}")


if __name__ == "__main__":
    main()
