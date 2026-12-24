"""Resolution theorem prover for first-order logic.

Input: a sequence of named problems.

    theorem NAME
    axiom FORMULA            assume a formula
    prove FORMULA            refute its negation together with the axioms
    clauses                  show the clause form of the axioms so far

Formula syntax, loosest binding first:

    all x y. F    exists x. F    F <-> G    F -> G    F | G    F & G    ~F
    P(t, ...)     names bound by a quantifier are variables, others constants

The search is given-clause resolution with factoring, forward subsumption and
a shortest-first agenda.  Names such as sk1 are reserved for Skolem functions.
"""

import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import count

CLAUSE_LIMIT = 150
MAX_LITERALS = 6
MAX_DEPTH = 6


class LogicError(Exception):
    pass


# --- Terms and formulas ----------------------------------------------------

@dataclass(frozen=True, slots=True)
class Var:
    name: str

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True)
class Fn:
    """A function application, a constant, or the atom of a predicate."""
    name: str
    args: tuple["Term", ...] = ()

    def __str__(self) -> str:
        return self.name + (f"({', '.join(map(str, self.args))})" if self.args else "")


type Term = Var | Fn
type Subst = dict[Var, Term]


@dataclass(frozen=True, slots=True)
class Not:
    body: "Formula"


@dataclass(frozen=True, slots=True)
class Binary:
    op: str
    left: "Formula"
    right: "Formula"


@dataclass(frozen=True, slots=True)
class Quantified:
    kind: str
    var: Var
    body: "Formula"


type Formula = Fn | Not | Binary | Quantified


# --- Parser ----------------------------------------------------------------

TOKEN = re.compile(r"\s*(<->|->|[|&~().,]|\w+)")
PRECEDENCE = {"<->": 1, "->": 2, "|": 3, "&": 4}


class FormulaParser:
    def __init__(self, text: str):
        self.tokens: list[str] = []
        pos, text = 0, text.rstrip()
        while pos < len(text):
            if (found := TOKEN.match(text, pos)) is None:
                raise LogicError(f"unexpected character {text[pos:].strip()[0]!r}")
            self.tokens.append(found[1])
            pos = found.end()
        self.tokens.reverse()  # so that the next token is cheap to pop

    def parse(self) -> Formula:
        formula = self.binary(1, frozenset())
        if self.tokens:
            raise LogicError(f"unexpected {self.tokens[-1]!r}")
        return formula

    def peek(self) -> str:
        return self.tokens[-1] if self.tokens else ""

    def take(self, expected: str | None = None) -> str:
        token = self.tokens.pop() if self.tokens else "end of formula"
        if expected is not None and token != expected:
            raise LogicError(f"expected {expected!r} but found {token!r}")
        return token

    def name(self) -> str:
        token = self.take()
        if not token.isidentifier() or token in ("all", "exists"):
            raise LogicError(f"expected a name but found {token!r}")
        return token

    def binary(self, level: int, bound: frozenset[str]) -> Formula:
        left = self.unary(bound)
        while (op := self.peek()) in PRECEDENCE and PRECEDENCE[op] >= level:
            self.take()
            # The arrow associates to the right, everything else to the left.
            right = self.binary(PRECEDENCE[op] + (op != "->"), bound)
            left = Binary(op, left, right)
        return left

    def unary(self, bound: frozenset[str]) -> Formula:
        match self.peek():
            case "~":
                self.take()
                return Not(self.unary(bound))
            case "(":
                self.take()
                inner = self.binary(1, bound)
                self.take(")")
                return inner
            case "all" | "exists" as kind:
                self.take()
                names = [self.name()]
                while self.peek() != ".":
                    names.append(self.name())
                self.take(".")
                body = self.binary(1, bound | set(names))
                for name in reversed(names):
                    body = Quantified(kind, Var(name), body)
                return body
        left = self.term(bound)
        if isinstance(left, Var):
            raise LogicError(f"variable {left} used as a formula")
        return left

    def term(self, bound: frozenset[str]) -> Term:
        name = self.name()
        if self.peek() != "(":
            return Var(name) if name in bound else Fn(name)
        self.take()
        args = [self.term(bound)]
        while self.peek() == ",":
            self.take()
            args.append(self.term(bound))
        self.take(")")
        return Fn(name, tuple(args))


# --- Clause form -----------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Literal:
    positive: bool
    atom: Fn

    def __str__(self) -> str:
        return ("" if self.positive else "~") + str(self.atom)


@dataclass
class Clause:
    literals: tuple[Literal, ...]
    reason: str
    parents: tuple["Clause", ...] = ()
    number: int = field(default=0, compare=False)

    def __str__(self) -> str:
        return " | ".join(map(str, self.literals)) or "contradiction"


def substitute(term: Term, subst: Subst) -> Term:
    if isinstance(term, Var):
        return substitute(subst[term], subst) if term in subst else term
    return Fn(term.name, tuple(substitute(arg, subst) for arg in term.args))


def variables(term: Term) -> Iterator[Var]:
    if isinstance(term, Var):
        yield term
    else:
        for arg in term.args:
            yield from variables(arg)


def depth(term: Term) -> int:
    return 1 + max(map(depth, term.args), default=0) if isinstance(term, Fn) else 0


class Clausifier:
    """Negation normal form, Skolemisation and distribution in one pass."""

    def __init__(self) -> None:
        self.skolem = count(1)
        self.fresh = count(1)

    def clauses(self, formula: Formula, positive: bool, reason: str) -> Iterator[Clause]:
        for literals in self._convert(formula, positive, {}, ()):
            if clause := simplify(literals, reason):
                yield clause

    def _convert(self, formula: Formula, positive: bool, env: Subst,
                 universals: tuple[Var, ...]) -> list[tuple[Literal, ...]]:
        """Return the conjunction of disjunctions equivalent to a formula."""
        def both(left, left_sign, right, right_sign, conjunction):
            a = self._convert(left, left_sign, env, universals)
            b = self._convert(right, right_sign, env, universals)
            return a + b if conjunction else [x + y for x in a for y in b]

        match formula:
            case Fn():
                return [(Literal(positive, substitute(formula, env)),)]
            case Not(body):
                return self._convert(body, not positive, env, universals)
            case Binary("&", left, right):
                return both(left, positive, right, positive, positive)
            case Binary("|", left, right):
                return both(left, positive, right, positive, not positive)
            case Binary("->", left, right):
                return both(left, not positive, right, positive, not positive)
            case Binary("<->", left, right):
                return (both(left, False, right, positive, False)
                        + both(left, True, right, not positive, False))
            case Quantified(kind, var, body):
                if (kind == "all") == positive:
                    new = Var(f"?{next(self.fresh)}")
                    universals += (new,)
                else:
                    new = Fn(f"sk{next(self.skolem)}", universals)
                return self._convert(body, positive, env | {var: new}, universals)
        raise LogicError("unsupported formula")


def simplify(literals: Iterable[Literal], reason: str, parents=()) -> Clause | None:
    """Drop repeated literals and rename variables; None for a tautology."""
    unique = tuple(dict.fromkeys(literals))
    if any(Literal(not lit.positive, lit.atom) in unique for lit in unique):
        return None
    seen = dict.fromkeys(v for lit in unique for v in variables(lit.atom))
    names = {var: Var(f"x{i}") for i, var in enumerate(seen, 1)}
    renamed = tuple(Literal(lit.positive, rename(lit.atom, names)) for lit in unique)
    return Clause(renamed, reason, parents)


def rename(term: Term, names: dict[Var, Term]) -> Term:
    """One simultaneous replacement, safe when old and new names overlap."""
    if isinstance(term, Var):
        return names[term]
    return Fn(term.name, tuple(rename(arg, names) for arg in term.args))


# --- Resolution ------------------------------------------------------------

def unify(a: Term, b: Term, subst: Subst) -> Subst | None:
    """Extend a substitution so that both terms agree, or return None."""
    while isinstance(a, Var) and a in subst:
        a = subst[a]
    while isinstance(b, Var) and b in subst:
        b = subst[b]
    if a == b:
        return subst
    if isinstance(a, Fn) and isinstance(b, Fn):
        if a.name != b.name or len(a.args) != len(b.args):
            return None
        for x, y in zip(a.args, b.args):
            if (subst := unify(x, y, subst)) is None:
                return None
        return subst
    var, term = (a, b) if isinstance(a, Var) else (b, a)
    return None if var in variables(substitute(term, subst)) else subst | {var: term}


def apart(clause: Clause, kind: type[Var] | type[Fn] = Var) -> tuple[Literal, ...]:
    """The literals with unused variable names, or with constants for variables."""
    names = {v: kind("'" + v.name) for lit in clause.literals for v in variables(lit.atom)}
    return tuple(Literal(lit.positive, rename(lit.atom, names)) for lit in clause.literals)


def subsumes(general: Clause, special: Clause) -> bool:
    """Is some instance of the general clause contained in the special one?"""
    if len(general.literals) > len(special.literals):
        return False
    targets = apart(special, Fn)  # frozen variables turn unification into matching

    def cover(index: int, subst: Subst) -> bool:
        if index == len(general.literals):
            return True
        wanted = general.literals[index]
        matches = (unify(wanted.atom, target.atom, subst) for target in targets
                   if target.positive == wanted.positive)
        return any(match is not None and cover(index + 1, match) for match in matches)
    return cover(0, {})


def infer(a: Clause, b: Clause) -> Iterator[Clause | None]:
    """All binary resolvents of two clauses."""
    others = apart(b)
    for i, left in enumerate(a.literals):
        for j, right in enumerate(others):
            if left.positive != right.positive:
                if (subst := unify(left.atom, right.atom, {})) is not None:
                    rest = a.literals[:i] + a.literals[i + 1:] + others[:j] + others[j + 1:]
                    yield instantiate(rest, subst, "resolve", (a, b))


def factors(clause: Clause) -> Iterator[Clause | None]:
    for i, left in enumerate(clause.literals):
        for right in clause.literals[i + 1:]:
            if left.positive == right.positive:
                if (subst := unify(left.atom, right.atom, {})) is not None:
                    yield instantiate(clause.literals, subst, "factor", (clause,))


def instantiate(literals, subst, reason, parents) -> Clause | None:
    return simplify((Literal(lit.positive, substitute(lit.atom, subst)) for lit in literals),
                    reason, parents)


def refute(clauses: Iterable[Clause]) -> tuple[Clause | None, str]:
    """Search for the empty clause; also say how the search ended."""
    serial = count()
    agenda: list[tuple[int, int, Clause]] = []
    processed: list[Clause] = []
    pruned = False

    def add(clause: Clause | None) -> None:
        nonlocal pruned
        if clause is None:
            return
        if (len(clause.literals) > MAX_LITERALS
                or any(depth(lit.atom) > MAX_DEPTH for lit in clause.literals)):
            pruned = True
            return
        weight = sum(len(str(lit)) for lit in clause.literals)
        heappush(agenda, (weight, next(serial), clause))

    for clause in clauses:
        add(clause)
    while agenda:
        given = heappop(agenda)[-1]
        if not given.literals:
            return given, f"{len(processed)} clauses processed"
        if any(subsumes(old, given) for old in processed):
            continue
        if len(processed) >= CLAUSE_LIMIT:
            return None, "gave up: clause limit reached"
        processed.append(given)
        for new in factors(given):
            add(new)
        for old in processed:
            for new in infer(given, old):
                add(new)
    if pruned:
        return None, "gave up: only oversized clauses remain"
    return None, f"not provable: search saturated with {len(processed)} clauses"


def print_proof(clause: Clause, numbers: Iterator[int]) -> None:
    """Print the ancestors of a clause, each once, before the clause itself."""
    if clause.number:
        return
    for parent in clause.parents:
        print_proof(parent, numbers)
    clause.number = next(numbers)
    origin = " ".join([clause.reason, *(str(p.number) for p in clause.parents)])
    print(f"    {clause.number:>3}. {str(clause):<44} [{origin}]")


# --- Command loop ----------------------------------------------------------

class Theory:
    def __init__(self, name: str):
        self.name = name
        self.axioms: list[Formula] = []

    def clausify(self, goal: Formula | None = None) -> list[Clause]:
        clausifier = Clausifier()
        clauses = [clause for number, axiom in enumerate(self.axioms, 1)
                   for clause in clausifier.clauses(axiom, True, f"axiom {number}")]
        if goal is not None:
            clauses += clausifier.clauses(goal, False, "negated goal")
        return clauses

    def prove(self, text: str) -> None:
        contradiction, summary = refute(self.clausify(FormulaParser(text).parse()))
        print(f"  {'PROVED' if contradiction else 'UNPROVED'} {text}  ({summary})")
        if contradiction:
            print_proof(contradiction, count(1))


def main() -> None:
    theory = Theory("(unnamed)")
    for number, line in enumerate(sys.stdin, 1):
        command, _, rest = line.split("#")[0].strip().partition(" ")
        rest = rest.strip()
        try:
            match command:
                case "":
                    continue
                case "theorem":
                    theory = Theory(rest)
                    print(f"== {rest}")
                case "axiom":
                    theory.axioms.append(FormulaParser(rest).parse())
                case "prove":
                    theory.prove(rest)
                case "clauses":
                    for clause in theory.clausify():
                        print(f"    {str(clause):<49} [{clause.reason}]")
                case _:
                    raise LogicError(f"unknown command {command!r}")
        except LogicError as error:
            print(f"  line {number}: {error}")
        except RecursionError:
            print(f"  line {number}: formula is nested too deeply")


if __name__ == "__main__":
    main()
