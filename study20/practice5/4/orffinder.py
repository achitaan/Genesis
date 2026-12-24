#!/usr/bin/env python3
"""DNA sequence toolkit.

Records are given FASTA style (">name" followed by sequence lines) and end at
a blank line or a command.  Commands:

    info NAME            length, base counts and GC content
    revcomp NAME
    transcribe NAME
    translate NAME [FRAME]        frame 1, 2, 3, -1, -2 or -3
    orfs NAME [MIN_CODONS]        open reading frames on both strands
    digest NAME ENZYME...         restriction fragments
    align A B                     global alignment score and picture
    motif NAME PATTERN            IUPAC pattern search
    mutate NAME POS BASE          point mutation and its effect
    gcwindow NAME SIZE
"""

import re
import sys
from collections import Counter
from functools import partial
from itertools import product

BASES = "TCAG"
AMINO_ACIDS = "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG"
CODONS = {"".join(c): aa for c, aa in zip(product(BASES, repeat=3), AMINO_ACIDS)}

IUPAC = {
    "A": "A", "C": "C", "G": "G", "T": "T", "R": "AG", "Y": "CT",
    "S": "CG", "W": "AT", "K": "GT", "M": "AC", "N": "ACGT",
}

# recognition site and the offset of the cut on the forward strand
ENZYMES = {
    "EcoRI": ("GAATTC", 1),
    "BamHI": ("GGATCC", 1),
    "HindIII": ("AAGCTT", 1),
    "AluI": ("AGCT", 2),
    "SmaI": ("CCCGGG", 3),
    "NotI": ("GCGGCCGC", 2),
}


def reverse_complement(dna):
    return dna.translate(str.maketrans("ACGT", "TGCA"))[::-1]


def translate(dna, offset=0):
    return "".join(CODONS[dna[i:i + 3]] for i in range(offset, len(dna) - 2, 3))


def find_orfs(dna, minimum):
    """Yield (strand, start, end, protein) with 1-based forward coordinates."""
    size = len(dna)
    for strand, sequence in (("+", dna), ("-", reverse_complement(dna))):
        for offset in range(3):
            protein = translate(sequence, offset)
            for match in re.finditer(r"M[^*]*\*", protein):
                if len(match[0]) - 1 < minimum:
                    continue
                start = offset + 3 * match.start()
                end = offset + 3 * match.end()
                if strand == "-":
                    start, end = size - end, size - start
                yield strand, start + 1, end, match[0][:-1]


def cut_positions(dna, enzyme):
    site, offset = ENZYMES[enzyme]
    # A lookahead finds overlapping sites too.
    return [m.start() + offset for m in re.finditer(f"(?={site})", dna)]


def align(a, b, match=2, mismatch=-1, gap=-2):
    """Needleman-Wunsch; returns the score and both gapped strings."""
    score = [[j * gap for j in range(len(b) + 1)]]
    for i, x in enumerate(a, 1):
        row = [i * gap]
        for j, y in enumerate(b, 1):
            diagonal = score[i - 1][j - 1] + (match if x == y else mismatch)
            row.append(max(diagonal, score[i - 1][j] + gap, row[j - 1] + gap))
        score.append(row)

    top, bottom = [], []
    i, j = len(a), len(b)
    while i or j:
        if i and j and score[i][j] == score[i - 1][j - 1] + (match if a[i - 1] == b[j - 1] else mismatch):
            i, j = i - 1, j - 1
            top.append(a[i])
            bottom.append(b[j])
        elif i and score[i][j] == score[i - 1][j] + gap:
            i -= 1
            top.append(a[i])
            bottom.append("-")
        else:
            j -= 1
            top.append("-")
            bottom.append(b[j])
    return score[-1][-1], "".join(reversed(top)), "".join(reversed(bottom))


def wrap(text, width=60):
    return [text[i:i + width] for i in range(0, len(text), width)] or ["(empty)"]


def whole_number(text, low, high):
    if not re.fullmatch(r"-?\d+", text) or not low <= int(text) <= high:
        raise ValueError(f"expected a number from {low} to {high}, got {text}")
    return int(text)


def cmd_info(records, name):
    dna = records[name]
    counts = Counter(dna)
    gc = 100 * (counts["G"] + counts["C"]) / len(dna)
    tally = " ".join(f"{base}={counts[base]}" for base in "ACGT")
    yield f"{name}: {len(dna)} bp, {tally}, GC {gc:.1f}%"


def cmd_revcomp(records, name):
    yield from wrap(reverse_complement(records[name]))


def cmd_transcribe(records, name):
    yield from wrap(records[name].replace("T", "U"))


def cmd_translate(records, name, frame="1"):
    number = whole_number(frame, -3, 3)
    if number == 0:
        raise ValueError("there is no frame 0")
    dna = records[name] if number > 0 else reverse_complement(records[name])
    yield f"{name} frame {number}: {translate(dna, abs(number) - 1) or '(too short)'}"


def cmd_orfs(records, name, minimum="3"):
    found = sorted(
        find_orfs(records[name], whole_number(minimum, 1, 10_000)),
        key=lambda orf: (-len(orf[3]), orf[1]),
    )
    yield f"{name}: {len(found)} open reading frame(s)"
    for strand, start, end, protein in found:
        yield f"  {strand} {start:>4}..{end:<4} {protein}"


def cmd_digest(records, name, *enzymes):
    if not enzymes:
        raise ValueError("digest needs at least one enzyme")
    if unknown := [e for e in enzymes if e not in ENZYMES]:
        raise ValueError(f"unknown enzyme {', '.join(unknown)}")
    dna = records[name]
    cuts = sorted({p for enzyme in enzymes for p in cut_positions(dna, enzyme)})
    edges = [0, *cuts, len(dna)]
    lengths = [right - left for left, right in zip(edges, edges[1:])]
    yield f"{name} + {'/'.join(enzymes)}: {len(cuts)} cut(s) at {cuts}"
    yield f"  fragments: {', '.join(map(str, sorted(lengths, reverse=True)))}"


def cmd_align(records, first, second):
    a, b = records[first], records[second]
    if max(len(a), len(b)) > 500:
        raise ValueError("sequences are too long to align")
    score, top, bottom = align(a, b)
    marks = "".join("|" if x == y else " " if "-" in (x, y) else "." for x, y in zip(top, bottom))
    identity = 100 * marks.count("|") / len(marks)
    yield f"{first} vs {second}: score {score}, identity {identity:.1f}%"
    for chunk in zip(wrap(top), wrap(marks), wrap(bottom)):
        yield from ("  " + line for line in chunk)


def cmd_motif(records, name, pattern):
    pattern = pattern.upper()
    if not set(pattern) <= set(IUPAC):
        raise ValueError(f"not an IUPAC pattern: {pattern}")
    regex = "".join(f"[{IUPAC[ch]}]" for ch in pattern)
    hits = [
        f"{m.start() + 1}:{m[1]}" for m in re.finditer(f"(?=({regex}))", records[name])
    ]
    yield f"{pattern} in {name}: {' '.join(hits) or 'no hits'}"


def cmd_mutate(records, name, position, base):
    dna = records[name]
    index = whole_number(position, 1, len(dna)) - 1
    base = base.upper()
    if base not in ("A", "C", "G", "T"):
        raise ValueError(f"not a base: {base}")
    if dna[index] == base:
        raise ValueError(f"position {position} is already {base}")
    changed = dna[:index] + base + dna[index + 1:]
    codon = index - index % 3
    before, after = dna[codon:codon + 3], changed[codon:codon + 3]
    if len(before) < 3:
        effect = "outside any complete codon"
    elif CODONS[before] == CODONS[after]:
        effect = f"silent ({before}->{after}, {CODONS[before]})"
    else:
        kind = "nonsense" if CODONS[after] == "*" else "missense"
        effect = f"{kind} ({before}->{after}, {CODONS[before]}->{CODONS[after]})"
    records[name] = changed
    yield f"{name} {dna[index]}{position}{base}: {effect}"


def cmd_gcwindow(records, name, size):
    dna = records[name]
    width = whole_number(size, 1, len(dna))
    # Non-overlapping windows; the last one may be shorter.
    for start in range(0, len(dna), width):
        piece = dna[start:start + width]
        share = sum(base in "GC" for base in piece) / len(piece)
        yield f"{start + 1:>4} {share:5.0%} {'#' * round(20 * share)}"


COMMANDS = {
    name.removeprefix("cmd_"): func
    for name, func in list(globals().items())
    if name.startswith("cmd_")
}


def main():
    records = {}
    current = None
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.strip()
        report = partial(print, f"line {number}:")
        if not line:
            current = None
            continue
        if line.startswith(";"):
            continue
        if line.startswith(">"):
            current = line[1:].strip()
            if not current or current in records:
                report("missing or repeated record name")
                current = None
            else:
                records[current] = ""
            continue
        word, *args = line.split()
        if word in COMMANDS:
            current = None
            try:
                for name in args[:2 if word == "align" else 1]:
                    if not records.get(name):
                        raise ValueError(f"no sequence called {name}")
                for output in COMMANDS[word](records, *args):
                    print(output)
            except TypeError:
                report(f"wrong number of arguments for {word}")
            except ValueError as err:
                report(err)
        elif current is None:
            report(f"unknown command {word}")
        elif bad := sorted(set(line.upper()) - set("ACGT")):
            report(f"invalid bases {''.join(bad)!r} in {current}, line skipped")
        else:
            records[current] += line.upper()


if __name__ == "__main__":
    main()
