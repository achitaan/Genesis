"""A miniature Prolog.

Clauses are read from standard input and added to the database; a line that
starts with ?- is a query, answered at once with at most ten solutions.
Supports lists, arithmetic, comparison, cut, negation, findall and between.
"""

import operator
import re
import sys
from itertools import islice

MAX_ANSWERS = 10
MAX_STEPS = 100_000


class PrologError(Exception):
    pass


class Var:
    counter = 0

    def __init__(self, name):
        Var.counter += 1
        self.name, self.id, self.value = name, Var.counter, None


class Struct:
    """A compound term; an atom is a Struct without arguments."""

    __slots__ = ("name", "args")

    def __init__(self, name, *args):
        self.name, self.args = name, args

    @property
    def key(self):
        return self.name, len(self.args)


NIL = Struct("[]")


def make_list(items, tail=NIL):
    for item in reversed(items):
        tail = Struct(".", item, tail)
    return tail


# ---------------------------------------------------------------- reading

TOKENS = re.compile(r"""
    (?P<skip>\s+|%[^\n]*)
  | (?P<number>\d+)
  | (?P<var>[A-Z_]\w*)
  | (?P<atom>[a-z]\w*|\[\]|!)
  | '(?P<quoted>[^'\n]*)'
  | (?P<op>:-|\?-|=:=|=\\=|=<|>=|\\=|\\\+|//|[-+*=<>()\[\]|,])
  | (?P<stop>\.(?=\s|%|$))
""", re.X)

INFIX = {  # name: (priority, largest priority allowed on the left, on the right)
    **dict.fromkeys(["=", "\\=", "is", "<", ">", "=<", ">=", "=:=", "=\\="], (700, 699, 699)),
    **dict.fromkeys(["+", "-"], (500, 500, 499)),
    **dict.fromkeys(["*", "//", "mod"], (400, 400, 399)),
}


def tokenize(text):
    """Yield sentences as lists of (kind, text, line), without the final stop."""
    pos, line, sentence = 0, 1, []
    while pos < len(text):
        match = TOKENS.match(text, pos)
        if match is None:
            kind, value = "bad", text[pos]
            pos += 1
        else:
            kind, value = match.lastgroup, match[match.lastgroup]
            pos = match.end()
        if kind == "stop":
            yield sentence
            sentence = []
        elif kind != "skip":
            sentence.append((kind, value, line))
        line += value.count("\n")
    if sentence:
        yield sentence + [("bad", "end of input", line)]


class Reader:
    def __init__(self, sentence):
        self.tokens = sentence + [("end", ".", sentence[-1][2] if sentence else 0)]
        self.pos = 0
        self.vars = {}

    def peek(self, *values):
        kind, value, _ = self.tokens[self.pos]
        return kind in ("op", "atom") and value in values

    def accept(self, value):
        if self.peek(value):
            self.pos += 1
            return True
        return False

    def fail(self):
        _, value, line = self.tokens[self.pos]
        raise PrologError(f"syntax error at line {line}, near {value!r}")

    def expect(self, value):
        if not self.accept(value):
            self.fail()

    def term(self, limit=700):
        left, priority = self.primary(), 0
        while True:
            name = self.tokens[self.pos][1]
            if not self.peek(*INFIX) or INFIX[name][0] > limit or priority > INFIX[name][1]:
                return left
            self.pos += 1
            priority, _, right = INFIX[name]
            left = Struct(name, left, self.term(right))

    def terms(self):
        found = [self.term()]
        while self.accept(","):
            found.append(self.term())
        return found

    def primary(self):
        kind, value, _ = self.tokens[self.pos]
        self.pos += 1
        if kind == "number":
            return int(value)
        if kind == "var":
            if value == "_":
                return Var("_")
            return self.vars.setdefault(value, Var(value))
        if kind in ("atom", "quoted"):
            if self.accept("("):
                args = self.terms()
                self.expect(")")
                return Struct(value, *args)
            return Struct(value) if value != "[]" else NIL
        if kind == "op" and value == "(":
            inner = self.terms()
            self.expect(")")
            return inner[0] if len(inner) == 1 else conjunction(inner)
        if kind == "op" and value == "[":
            items = self.terms()
            tail = self.term() if self.accept("|") else NIL
            self.expect("]")
            return make_list(items, tail)
        if kind == "op" and value == "-":
            operand = self.term(200)
            return -operand if isinstance(operand, int) else Struct("-", 0, operand)
        if kind == "op" and value == "\\+":
            return Struct("\\+", self.term())
        self.pos -= 1
        self.fail()

    def sentence(self):
        """Return (head, goals); the head is None for a query."""
        head = None if self.accept("?-") else self.term(0)
        goals = self.terms() if head is None or self.accept(":-") else []
        if self.tokens[self.pos][0] != "end":
            self.fail()
        return head, goals


def conjunction(goals):
    *front, last = goals
    return Struct(",", front[0], conjunction([*front[1:], last])) if front else last


# ------------------------------------------------------------------ terms

def deref(term):
    while isinstance(term, Var) and term.value is not None:
        term = term.value
    return term


def show(term, limit=999):
    term = deref(term)
    if isinstance(term, Var):
        return f"_{term.name}" if term.name != "_" else "_"
    if isinstance(term, int):
        return str(term)
    if term.key == (".", 2):
        items = []
        while isinstance(term, Struct) and term.key == (".", 2):
            items.append(show(term.args[0]))
            term = deref(term.args[1])
        tail = "" if term is NIL else "|" + show(term)
        return f"[{', '.join(items)}{tail}]"
    if len(term.args) == 2 and term.name in INFIX:
        priority, left, right = INFIX[term.name]
        space = " " if priority == 700 or term.name.isalpha() else ""
        text = f"{show(term.args[0], left)}{space}{term.name}{space}{show(term.args[1], right)}"
        return f"({text})" if priority > limit else text
    if term.key == (",", 2):
        return f"({show(term.args[0])}, {show(term.args[1])})"
    plain = re.fullmatch(r"[a-z]\w*|\[\]|[^\w\s]+", term.name)
    name = term.name if plain else f"'{term.name}'"
    return f"{name}({', '.join(map(show, term.args))})" if term.args else name


def rename(term, table):
    """Copy a term, giving it fresh variables."""
    term = deref(term)
    if isinstance(term, Var):
        return table.setdefault(term, Var(term.name))
    if isinstance(term, Struct) and term.args:
        return Struct(term.name, *(rename(arg, table) for arg in term.args))
    return term


def compute(term):
    term = deref(term)
    if isinstance(term, int):
        return term
    if isinstance(term, Var):
        raise PrologError("arithmetic on an unbound variable")
    if len(term.args) == 2 and term.name in ARITHMETIC:
        left, right = map(compute, term.args)
        try:
            return ARITHMETIC[term.name](left, right)
        except ZeroDivisionError:
            raise PrologError("division by zero") from None
    raise PrologError(f"{show(term)} is not a number")


def quotient(a, b):
    """Integer division rounding towards zero."""
    return abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)


ARITHMETIC = {
    "+": int.__add__, "-": int.__sub__, "*": int.__mul__, "//": quotient, "mod": operator.mod,
}
COMPARISONS = {
    "<": int.__lt__, ">": int.__gt__, "=<": int.__le__,
    ">=": int.__ge__, "=:=": int.__eq__, "=\\=": int.__ne__,
}


# ----------------------------------------------------------------- engine

class Engine:
    """Depth-first search with an explicit stack of choice points.

    Goals still to be proved form a linked list (goal, cut_height, rest), where
    cut_height is the size the choice stack returns to when that goal is a cut.
    """

    def __init__(self):
        self.database = {("true", 0): [(Struct("true"), [])], ("fail", 0): []}
        self.trail, self.output = [], []

    def add(self, head, goals):
        if not isinstance(head, Struct):
            raise PrologError("a clause needs an atom or a structure as its head")
        if head.key in BUILTINS or head.key in CONTROL:
            raise PrologError(f"cannot redefine {head.name}/{len(head.args)}")
        self.database.setdefault(head.key, []).append((head, goals))

    def bind(self, var, value):
        var.value = value
        self.trail.append(var)

    def undo(self, mark):
        while len(self.trail) > mark:
            self.trail.pop().value = None

    def unify(self, a, b):
        pending = [(a, b)]
        while pending:
            a, b = map(deref, pending.pop())
            if a is b:
                continue
            if isinstance(a, Var):
                self.bind(a, b)
            elif isinstance(b, Var):
                self.bind(b, a)
            elif isinstance(a, int) or isinstance(b, int):
                if a != b:
                    return False
            elif a.key != b.key:
                return False
            else:
                pending.extend(zip(a.args, b.args))
        return True

    def solve(self, goals, budget):
        """Yield once per solution, leaving the variables bound meanwhile.

        `budget` is a one-element list so that nested searches share it."""
        base = len(self.trail)
        rest = None
        for goal in reversed(goals):
            rest = (goal, 0, rest)
        choices = []        # (trail mark, iterator over alternative goal lists)
        while True:
            if rest is None:
                yield
                alternatives = iter(())
            else:
                budget[0] -= 1
                if budget[0] < 0:
                    raise PrologError("gave up: too many steps")
                goal, height, rest = rest
                goal = deref(goal)
                if isinstance(goal, Struct) and goal.key == ("!", 0):
                    del choices[height:]
                    continue
                if isinstance(goal, Struct) and goal.key == (",", 2):
                    rest = (goal.args[0], height, (goal.args[1], height, rest))
                    continue
                alternatives = self.expand(goal, rest, len(choices), budget)
            choices.append((len(self.trail), alternatives))
            while choices:
                mark, alternatives = choices[-1]
                self.undo(mark)
                rest = next(alternatives, False)
                if rest is not False:
                    break
                choices.pop()
            else:
                self.undo(base)
                return

    def expand(self, goal, rest, height, budget):
        """Yield the goal list left over after each way of proving `goal`."""
        if not isinstance(goal, Struct):
            raise PrologError(f"{show(goal)} cannot be called")
        if goal.key in BUILTINS:
            method = getattr(self, "goal_" + BUILTINS[goal.key])
            for _ in method(*goal.args, budget):
                yield rest
            return
        if goal.name in COMPARISONS and len(goal.args) == 2:
            if COMPARISONS[goal.name](*map(compute, goal.args)):
                yield rest
            return
        if goal.key not in self.database:
            raise PrologError(f"unknown predicate {goal.name}/{len(goal.args)}")
        for head, body in list(self.database[goal.key]):
            mark, table = len(self.trail), {}
            if self.unify(goal, rename(head, table)):
                following = rest
                for item in reversed(body):
                    following = (rename(item, table), height, following)
                yield following
            else:
                self.undo(mark)

    # Built-in predicates: generators that yield once per success.

    def goal_equal(self, a, b, _):
        if self.unify(a, b):
            yield

    def goal_differ(self, a, b, budget):
        return self.goal_not(Struct("=", a, b), budget)

    def goal_is(self, target, expression, _):
        if self.unify(target, compute(expression)):
            yield

    def goal_not(self, goal, budget):
        search = self.solve([goal], budget)
        mark = len(self.trail)
        if next(search, "none") == "none":
            yield
        self.undo(mark)

    def goal_findall(self, template, goal, result, budget):
        found = [rename(template, {}) for _ in self.solve([goal], budget)]
        if self.unify(result, make_list(found)):
            yield

    def goal_between(self, low, high, value, _):
        for number in range(compute(low), compute(high) + 1):
            mark = len(self.trail)
            if self.unify(value, number):
                yield
            self.undo(mark)

    def goal_write(self, term, _):
        self.output.append(show(term))
        yield

    def goal_nl(self, _):
        self.output.append("\n")
        yield


CONTROL = {(name, 2) for name in COMPARISONS} | {("!", 0), (",", 2), ("true", 0), ("fail", 0)}
BUILTINS = {
    ("=", 2): "equal", ("\\=", 2): "differ",
    ("is", 2): "is", ("\\+", 1): "not", ("findall", 3): "findall", ("between", 3): "between",
    ("write", 1): "write", ("nl", 0): "nl",
}


def answer(engine, goals, variables):
    """Yield the lines that answer one query."""
    named = [(name, var) for name, var in variables.items() if not name.startswith("_")]
    count = 0
    for _ in islice(engine.solve(goals, [MAX_STEPS]), MAX_ANSWERS):
        count += 1
        bindings = [f"{name} = {show(var, 699)}" for name, var in named if deref(var) is not var]
        yield ", ".join(bindings) or "yes"
        if not named:
            return
    if count == 0:
        yield "no"
    elif count == MAX_ANSWERS:
        yield "(stopping here)"


def main():
    engine = Engine()
    for sentence in tokenize(sys.stdin.read()):
        reader = Reader(sentence)
        try:
            head, goals = reader.sentence()
            if head is not None:
                engine.add(head, goals)
                continue
            print("?- " + ", ".join(map(show, goals)))
            for line in answer(engine, goals, reader.vars):
                printed = "".join(engine.output)
                engine.output.clear()
                if printed:
                    print("\n".join("  | " + text for text in printed.rstrip("\n").split("\n")))
                print(f"  {line}")
        except PrologError as exc:
            engine.undo(0)
            engine.output.clear()
            print(f"  error: {exc}")
        except RecursionError:
            engine.undo(0)
            print("  error: term or negation nested too deeply")


if __name__ == "__main__":
    main()
