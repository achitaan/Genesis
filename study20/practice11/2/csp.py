"""Constraint solver for small integer problems.

A problem is described line by line and handled when its goal is read:

    problem TITLE
    var NAME[, NAME...] in LOW..HIGH      or   var NAME in {1, 4, 9}
    require EXPRESSION                    Python syntax, chained comparisons ok
    different NAME, NAME, ...
    solve [N]  |  count  |  minimize EXPRESSION  |  maximize EXPRESSION
    show NAME NAME ... / NAME NAME ...    print solutions as a grid

Expressions are parsed with the ast module but only a small arithmetic and
logical subset is accepted, so nothing in the input is ever executed.  Every
constraint narrows domains by enumerating its last free variables, and search
branches on the variable with the smallest remaining domain.
"""

import ast
import itertools
import math
import operator
import sys
from collections import deque
from contextlib import contextmanager
from functools import cached_property, reduce

MAX_DOMAIN = 1000
NODE_LIMIT = 200_000
ENUMERATION_CAP = 2500


class ModelError(Exception):
    pass


class SearchLimit(Exception):
    pass


class Undefined(Exception):
    """An expression has no value, e.g. division by zero."""


def guarded(function):
    def apply(a, b):
        if b == 0:
            raise Undefined
        return function(a, b)
    return apply


BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.FloorDiv: guarded(operator.floordiv), ast.Mod: guarded(operator.mod),
}
COMPARE = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
    ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
}
UNARY = {ast.USub: operator.neg, ast.Not: operator.not_}
FUNCTIONS = {"abs": abs, "min": min, "max": max, "gcd": math.gcd}


class ExpressionCompiler(ast.NodeVisitor):
    """Turn a checked syntax tree into a closure over an assignment dict."""

    def __init__(self, known):
        self.known = known
        self.names = []

    @classmethod
    def compile(cls, text, known):
        try:
            tree = ast.parse(text.strip(), mode="eval")
        except (SyntaxError, ValueError, RecursionError):
            raise ModelError(f"cannot parse expression: {text.strip()!r}") from None
        compiler = cls(known)
        return compiler.visit(tree.body), tuple(compiler.names)

    def generic_visit(self, node):
        raise ModelError(f"{type(node).__name__} is not allowed in expressions")

    def visit_Constant(self, node):
        if type(node.value) is not int:
            raise ModelError(f"only integers are allowed, not {node.value!r}")
        return lambda env, value=node.value: value

    def visit_Name(self, node):
        if node.id not in self.known:
            raise ModelError(f"unknown variable {node.id!r}")
        if node.id not in self.names:
            self.names.append(node.id)
        return operator.itemgetter(node.id)

    def visit_BinOp(self, node):
        if (function := BINARY.get(type(node.op))) is None:
            return self.generic_visit(node.op)
        left, right = self.visit(node.left), self.visit(node.right)
        return lambda env: function(left(env), right(env))

    def visit_UnaryOp(self, node):
        if (function := UNARY.get(type(node.op))) is None:
            return self.generic_visit(node.op)
        operand = self.visit(node.operand)
        return lambda env: function(operand(env))

    def visit_BoolOp(self, node):
        parts = [self.visit(value) for value in node.values]
        combine = all if isinstance(node.op, ast.And) else any
        return lambda env: combine(part(env) for part in parts)

    def visit_Compare(self, node):
        terms = [self.visit(term) for term in (node.left, *node.comparators)]
        tests = [COMPARE.get(type(op)) or self.generic_visit(op) for op in node.ops]

        def check(env):
            values = [term(env) for term in terms]
            return all(test(a, b) for test, (a, b) in zip(tests, itertools.pairwise(values)))
        return check

    def visit_Call(self, node):
        name = getattr(node.func, "id", None)
        if name not in FUNCTIONS or node.keywords or len(node.args) < (1 if name == "abs" else 2):
            raise ModelError("bad function call; use abs, min, max or gcd")
        if name == "abs" and len(node.args) > 1:
            raise ModelError("abs takes one argument")
        args = [self.visit(arg) for arg in node.args]
        return lambda env: FUNCTIONS[name](*(arg(env) for arg in args))


class Formula:
    """An arbitrary condition, filtered by enumeration once it is small enough."""

    def __init__(self, test, names):
        self.test = test
        self.names = names

    def holds(self, env):
        try:
            return bool(self.test(env))
        except Undefined:
            return False

    def narrow(self, domains):
        """Yield (name, supported values) for variables that can be narrowed."""
        sizes = [len(domains[name]) for name in self.names]
        if math.prod(sizes) > ENUMERATION_CAP:
            return
        supported = [set() for _ in self.names]
        for values in itertools.product(*(domains[name] for name in self.names)):
            if self.holds(dict(zip(self.names, values))):
                for seen, value in zip(supported, values):
                    seen.add(value)
        yield from zip(self.names, supported)


class AllDifferent:
    def __init__(self, names):
        self.names = names

    def narrow(self, domains):
        for name in self.names:
            if len(domains[name]) == 1:
                taken = domains[name][0]
                for other in self.names:
                    if other != name and taken in domains[other]:
                        yield other, set(domains[other]) - {taken}
        # Pigeonhole: there must be at least as many values as variables.
        available = reduce(set.union, (domains[name] for name in self.names), set())
        if len(available) < len(self.names):
            yield self.names[0], set()


class Solver:
    def __init__(self, domains, constraints):
        self.domains = dict(domains)
        self.constraints = constraints
        self.nodes = 0
        self.trail = []

    @cached_property
    def watchers(self):
        table = {name: [] for name in self.domains}
        for constraint in self.constraints:
            for name in constraint.names:
                table[name].append(constraint)
        return table

    @contextmanager
    def choice_point(self):
        """Undo every domain change made inside the block."""
        mark = len(self.trail)
        try:
            yield
        finally:
            while len(self.trail) > mark:
                name, old = self.trail.pop()
                self.domains[name] = old

    def _restrict(self, name, allowed):
        """Intersect a domain with a set; return True if it shrank."""
        old = self.domains[name]
        new = tuple(value for value in old if value in allowed)
        if len(new) == len(old):
            return False
        self.trail.append((name, old))
        self.domains[name] = new
        return True

    def _propagate(self, queue):
        queue = deque(queue)
        while queue:
            constraint = queue.popleft()
            for name, allowed in constraint.narrow(self.domains):
                if self._restrict(name, allowed):
                    if not self.domains[name]:
                        return False
                    queue.extend(c for c in self.watchers[name] if c not in queue)
        return True

    def solutions(self):
        with self.choice_point():
            if self._propagate(self.constraints):
                yield from self._search()

    def _search(self):
        self.nodes += 1
        if self.nodes > NODE_LIMIT:
            raise SearchLimit
        free = [name for name, domain in self.domains.items() if len(domain) > 1]
        if not free:
            yield {name: domain[0] for name, domain in self.domains.items()}
            return
        name = min(free, key=lambda n: (len(self.domains[n]), -len(self.watchers[n])))
        for value in self.domains[name]:
            with self.choice_point():
                self._restrict(name, {value})
                if self._propagate(self.watchers[name]):
                    yield from self._search()

    def optimum(self, objective, better):
        """Branch and bound: each solution must improve on the one before."""
        score, names = objective
        best = None

        def improves(env):
            return best is None or better(score(env), score(best))

        self.constraints.append(Formula(improves, names))
        for env in self.solutions():
            if improves(env):
                best = env
        return best


class Problem:
    def __init__(self, title):
        self.title = title
        self.domains = {}
        self.constraints = []
        self.layout = None

    def declare(self, text):
        names, found, spec = text.partition(" in ")
        names = self._names(names, known=False)
        spec = spec.strip()
        try:
            if spec.startswith("{") and spec.endswith("}"):
                values = sorted({int(part) for part in spec[1:-1].split(",")})
            else:
                low, high = map(int, spec.split(".."))
                values = range(low, min(high, low + MAX_DOMAIN) + 1)
        except ValueError:
            raise ModelError(f"bad domain {spec!r}") from None
        if not 0 < len(values) <= MAX_DOMAIN:
            raise ModelError(f"domain must hold 1 to {MAX_DOMAIN} values")
        self.domains.update(dict.fromkeys(names, tuple(values)))

    def _names(self, text, known=True):
        names = text.replace(",", " ").split()
        for name in names:
            if not name.isidentifier():
                raise ModelError(f"bad variable name {name!r}")
            if (name in self.domains) != known:
                raise ModelError(f"variable {name!r} is " + ("unknown" if known else "already declared"))
        if not names or len(names) > len(dict.fromkeys(names)):
            raise ModelError("expected a list of distinct names")
        return names

    def require(self, text):
        self.constraints.append(Formula(*ExpressionCompiler.compile(text, self.domains)))

    def different(self, text):
        self.constraints.append(AllDifferent(self._names(text)))

    def show(self, text):
        self.layout = [self._names(row) for row in text.split("/")]

    def display(self, env):
        if self.layout is None:
            print("   ", " ".join(f"{name}={value}" for name, value in env.items()))
            return
        width = max(len(str(env[name])) for row in self.layout for name in row)
        for row in self.layout:
            print("   ", " ".join(f"{env[name]:>{width}}" for name in row))

    def goal(self, kind, text):
        if not self.domains:
            raise ModelError("no variables declared")
        solver = Solver(self.domains, list(self.constraints))
        if kind in ("minimize", "maximize"):
            objective = ExpressionCompiler.compile(text, self.domains)
            best = solver.optimum(objective, operator.lt if kind == "minimize" else operator.gt)
            print(f"  {kind} {text}: {'infeasible' if best is None else objective[0](best)}")
            if best is not None:
                self.display(best)
        elif kind == "count":
            print(f"  {sum(1 for _ in solver.solutions())} solution(s)")
        else:
            if text and not text.isdecimal():
                raise ModelError(f"bad solution count {text!r}")
            number = 0
            for number, env in enumerate(itertools.islice(solver.solutions(), int(text or 1)), 1):
                print(f"  solution {number}")
                self.display(env)
            if not number:
                print("  no solution")
        print(f"  ({solver.nodes} search nodes)")


def main():
    problem = Problem("untitled")
    for number, line in enumerate(sys.stdin, 1):
        keyword, _, rest = line.partition("#")[0].strip().partition(" ")
        rest = rest.strip()
        try:
            match keyword:
                case "":
                    pass
                case "problem":
                    problem = Problem(rest)
                    print(f"== {rest or 'untitled'}")
                case "var":
                    problem.declare(rest)
                case "require" | "different" | "show":
                    getattr(problem, keyword)(rest)
                case "solve" | "count" | "minimize" | "maximize":
                    problem.goal(keyword, rest)
                case _:
                    raise ModelError(f"unknown keyword {keyword!r}")
        except ModelError as error:
            print(f"  line {number}: {error}")
        except Undefined:
            print(f"  line {number}: objective is undefined for a solution")
        except SearchLimit:
            print(f"  line {number}: gave up after {NODE_LIMIT} nodes")


if __name__ == "__main__":
    main()
