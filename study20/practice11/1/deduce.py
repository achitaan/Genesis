"""deduce: a forward chaining rule engine that can explain its conclusions.

Input lines (a trailing `%` comment is allowed):

    parent(ann, bob).                          assert a fact
    rule gp 10: grandparent(X, Z) <- parent(X, Y), parent(Y, Z).
    rule adult: adult(X) <- age(X, N), N >= 18, not exempt(X).
    ? grandparent(ann, Who)                    query, running rules first
    why grandparent(ann, cid)                  print the derivation tree
    why not adult(bob)                         show what each rule lacked
    retract parent(ann, bob)                   remove an asserted fact

Identifiers starting with a capital are variables; `_` matches anything.  Rules carry an optional
salience; higher runs first.  Negation is stratified: rule sets in which a
predicate depends negatively on itself are rejected.
"""

import re
import sys
from collections import defaultdict
from collections.abc import Iterator
from typing import NamedTuple

MAX_FACTS = 2000
COMPARISONS = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
}


class EngineError(Exception):
    pass


class Var(NamedTuple):
    name: str

    def __str__(self):
        return self.name


ANYTHING = Var("_")


class Atom(NamedTuple):
    predicate: str
    args: tuple

    def __str__(self):
        return f"{self.predicate}({', '.join(map(str, self.args))})"

    def variables(self) -> list[Var]:
        return [arg for arg in self.args if isinstance(arg, Var)]

    def substitute(self, bindings: dict) -> "Atom":
        return Atom(self.predicate, tuple(bindings.get(arg, arg) for arg in self.args))


class Negated(NamedTuple):
    atom: Atom

    def __str__(self):
        return f"not {self.atom}"

    def substitute(self, bindings: dict) -> "Negated":
        return Negated(self.atom.substitute(bindings))


class Test(NamedTuple):
    left: object
    symbol: str
    right: object

    def __str__(self):
        return f"{self.left} {self.symbol} {self.right}"

    def substitute(self, bindings: dict) -> "Test":
        return Test(bindings.get(self.left, self.left), self.symbol,
                    bindings.get(self.right, self.right))

    def holds(self) -> bool:
        if type(self.left) is not type(self.right):
            return self.symbol == "!="
        return COMPARISONS[self.symbol](self.left, self.right)


class Rule(NamedTuple):
    name: str
    salience: int
    head: Atom
    body: tuple

    def __str__(self):
        return f"{self.head} <- {', '.join(map(str, self.body))}"


class Support(NamedTuple):
    """Why a derived fact is believed: the rule and the body as satisfied."""

    rule: Rule
    premises: tuple


class Syntax:
    """Parsing helpers for terms, atoms and rules."""

    ATOM = re.compile(r"([a-z]\w*)\(([^()]*)\)")
    TEST = re.compile(r"([\w-]+)\s*(<=|>=|==|!=|<|>)\s*([\w-]+)")
    RULE = re.compile(r"rule\s+(\w+)(?:\s+(-?\d+))?\s*:\s*(.+?)\s*<-\s*(.+)")

    @classmethod
    def term(cls, text: str):
        text = text.strip()
        if re.fullmatch(r"-?\d+", text):
            return int(text)
        if not re.fullmatch(r"\w+", text):
            raise EngineError(f"bad term '{text}'")
        return Var(text) if text[0].isupper() or text[0] == "_" else text

    @classmethod
    def atom(cls, text: str) -> Atom:
        match = cls.ATOM.fullmatch(text.strip())
        if not match:
            raise EngineError(f"bad atom '{text.strip()}'")
        predicate, args = match.groups()
        return Atom(predicate, tuple(cls.term(arg) for arg in args.split(",")))

    @classmethod
    def condition(cls, text: str) -> Atom | Negated | Test:
        if match := cls.TEST.fullmatch(text):
            return Test(cls.term(match[1]), match[2], cls.term(match[3]))
        if text.startswith("not "):
            return Negated(cls.atom(text[4:]))
        return cls.atom(text)

    @classmethod
    def rule(cls, text: str) -> Rule:
        match = cls.RULE.fullmatch(text)
        if not match:
            raise EngineError("bad rule, want: rule NAME [SALIENCE]: HEAD <- BODY")
        name, salience, head_text, body_text = match.groups()
        conditions = re.split(r",\s*(?![^()]*\))", body_text)
        body = tuple(cls.condition(part.strip()) for part in conditions)
        head = cls.atom(head_text)
        cls.check_safety(name, head, body)
        return Rule(name, int(salience or 0), head, body)

    @staticmethod
    def check_safety(name: str, head: Atom, body: tuple) -> None:
        """Every variable must be bound by a positive atom before it is used."""
        bound: set = set()
        for condition in body:
            match condition:
                case Atom():
                    bound.update(v for v in condition.variables() if v != ANYTHING)
                    continue
                case Negated(atom):
                    used = atom.variables()
                case Test(left, _, right):
                    used = [t for t in (left, right) if isinstance(t, Var)]
            for variable in used:
                if variable not in bound:
                    raise EngineError(f"rule {name}: {variable} is unbound in '{condition}'")
        for variable in head.variables():
            if variable not in bound:
                raise EngineError(f"rule {name}: {variable} in the head is never bound")


def unify(pattern: Atom, fact: Atom, bindings: dict) -> dict | None:
    """Extend bindings so that pattern equals the ground fact, or None."""
    if len(pattern.args) != len(fact.args):
        return None
    result = dict(bindings)
    for expected, actual in zip(pattern.args, fact.args):
        if expected == ANYTHING:
            continue
        if isinstance(expected, Var):
            expected = result.setdefault(expected, actual)
        if expected != actual:
            return None
    return result


class Engine:
    def __init__(self):
        self.asserted: dict[Atom, None] = {}
        self.rules: dict[str, Rule] = {}
        self.supports: dict[Atom, Support | None] = {}
        self.index: defaultdict[str, list[Atom]] = defaultdict(list)
        self.dirty = False
        self.firings = 0

    def tell(self, fact: Atom) -> None:
        if fact.variables():
            raise EngineError(f"fact {fact} contains variables")
        if fact in self.asserted:
            raise EngineError(f"{fact} is already asserted")
        self.asserted[fact] = None
        self.dirty = True

    def retract(self, fact: Atom) -> None:
        if fact not in self.asserted:
            self.settle()
            reason = "derived, not asserted" if fact in self.supports else "not known"
            raise EngineError(f"cannot retract {fact}: it is {reason}")
        del self.asserted[fact]
        self.dirty = True

    def add_rule(self, rule: Rule) -> None:
        if rule.name in self.rules:
            raise EngineError(f"rule {rule.name} already exists")
        self.rules[rule.name] = rule
        try:
            self.strata()
        except EngineError:
            del self.rules[rule.name]
            raise
        self.dirty = True

    def strata(self) -> list[list[Rule]]:
        """Group rules so negated predicates are complete before use."""
        level: defaultdict[str, int] = defaultdict(int)
        for _ in range(len(self.rules) + 1):
            changed = False
            for rule in self.rules.values():
                needed = level[rule.head.predicate]
                for condition in rule.body:
                    if isinstance(condition, Negated):
                        needed = max(needed, level[condition.atom.predicate] + 1)
                    elif isinstance(condition, Atom):
                        needed = max(needed, level[condition.predicate])
                if needed > level[rule.head.predicate]:
                    level[rule.head.predicate] = needed
                    changed = True
            if not changed:
                break
        else:
            raise EngineError("a predicate depends on its own negation")
        layers = defaultdict(list)
        for rule in sorted(self.rules.values(), key=lambda r: -r.salience):
            layers[level[rule.head.predicate]].append(rule)
        return [layers[number] for number in sorted(layers)]

    def settle(self) -> None:
        """Recompute all conclusions if anything changed since last time."""
        if not self.dirty:
            return
        self.supports.clear()
        self.index.clear()
        self.firings = 0
        for fact in self.asserted:
            self.believe(fact, None)
        for layer in self.strata():
            while any([self.fire(rule) for rule in layer]):
                pass
        self.dirty = False

    def believe(self, fact: Atom, support: Support | None) -> bool:
        if fact in self.supports:
            return False
        if len(self.supports) >= MAX_FACTS:
            raise EngineError(f"more than {MAX_FACTS} facts")
        self.supports[fact] = support
        self.index[fact.predicate].append(fact)
        return True

    def fire(self, rule: Rule) -> int:
        added = 0
        # Materialise matches first: firing extends the index being scanned.
        for bindings, premises in list(self.satisfy(rule.body, {})):
            if self.believe(rule.head.substitute(bindings), Support(rule, premises)):
                added += 1
        self.firings += added
        return added

    def matches(self, pattern: Atom, bindings: dict) -> Iterator[tuple[Atom, dict]]:
        for fact in self.index.get(pattern.predicate, ()):
            if (extended := unify(pattern, fact, bindings)) is not None:
                yield fact, extended

    def satisfy(self, body: tuple, bindings: dict, premises: tuple = ()) -> Iterator:
        if not body:
            yield bindings, premises
            return
        condition, *rest = body
        rest = tuple(rest)
        match condition:
            case Atom():
                for fact, extended in self.matches(condition, bindings):
                    yield from self.satisfy(rest, extended, premises + (fact,))
            case Negated():
                if (ground := condition.substitute(bindings)).atom not in self.supports:
                    yield from self.satisfy(rest, bindings, premises + (ground,))
            case Test():
                if (ground := condition.substitute(bindings)).holds():
                    yield from self.satisfy(rest, bindings, premises + (ground,))

    def explain(self, fact: Atom, depth: int = 0, seen: set | None = None) -> Iterator[str]:
        seen = set() if seen is None else seen
        pad = "  " * depth
        match self.supports[fact]:
            case None:
                yield f"{pad}{fact}  [given]"
            case Support(rule) if fact in seen:
                yield f"{pad}{fact}  [by {rule.name}, shown above]"
            case Support(rule, premises):
                seen.add(fact)
                yield f"{pad}{fact}  [by {rule.name}]"
                for premise in premises:
                    if isinstance(premise, Atom):
                        yield from self.explain(premise, depth + 1, seen)
                    else:
                        label = "absent" if isinstance(premise, Negated) else "test"
                        yield f"{pad}  {premise}  [{label}]"

    def explain_absence(self, goal: Atom) -> Iterator[str]:
        relevant = [r for r in self.rules.values() if r.head.predicate == goal.predicate]
        if not relevant:
            yield f"no rule concludes {goal.predicate}"
        for rule in relevant:
            bindings = unify(rule.head, goal, {})
            if bindings is None:
                yield f"rule {rule.name}: head {rule.head} does not match"
                continue
            # The longest satisfiable prefix names the condition to blame.
            for length in range(1, len(rule.body) + 1):
                partial = next(self.satisfy(rule.body[:length], bindings), None)
                if partial is None:
                    blamed = rule.body[length - 1]
                    yield f"rule {rule.name}: fails at '{blamed.substitute(bindings)}'"
                    break
                bindings = partial[0]


class Session:
    """Maps input lines onto engine operations and prints the replies."""

    def __init__(self):
        self.engine = Engine()

    def handle(self, line: str) -> Iterator[str]:
        engine = self.engine
        keyword, _, rest = line.partition(" ")
        if keyword == "rule":
            engine.add_rule(Syntax.rule(line))
        elif keyword == "retract":
            engine.retract(Syntax.atom(rest))
        elif keyword == "?":
            engine.settle()
            yield from self.query(Syntax.atom(rest))
        elif keyword == "why":
            engine.settle()
            negated = rest.startswith("not ")
            goal = Syntax.atom(rest.removeprefix("not "))
            if goal.variables():
                raise EngineError("why needs a ground fact")
            if negated and goal in engine.supports:
                raise EngineError(f"{goal} holds")
            if not negated and goal not in engine.supports:
                raise EngineError(f"{goal} does not hold (try: why not)")
            yield from engine.explain_absence(goal) if negated else engine.explain(goal)
        else:
            engine.tell(Syntax.atom(line))

    def query(self, goal: Atom) -> Iterator[str]:
        answers = [bindings for _, bindings in self.engine.matches(goal, {})]
        if all(variable == ANYTHING for variable in goal.variables()):
            yield "yes" if answers else "no"
            return
        lines = {", ".join(f"{var} = {value}" for var, value in b.items()) for b in answers}
        yield from sorted(lines) or ["no answers"]


def main() -> None:
    session = Session()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("%")[0].strip().removesuffix(".")
        if not line:
            continue
        if line.startswith(("?", "why")):
            print(f"> {line}")
        try:
            for reply in session.handle(line):
                print(f"  {reply}")
        except EngineError as error:
            print(f"  line {number}: {error}")
    try:
        session.engine.settle()
    except EngineError as error:
        print(f"cannot settle: {error}")
    engine = session.engine
    print(f"{len(engine.asserted)} facts given, {len(engine.rules)} rules, {engine.firings} derived")


if __name__ == "__main__":
    main()
