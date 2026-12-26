"""Checker for natural-deduction proofs in Fitch style.

A proof looks like this (indentation or bars are decoration, `|` marks depth):

    theorem swap: p & q |- q & p
    1  p & q        premise
    2  q            &e2 1
    3  p            &e1 1
    4  q & p        &i 2 3
    qed

A subproof is opened by the word `assume` and closed by `end`.  Rules may cite
earlier lines (3) and finished subproofs (3-5).  Proven theorems can be used as
derived rules: `by swap 4` instantiates the theorem's letters as needed.
"""

import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Atom:
    name: str

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True)
class Compound:
    op: str
    left: "Formula"
    right: "Formula"

    def __str__(self) -> str:
        if is_negation(self):
            return f"~{bracket(self.left)}"
        return f"{bracket(self.left)} {self.op} {bracket(self.right)}"


Formula = Atom | Compound
FALSE = Atom("#")
LEVELS = ["<->", "->", "|", "&"]        # loosest first


def Not(body: Formula) -> Compound:
    """Negation is an abbreviation for `body -> #`."""
    return Compound("->", body, FALSE)


def is_negation(formula: Formula) -> bool:
    return isinstance(formula, Compound) and formula.op == "->" and formula.right == FALSE


def bracket(formula: Formula) -> str:
    simple = isinstance(formula, Atom) or is_negation(formula)
    return str(formula) if simple else f"({formula})"


class ProofError(Exception):
    pass


def parse_formula(text: str) -> Formula:
    tokens = re.findall(r"<->|->|[A-Za-z]\w*|\S", text)
    position = 0

    def advance() -> str:
        nonlocal position
        position += 1
        return tokens[position - 1] if position <= len(tokens) else "end of formula"

    def level(depth: int) -> Formula:
        if depth == len(LEVELS):
            return unary()
        left = level(depth + 1)
        if position < len(tokens) and tokens[position] == LEVELS[depth]:
            advance()
            return Compound(LEVELS[depth], left, level(depth))
        return left

    def unary() -> Formula:
        token = advance()
        if token == "~":
            return Not(unary())
        if token == "(":
            inner = level(0)
            if (closing := advance()) != ")":
                raise ProofError(f"expected ) but found {closing}")
            return inner
        if token == "#" or token[0].isalpha() and token != "end of formula":
            return Atom(token)
        raise ProofError(f"formula expected, found {token}")

    formula = level(0)
    if position < len(tokens):
        raise ProofError(f"unexpected {tokens[position]} in formula")
    return formula


# ------------------------------------------------------------------ rules

@dataclass(frozen=True)
class Subproof:
    assumption: Formula
    conclusion: Formula


Cited = Formula | Subproof
RULES: dict[str, tuple[str, Callable[..., bool]]] = {}


def rule(name: str, shape: str):
    """Register a check; `shape` has f for each cited line and s for each subproof."""

    def register(check: Callable[..., bool]) -> Callable[..., bool]:
        RULES[name] = (shape, check)
        return check

    return register


@rule("copy", "f")
def copy(goal: Formula, a: Formula) -> bool:
    return goal == a


@rule("&i", "ff")
def and_intro(goal: Formula, a: Formula, b: Formula) -> bool:
    return goal == Compound("&", a, b)


@rule("&e1", "f")
def and_left(goal: Formula, a: Formula) -> bool:
    return isinstance(a, Compound) and a.op == "&" and a.left == goal


@rule("&e2", "f")
def and_right(goal: Formula, a: Formula) -> bool:
    return isinstance(a, Compound) and a.op == "&" and a.right == goal


@rule("|i", "f")
def or_intro(goal: Formula, a: Formula) -> bool:
    return isinstance(goal, Compound) and goal.op == "|" and a in (goal.left, goal.right)


@rule("|e", "fss")
def or_elim(goal: Formula, a: Formula, first: Subproof, second: Subproof) -> bool:
    return (isinstance(a, Compound) and a.op == "|"
            and first == Subproof(a.left, goal) and second == Subproof(a.right, goal))


@rule("->i", "s")
def arrow_intro(goal: Formula, proof: Subproof) -> bool:
    return goal == Compound("->", proof.assumption, proof.conclusion)


@rule("->e", "ff")
def arrow_elim(goal: Formula, implication: Formula, a: Formula) -> bool:
    return implication == Compound("->", a, goal)


@rule("<->i", "ss")
def iff_intro(goal: Formula, there: Subproof, back: Subproof) -> bool:
    return (goal == Compound("<->", there.assumption, there.conclusion)
            and back == Subproof(there.conclusion, there.assumption))


@rule("<->e", "ff")
def iff_elim(goal: Formula, iff: Formula, a: Formula) -> bool:
    return iff in (Compound("<->", a, goal), Compound("<->", goal, a))


# Negation is an implication, so its two rules are the same checks again.
RULES["~i"] = RULES["->i"]
RULES["~e"] = RULES["->e"]


@rule("#e", "f")
def explosion(goal: Formula, a: Formula) -> bool:
    return a == FALSE


@rule("raa", "s")
def by_contradiction(goal: Formula, proof: Subproof) -> bool:
    return proof == Subproof(Not(goal), FALSE)


CLASSICAL = {"raa"}


# --------------------------------------------------------------- theorems

@dataclass
class Theorem:
    name: str
    premises: list[Formula]
    goal: Formula
    classical: bool = False

    def __str__(self) -> str:
        return f"{', '.join(map(str, self.premises))} |- {self.goal}".lstrip()


def match(pattern: Formula, target: Formula, binding: dict[str, Formula]) -> bool:
    """Extend `binding` so that the instantiated pattern equals the target."""
    if pattern == FALSE:
        return target == FALSE
    if isinstance(pattern, Atom):
        return binding.setdefault(pattern.name, target) == target
    return (isinstance(target, Compound) and pattern.op == target.op
            and match(pattern.left, target.left, binding)
            and match(pattern.right, target.right, binding))


@dataclass
class Frame:
    """An open scope: the main proof or a subproof."""

    start: int = 0
    lines: list[int] = field(default_factory=list)
    finished: list[tuple[int, int]] = field(default_factory=list)


class Proof:
    def __init__(self, theorem: Theorem, library: dict[str, Theorem]) -> None:
        self.theorem = theorem
        self.library = library
        self.facts: dict[int, Formula] = {}
        self.subproofs: dict[tuple[int, int], Subproof] = {}
        self.frames = [Frame()]
        self.last = 0
        self.used: set[int | tuple[int, int]] = set()

    def step(self, text: str) -> None:
        if text == "end":
            self.close()
            return
        found = re.fullmatch(r"(\d+)\s+(.*?)(?:\s{2,}|\t+)(\S.*)|(\d+)\s+assume\s+(.*)", text)
        if not found:
            raise ProofError("write: NUMBER  FORMULA  RULE, with two spaces before the rule")
        number = int(found[1] or found[4])
        if number <= self.last:
            raise ProofError(f"line number {number} should be greater than {self.last}")
        self.last = number
        if found[4]:
            self.frames.append(Frame(number))
            formula = parse_formula(found[5])
        else:
            formula = parse_formula(found[2])
        # Record the line even if its rule is wrong, so that one slip gives one error.
        self.facts[number] = formula
        self.frames[-1].lines.append(number)
        if not found[4]:
            self.justify(formula, *found[3].split())

    def close(self) -> None:
        if len(self.frames) == 1:
            raise ProofError("no subproof is open")
        frame = self.frames.pop()
        span = (frame.start, frame.lines[-1])
        self.subproofs[span] = Subproof(self.facts[span[0]], self.facts[span[1]])
        self.frames[-1].finished.append(span)

    def cite(self, text: str) -> Cited:
        if not (found := re.fullmatch(r"(\d+)(?:-(\d+))?", text)):
            raise ProofError(f"{text} is not a line or a range of lines")
        first = int(found[1])
        if found[2] is None:
            if not any(first in frame.lines for frame in self.frames):
                raise ProofError(f"line {first} is {'closed off' if first in self.facts else 'unknown'}")
            if first == self.last:
                raise ProofError("a line cannot justify itself")
            self.used.add(first)
            return self.facts[first]
        span = (first, int(found[2]))
        if not any(span in frame.finished for frame in self.frames):
            raise ProofError(f"{text} is not a finished subproof in reach")
        self.used.add(span)
        return self.subproofs[span]

    def justify(self, goal: Formula, name: str, *arguments: str) -> None:
        if name == "premise":
            if len(self.frames) > 1 or goal not in self.theorem.premises:
                raise ProofError(f"{goal} is not a premise of the theorem")
        elif name == "by":
            if not arguments or arguments[0] not in self.library:
                raise ProofError("no such theorem has been proved")
            self.apply(goal, self.library[arguments[0]], [self.cite(a) for a in arguments[1:]])
        elif name not in RULES:
            raise ProofError(f"unknown rule {name}")
        else:
            shape, check = RULES[name]
            cited = [self.cite(argument) for argument in arguments]
            given = "".join("s" if isinstance(item, Subproof) else "f" for item in cited)
            if given != shape:
                wanted = [{"f": "line", "s": "subproof"}[c] for c in shape]
                raise ProofError(f"{name} needs {' + '.join(wanted)}")
            if not check(goal, *cited):
                raise ProofError(f"{goal} does not follow by {name}")
            self.theorem.classical |= name in CLASSICAL

    def apply(self, goal: Formula, lemma: Theorem, cited: Sequence[Cited]) -> None:
        if len(cited) != len(lemma.premises):
            raise ProofError(f"{lemma.name} has {len(lemma.premises)} premise(s), {len(cited)} cited")
        binding: dict[str, Formula] = {}
        pairs = [(lemma.goal, goal), *zip(lemma.premises, cited)]
        if not all(match(pattern, target, binding) for pattern, target in pairs):
            raise ProofError(f"{lemma.name} ({lemma}) does not fit here")
        self.theorem.classical |= lemma.classical

    def finish(self) -> list[str]:
        """Check the end of the proof and return remarks about it."""
        if len(self.frames) > 1:
            raise ProofError(f"the subproof opened at line {self.frames[-1].start} is not closed")
        if not self.facts or self.frames[0].lines[-1:] != [self.last]:
            raise ProofError("the proof must finish with a line of the main proof")
        if self.facts[self.last] != self.theorem.goal:
            raise ProofError(f"last line is {self.facts[self.last]}, not {self.theorem.goal}")
        inside = {n for span in self.subproofs for n in span}
        idle = [n for n in self.facts if n not in self.used | inside | {self.last}]
        return [f"never used: line {', '.join(map(str, idle))}"] if idle else []


def parse_theorem(text: str, library: dict[str, Theorem]) -> Theorem:
    found = re.fullmatch(r"([\w-]+)\s*:(.*)\|-(.*)", text)
    if not found:
        raise ProofError("write: theorem NAME: PREMISES |- GOAL")
    if found[1] in library:
        raise ProofError(f"{found[1]} is already proved")
    premises = [parse_formula(part) for part in found[2].split(",") if part.strip()]
    return Theorem(found[1], premises, parse_formula(found[3]))


def main() -> None:
    library: dict[str, Theorem] = {}
    proof: Proof | None = None
    skipping = False        # inside a proof whose heading was unreadable
    mistakes = failed = 0

    for line_no, raw in enumerate(sys.stdin, 1):
        text = raw.split("--")[0].strip()
        text = re.sub(r"^[|\s]+", "", text)
        if not text:
            continue
        try:
            if text.startswith("theorem "):
                if proof is not None:
                    print(f"  {proof.theorem.name} abandoned: no qed")
                    failed += 1
                proof, skipping, mistakes = None, True, 0
                theorem = parse_theorem(text.removeprefix("theorem ").strip(), library)
                print(f"{theorem.name}: {theorem}")
                proof, skipping = Proof(theorem, library), False
            elif skipping:
                skipping = text != "qed"
            elif proof is None:
                raise ProofError("this is outside any theorem")
            elif text != "qed":
                proof.step(text)
            else:
                finished, proof = proof, None
                remarks = [] if mistakes else finished.finish()
                if mistakes:
                    print(f"  rejected, {mistakes} mistake(s)")
                    failed += 1
                    continue
                library[finished.theorem.name] = finished.theorem
                kind = "classical" if finished.theorem.classical else "intuitionistic"
                print("; ".join([f"  proved ({kind}, {len(finished.facts)} lines)", *remarks]))
        except ProofError as exc:
            print(f"  input line {line_no}: {exc}")
            mistakes += 1
            failed += text == "qed" or skipping
    if proof is not None:
        print(f"  {proof.theorem.name} abandoned: no qed")
        failed += 1
    print(f"{len(library)} proved, {failed} failed")


if __name__ == "__main__":
    main()
