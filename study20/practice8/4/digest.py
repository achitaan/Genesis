#!/usr/bin/env python3
"""Simulate restriction-enzyme digests of DNA sequences.

Input holds FASTA records (a ">name [circular]" header then sequence
lines) and directives starting with '!':

    !enzyme NAME SITE^SITE      define an enzyme, '^' marks the cut
    !digest SEQ ENZ[+ENZ...]    cut a sequence and list fragments
    !gel SEQ ENZ ENZ ...        draw lanes side by side
    !orfs SEQ [min=N]           find open reading frames
    !stats SEQ
"""
from __future__ import annotations

import re
import sys
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import cache, cached_property, reduce
from itertools import accumulate, pairwise, product, takewhile
from math import log10
from typing import NamedTuple

IUPAC = {
    "A": "A", "C": "C", "G": "G", "T": "T",
    "R": "AG", "Y": "CT", "S": "CG", "W": "AT", "K": "GT", "M": "AC",
    "B": "CGT", "D": "AGT", "H": "ACT", "V": "ACG", "N": "ACGT",
}
COMPLEMENT = str.maketrans("ACGTRYSWKMBDHVN", "TGCAYRSWMKVHDBN")
CODONS = dict(zip(
    map("".join, product("TCAG", repeat=3)),
    "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG",
))


class BioError(Exception):
    """Anything wrong with sequences or directives."""


class BadSymbol(BioError):
    def __init__(self, where: str, symbol: str, position: int) -> None:
        super().__init__(f"{where}: invalid base {symbol!r} at {position}")
        self.symbol = symbol
        self.position = position


class NotFound(BioError):
    def __init__(self, what: str, name: str, known: Sequence[str]) -> None:
        hint = ", ".join(sorted(known)) or "none"
        super().__init__(f"no {what} named {name} (known: {hint})")
        self.what = what
        self.name = name


def reverse_complement(dna: str) -> str:
    return dna.translate(COMPLEMENT)[::-1]


@cache
def site_pattern(site: str) -> re.Pattern[str]:
    body = "".join(f"[{IUPAC[base]}]" for base in site)
    return re.compile(f"(?=({body}))")


class Enzyme(NamedTuple):
    name: str
    site: str
    offset: int

    @classmethod
    def define(cls, name: str, spec: str) -> Enzyme:
        if spec.count("^") != 1:
            raise BioError(f"{name}: site needs exactly one '^'")
        offset = spec.index("^")
        site = spec.replace("^", "").upper()
        if not site or (bad := set(site) - IUPAC.keys()):
            raise BioError(f"{name}: unusable site {spec!r}")
        return cls(name, site, offset)

    @property
    def palindromic(self) -> bool:
        return self.site == reverse_complement(self.site)

    def overhang(self) -> str:
        if not self.palindromic:
            return "asymmetric"
        twin = len(self.site) - self.offset
        if twin == self.offset:
            return "blunt"
        return "5' overhang" if self.offset < twin else "3' overhang"

    def cuts(self, dna: str, circular: bool) -> set[int]:
        """Cut coordinates on the top strand, searching both strands."""
        size = len(dna)
        haystack = dna + dna[: len(self.site) - 1] if circular else dna
        found: set[int] = set()
        strands = [(self.site, self.offset)]
        if not self.palindromic:
            mirrored = len(self.site) - self.offset
            strands.append((reverse_complement(self.site), mirrored))
        for site, offset in strands:
            for match in site_pattern(site).finditer(haystack):
                position = match.start() + offset
                if circular:
                    found.add(position % size)
                elif 0 < position < size:
                    found.add(position)
        return found


class Fragment(NamedTuple):
    start: int
    length: int
    left: str
    right: str


@dataclass(frozen=True)
class Dna:
    name: str
    bases: str
    circular: bool = False

    def __len__(self) -> int:
        return len(self.bases)

    @cached_property
    def composition(self) -> Counter[str]:
        return Counter(self.bases)

    @property
    def gc(self) -> float:
        paired = self.composition["G"] + self.composition["C"]
        return paired / len(self) if self.bases else 0.0

    def digest(self, enzymes: Sequence[Enzyme]) -> list[Fragment]:
        labels: dict[int, str] = {}
        for enzyme in enzymes:
            for position in enzyme.cuts(self.bases, self.circular):
                labels.setdefault(position, enzyme.name)
        points = sorted(labels)
        if self.circular:
            if not points:
                return [Fragment(0, len(self), "-", "-")]
            ring = [*points, points[0] + len(self)]
            return [Fragment(a, b - a, labels[a], labels[b % len(self)])
                    for a, b in pairwise(ring)]
        labels |= {0: "end", len(self): "end"}
        return [Fragment(a, b - a, labels[a], labels[b])
                for a, b in pairwise(sorted(labels))]

    def orfs(self, minimum: int) -> Iterator[tuple[str, int, str]]:
        """Yield (frame, start, protein) for ATG..stop stretches."""
        strands = (("+", self.bases), ("-", reverse_complement(self.bases)))
        for (sign, strand), shift in product(strands, range(3)):
            protein = "".join(
                CODONS.get(strand[i:i + 3], "X")
                for i in range(shift, len(strand) - 2, 3))
            starts = accumulate((len(p) + 1 for p in protein.split("*")),
                                initial=0)
            # The final piece has no stop codon, so it is dropped.
            for piece, start in zip(protein.split("*")[:-1], starts):
                if (m := piece.find("M")) >= 0 and len(piece) - m >= minimum:
                    yield (f"{sign}{shift + 1}",
                           (start + m) * 3 + shift + 1, piece[m:])


class Lab:
    def __init__(self) -> None:
        self.sequences: dict[str, Dna] = {}
        self.enzymes = {
            e.name: e for e in (
                Enzyme.define("EcoRI", "G^AATTC"),
                Enzyme.define("BamHI", "G^GATCC"),
                Enzyme.define("SmaI", "CCC^GGG"),
                Enzyme.define("PstI", "CTGCA^G"),
            )
        }

    def sequence(self, name: str) -> Dna:
        if name not in self.sequences:
            raise NotFound("sequence", name, list(self.sequences))
        return self.sequences[name]

    def enzyme(self, name: str) -> Enzyme:
        if name not in self.enzymes:
            raise NotFound("enzyme", name, list(self.enzymes))
        return self.enzymes[name]

    def load(self, header: str, chunks: list[str]) -> None:
        name, *flags = header.split() or ["unnamed"]
        bases = "".join(chunks).upper()
        for position, symbol in enumerate(bases, 1):
            if symbol not in "ACGTN":
                raise BadSymbol(name, symbol, position)
        if not bases:
            raise BioError(f"{name}: empty sequence")
        self.sequences[name] = Dna(name, bases, "circular" in flags)
        shape = "circular" if "circular" in flags else "linear"
        print(f"loaded {name}: {len(bases)} bp {shape}")

    def do_enzyme(self, name: str, spec: str) -> None:
        enzyme = Enzyme.define(name, spec)
        self.enzymes[name] = enzyme
        print(f"enzyme {name} {enzyme.site} ({enzyme.overhang()})")

    def do_digest(self, target: str, mix: str) -> None:
        dna = self.sequence(target)
        enzymes = [self.enzyme(n) for n in mix.split("+")]
        fragments = dna.digest(enzymes)
        print(f"\nDigest of {dna.name} with {mix}: "
              f"{len(fragments)} fragment(s)")
        for index, frag in enumerate(
                sorted(fragments, key=lambda f: (-f.length, f.start)), 1):
            print(f"  {index:>2}. {frag.length:>5} bp  at {frag.start:>4}"
                  f"  {frag.left} .. {frag.right}")
        assert sum(f.length for f in fragments) == len(dna)

    def do_gel(self, target: str, *mixes: str) -> None:
        dna = self.sequence(target)
        lanes = [[f.length for f in dna.digest(
                    [self.enzyme(n) for n in mix.split("+")])]
                 for mix in mixes]
        if not lanes:
            raise BioError("gel needs at least one lane")
        rows = 12
        top = log10(len(dna))

        def row_of(length: int) -> int:
            # Short fragments migrate furthest down the gel.
            if top == 0:
                return 0
            return min(rows - 1, int((1 - log10(length) / top) * rows))

        grid = [Counter(map(row_of, lane)) for lane in lanes]
        marks = [round(len(dna) ** (1 - r / rows)) for r in range(rows)]
        width = max(8, *(len(m) for m in mixes))
        print(f"\nGel of {dna.name}")
        print(" " * 7 + "".join(f"{m:^{width + 1}}" for m in mixes))
        for r, mark in enumerate(marks):
            cells = []
            for lane in grid:
                band = {0: "", 1: "----"}.get(lane[r], "====")
                cells.append(f"{band:^{width}}")
            print(f"{mark:>5} |" + "|".join(cells) + "|")

    def do_orfs(self, target: str, option: str = "min=5") -> None:
        dna = self.sequence(target)
        key, _, value = option.partition("=")
        if key != "min" or not value.isdigit():
            raise BioError(f"bad option {option!r}")
        found = sorted(dna.orfs(int(value)),
                       key=lambda orf: (-len(orf[2]), orf[0], orf[1]))
        print(f"\nORFs in {dna.name} (>= {value} aa): {len(found)}")
        for frame, start, protein in found[:8]:
            shown = protein if len(protein) <= 30 else protein[:27] + "..."
            print(f"  {frame} @{start:<5}{len(protein):>4} aa  {shown}")

    def do_stats(self, target: str) -> None:
        dna = self.sequence(target)
        print(f"\n{dna.name}: length {len(dna)}, GC {dna.gc:.1%}")
        print("  " + " ".join(f"{b}={n}" for b, n in
                              sorted(dna.composition.items())))
        longest = reduce(
            lambda acc, base: (
                base,
                run := acc[1] + 1 if base == acc[0] else 1,
                max(acc[2], run)),
            dna.bases, ("", 0, 0))[2]
        print(f"  longest homopolymer: {longest}")
        cutters = []
        for enzyme in self.enzymes.values():
            sites = sorted(enzyme.cuts(dna.bases, dna.circular))
            early = sum(1 for _ in takewhile(
                lambda p: p < len(dna) // 2, sites))
            assert early == bisect_left(sites, len(dna) // 2)
            cutters.append((len(sites), enzyme.name, early))
        for total, name, early in sorted(cutters, key=lambda c: (-c[0], c[1])):
            print(f"  {name:<8}{total:>3} site(s), {early} in first half")


def records(lines: Sequence[str]) -> Iterator[tuple[str, str, list[str]]]:
    """Group input into ('fasta', header, chunks) and ('cmd', text, [])."""
    header: str | None = None
    chunks: list[str] = []
    for line in (ln.strip() for ln in lines):
        if not line or line.startswith(";"):
            continue
        if line[0] in ">!":
            if header is not None:
                yield "fasta", header, chunks
                header, chunks = None, []
            if line[0] == ">":
                header = line[1:]
            else:
                yield "cmd", line[1:], []
        elif header is None:
            yield "stray", line, []
        else:
            chunks.append(line.replace(" ", ""))
    if header is not None:
        yield "fasta", header, chunks


def main() -> None:
    lab = Lab()
    handlers: dict[str, Callable[..., None]] = {
        name.removeprefix("do_"): getattr(lab, name)
        for name in dir(lab) if name.startswith("do_")
    }
    for kind, text, chunks in records(sys.stdin.readlines()):
        try:
            if kind == "fasta":
                lab.load(text, chunks)
            elif kind == "stray":
                raise BioError(f"unexpected text {text[:20]!r}")
            else:
                verb, *args = text.split() or [""]
                if verb not in handlers:
                    raise NotFound("directive", verb, list(handlers))
                handlers[verb](*args)
        except BioError as exc:
            print(f"error: {exc}")
        except TypeError:
            print(f"error: wrong arguments in '!{text}'")


if __name__ == "__main__":
    main()
