"""Mendelian cross simulator with linkage, incomplete dominance and lethals.

A gene is one letter: upper case is the dominant allele, lower case the
recessive one.  One command per line, '#' starts a comment:

    gene X DOM REC [incomplete HETERO]   declare a gene and its trait names
    link X Y R                           recombination fraction 0 <= R <= 0.5
    lethal xx                            this homozygote does not survive
    parent NAME GENOTYPE                 e.g. AaBb, or AB/ab Cc for phase
    gametes P
    punnett P Q
    cross P Q
    prob P Q PATTERN                     '_' matches any allele, e.g. A_bb
    chisq P Q N1 N2 ...                  counts in the order 'cross' lists them
    sample P Q N SEED                    random brood of N offspring
    threepoint ABC=n abc=n ...           map three genes from testcross counts
"""

import math
import random
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from functools import reduce
from itertools import combinations, product

HALF = Fraction(1, 2)


class GeneticsError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise GeneticsError(message)


def is_count(text):
    """A whole number small enough for floating-point statistics."""
    return text.isdecimal() and len(text) <= 9


def known_gene(state, letter):
    require(letter.upper() in state["genes"], f"unknown gene '{letter}'")
    return letter.upper()


# ---------------------------------------------------------------- genotypes

def parse_genotype(state, tokens):
    """Return {gene: (allele on first homologue, allele on second)}."""
    pairs = {}

    def add(first, second):
        require(first.upper() == second.upper(), f"alleles {first} and {second} differ in gene")
        gene = known_gene(state, first)
        require(gene not in pairs, f"gene {gene} appears twice")
        pairs[gene] = (first, second)

    for token in tokens:
        if "/" in token:
            left, _, right = token.partition("/")
            require(left and len(left) == len(right), f"unbalanced haplotypes in '{token}'")
            for first, second in zip(left, right):
                add(first, second)
        else:
            require(len(token) % 2 == 0, f"'{token}' needs two alleles per gene")
            for first, second in zip(token[::2], token[1::2]):
                add(first, second)
    return {g: pairs[g] for g in state["genes"] if g in pairs}


def linkage_groups(state, genes):
    """Split genes into chains; each link carries its recombination fraction."""
    groups = []
    for gene in genes:
        for group in groups:
            fraction = state["links"].get(frozenset((group[-1][0], gene)))
            if fraction is not None:
                group.append((gene, fraction))
                break
        else:
            groups.append([(gene, HALF)])
    return groups


def group_gametes(group, pairs):
    """Distribution over the alleles that one chromosome passes on."""
    result = Counter()
    for strands in product((0, 1), repeat=len(group)):
        chance = HALF
        for (before, after), (_, fraction) in zip(zip(strands, strands[1:]), group[1:]):
            chance *= fraction if before != after else 1 - fraction
        if chance:
            result["".join(pairs[g][s] for (g, _), s in zip(group, strands))] += chance
    return result


def gametes(state, parent):
    """{gamete string in gene declaration order: probability}."""
    groups = linkage_groups(state, parent)
    order = list(parent)
    result = Counter()
    for choice in product(*(group_gametes(g, parent).items() for g in groups)):
        alleles = {a.upper(): a for text, _ in choice for a in text}
        chance = math.prod((p for _, p in choice), start=Fraction(1))
        result["".join(alleles[g] for g in order)] += chance
    return dict(sorted(result.items(), key=lambda item: allele_key(item[0])))


def allele_key(text):
    """Order by gene position with dominant alleles first."""
    return [c.islower() for c in text]


def fuse(egg, sperm):
    """Combine two gametes into a genotype string such as 'AaBB'."""
    return "".join("".join(sorted(pair)) for pair in zip(egg, sperm))


def is_lethal(state, genotype):
    return any(genotype[i:i + 2] in state["lethals"] for i in range(0, len(genotype), 2))


def offspring(state, first, second):
    """Genotype distribution of the survivors, plus the lethal share."""
    require(set(first) == set(second), "parents carry different sets of genes")
    zygotes = Counter()
    for (egg, p), (sperm, q) in product(gametes(state, first).items(),
                                        gametes(state, second).items()):
        zygotes[fuse(egg, sperm)] += p * q
    lost = sum((p for g, p in zygotes.items() if is_lethal(state, g)), Fraction())
    require(lost < 1, "no offspring survive this cross")
    alive = {g: p / (1 - lost) for g, p in zygotes.items() if not is_lethal(state, g)}
    return dict(sorted(alive.items(), key=lambda item: allele_key(item[0]))), lost


def phenotype(state, genotype):
    traits = []
    for i in range(0, len(genotype), 2):
        first, second = genotype[i], genotype[i + 1]
        dominant, recessive, blend = state["genes"][first.upper()]
        if blend and first != second:
            traits.append(blend)
        else:
            traits.append(dominant if (first + second) != (first + second).lower() else recessive)
    return ", ".join(traits)


def phenotypes(state, genotypes):
    totals = defaultdict(Fraction)
    for genotype, chance in genotypes.items():
        totals[phenotype(state, genotype)] += chance
    return dict(totals)


def ratio(chances):
    """Smallest whole-number ratio of a list of fractions."""
    denominator = math.lcm(*(c.denominator for c in chances))
    counts = [int(c * denominator) for c in chances]
    divisor = math.gcd(*counts)
    return ":".join(str(c // divisor) for c in counts)


def show_distribution(title, table):
    print(f"  {title} (ratio {ratio(list(table.values()))})")
    width = max(map(len, table))
    for name, chance in table.items():
        print(f"    {name:<{width}}  {str(chance):>9}  {float(chance):7.2%}")


# ---------------------------------------------------------------- statistics

def chi_square_tail(x, df):
    """P(X > x) for a chi-square variable with a whole number of degrees."""
    half = x / 2
    if df % 2 == 0:
        total, term, start = 0.0, math.exp(-half), 1.0
    else:
        total, term, start = math.erfc(math.sqrt(half)), math.exp(-half), 1.5
        term *= math.sqrt(half) / math.gamma(1.5)
    for k in range(df // 2):
        total += term
        term *= half / (start + k)
    return total


# ---------------------------------------------------------------- commands

def cmd_gene(state, args):
    require(len(args) == 3 or (len(args) == 5 and args[3] == "incomplete"),
            "usage: gene X DOM REC [incomplete HETERO]")
    letter = args[0]
    require(len(letter) == 1 and letter.isalpha(), "a gene symbol is a single letter")
    require(letter.upper() not in state["genes"], f"gene {letter.upper()} already declared")
    blend = args[4] if len(args) == 5 else None
    state["genes"][letter.upper()] = (args[1], args[2], blend)


def cmd_link(state, args):
    require(len(args) == 3, "usage: link X Y R")
    first, second = (known_gene(state, a) for a in args[:2])
    require(first != second, "a gene cannot be linked to itself")
    try:
        fraction = Fraction(args[2])
    except (ValueError, ZeroDivisionError):
        raise GeneticsError(f"'{args[2]}' is not a fraction") from None
    require(0 <= fraction <= HALF, "recombination fraction must be between 0 and 0.5")
    state["links"][frozenset((first, second))] = fraction
    cm = "unbounded" if fraction == HALF else f"{-50 * math.log(1 - 2 * fraction):.1f} cM"
    print(f"linked {first}-{second}: r = {float(fraction):g}, Haldane distance {cm}")


def cmd_lethal(state, args):
    require(len(args) == 1 and len(args[0]) == 2 and args[0][0] == args[0][1],
            "usage: lethal xx (a homozygote)")
    known_gene(state, args[0][0])
    state["lethals"].add(args[0])


def cmd_parent(state, args):
    require(len(args) >= 2, "usage: parent NAME GENOTYPE")
    name, genotype = args[0], parse_genotype(state, args[1:])
    require(not is_lethal(state, "".join("".join(sorted(p)) for p in genotype.values())),
            f"{name} has a lethal genotype")
    state["parents"][name] = genotype
    traits = phenotype(state, "".join("".join(sorted(p)) for p in genotype.values()))
    print(f"parent {name}: {traits}")


def parents(state, names):
    for name in names:
        require(name in state["parents"], f"unknown parent '{name}'")
    return [state["parents"][name] for name in names]


def cmd_gametes(state, args):
    require(len(args) == 1, "usage: gametes P")
    show_distribution(f"gametes of {args[0]}", gametes(state, *parents(state, args)))


def cmd_punnett(state, args):
    require(len(args) == 2, "usage: punnett P Q")
    first, second = parents(state, args)
    require(set(first) == set(second), "parents carry different sets of genes")
    rows, cols = list(gametes(state, first)), list(gametes(state, second))
    require(len(rows) <= 8 and len(cols) <= 8, "square too large, use cross instead")
    width = max(2 * len(first), len(rows[0])) + 1
    print(f"  {args[0]} (rows) x {args[1]} (columns)")
    print("  " + " " * width + "".join(f"| {c:<{width}}" for c in cols))
    for row in rows:
        cells = (fuse(row, col) for col in cols)
        marked = ("--" if is_lethal(state, z) else z for z in cells)
        print(f"  {row:<{width}}" + "".join(f"| {z:<{width}}" for z in marked))


def cmd_cross(state, args):
    require(len(args) == 2, "usage: cross P Q")
    genotypes, lost = offspring(state, *parents(state, args))
    print(f"cross {args[0]} x {args[1]}")
    show_distribution("genotypes", genotypes)
    show_distribution("phenotypes", phenotypes(state, genotypes))
    if lost:
        print(f"  {lost} of zygotes are lost to lethal genotypes")


def cmd_prob(state, args):
    require(len(args) == 3, "usage: prob P Q PATTERN")
    genotypes, _ = offspring(state, *parents(state, args[:2]))
    pattern = args[2]
    require(all(len(g) == len(pattern) for g in genotypes), "pattern length does not match")

    def matches(genotype):
        for i in range(0, len(pattern), 2):
            have = list(genotype[i:i + 2])
            for wanted in pattern[i:i + 2].replace("_", ""):
                if wanted not in have:
                    return False
                have.remove(wanted)
        return True

    total = sum((p for g, p in genotypes.items() if matches(g)), Fraction())
    print(f"P({pattern} from {args[0]} x {args[1]}) = {total} = {float(total):.4f}")


def cmd_chisq(state, args):
    require(len(args) >= 3 and all(map(is_count, args[2:])), "usage: chisq P Q N1 N2 ...")
    genotypes, _ = offspring(state, *parents(state, args[:2]))
    expected = phenotypes(state, genotypes)
    observed = [int(a) for a in args[2:]]
    require(len(observed) == len(expected), f"need {len(expected)} counts")
    require(len(expected) > 1, "only one class, nothing to test")
    total = sum(observed)
    require(total > 0, "counts are all zero")
    print(f"chi-square test, n = {total}")
    statistic = 0.0
    for (name, chance), seen in zip(expected.items(), observed):
        mean = float(chance) * total
        statistic += (seen - mean) ** 2 / mean
        print(f"    {name}: observed {seen}, expected {mean:.1f}")
    df = len(expected) - 1
    p = chi_square_tail(statistic, df)
    verdict = "consistent with the model" if p >= 0.05 else "rejected at the 5% level"
    print(f"  X2 = {statistic:.3f}, df = {df}, p = {p:.4f}: {verdict}")


def cmd_sample(state, args):
    require(len(args) == 4 and is_count(args[2]) and is_count(args[3]),
            "usage: sample P Q N SEED")
    count = int(args[2])
    require(1 <= count <= 100000, "N must be between 1 and 100000")
    genotypes, _ = offspring(state, *parents(state, args[:2]))
    expected = phenotypes(state, genotypes)
    brood = random.Random(int(args[3])).choices(
        list(expected), weights=[float(p) for p in expected.values()], k=count)
    tally = Counter(brood)
    print(f"brood of {count} (seed {args[3]})")
    for name in expected:
        print(f"    {name}: {tally[name]} ({tally[name] / count:.1%})")


def cmd_threepoint(state, args):
    counts = Counter()
    for item in args:
        gamete, _, number = item.partition("=")
        require(len(gamete) == 3 and is_count(number), f"bad class '{item}'")
        counts[gamete] += int(number)
    require(len(counts) == 8, "need all eight gamete classes")
    genes = [c.upper() for c in next(iter(counts))]
    require(len(set(genes)) == 3 and all([c.upper() for c in g] == genes for g in counts),
            "every class must list the same three genes in the same order")
    total = sum(counts.values())
    require(total > 0, "counts are all zero")

    # The two commonest classes are the parental chromosomes.
    parental = [g for g, _ in counts.most_common(2)]

    def recombination(i, j):
        phase = {g[i] + g[j] for g in parental}
        return sum(n for g, n in counts.items() if g[i] + g[j] not in phase) / total

    distances = {pair: recombination(*pair) for pair in combinations(range(3), 2)}
    outer = max(distances, key=distances.get)
    middle = 3 - sum(outer)
    order = (outer[0], middle, outer[1])
    print("three-point map, order " + " - ".join(genes[i] for i in order))
    steps = []
    for left, right in zip(order, order[1:]):
        r = distances[tuple(sorted((left, right)))]
        steps.append(r)
        print(f"    {genes[left]}-{genes[right]}: {100 * r:.1f} map units")
    doubles = reduce(lambda a, b: a * b, steps) * total
    if doubles:
        # Double crossovers restore the outer phase but flip the middle gene.
        observed = sum(
            n for g, n in counts.items()
            if any(all((g[i] == p[i]) == (i != middle) for i in range(3)) for p in parental))
        coincidence = observed / doubles
        print(f"    coincidence {coincidence:.2f}, interference {1 - coincidence:.2f}")


COMMANDS = {name[4:]: handler for name, handler in list(globals().items())
            if name.startswith("cmd_")}


def main():
    state = {"genes": {}, "links": {}, "lethals": set(), "parents": {}}
    for line_no, raw in enumerate(sys.stdin, 1):
        words = raw.split("#")[0].split()
        if not words:
            continue
        command, *args = words
        try:
            require(command in COMMANDS, f"unknown command '{command}'")
            COMMANDS[command](state, args)
        except GeneticsError as error:
            print(f"line {line_no}: {error}")


if __name__ == "__main__":
    main()
