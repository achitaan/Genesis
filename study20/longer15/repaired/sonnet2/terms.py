#!/usr/bin/env python3
"""Term rewriting: read commands from stdin, print results to stdout."""

import re
import sys

MAX_NUMBER = 999999999999
MAX_DEPTH = 100
MAX_PARTS = 1000
MAX_EXPLORED = 2000
CALC_NAMES = ("$add", "$sub", "$mul", "$div", "$mod", "$lt", "$eq")
SIGN_CHARS = "+-*/<>=&|^~!?@%"
TOKEN_RE = re.compile(
    r"(?P<word>[A-Za-z][A-Za-z0-9_]*)|(?P<number>[0-9]+)|(?P<calc>\$[A-Za-z][A-Za-z0-9_]*)"
    r"|(?P<sign>[" + re.escape(SIGN_CHARS) + r"]{1,3})|(?P<punct>[(),:])"
)
NAME_RE = re.compile(r"[a-z][A-Za-z0-9_]*")


class CommandError(Exception):
    """An error to be reported for the current line."""


def is_name(text):
    return NAME_RE.fullmatch(text) is not None and text != "when"


# ---------------------------------------------------------------- terms

class Term:
    """An immutable term. `head` is an int for numbers, else a string."""

    __slots__ = ("head", "args", "size", "depth", "digest", "normal_for")

    def __init__(self, head, args=()):
        self.head = head
        self.args = args
        size, depth = 1, 0
        for arg in args:
            size += arg.size
            if arg.depth > depth:
                depth = arg.depth
        self.size = size
        self.depth = depth + 1
        self.digest = hash((head, tuple(a.digest for a in args)))
        self.normal_for = None  # rule set in which nothing fits inside

    def __eq__(self, other):
        if self is other:
            return True
        return (self.digest == other.digest and self.size == other.size
                and self.head == other.head and self.args == other.args)

    def __hash__(self):
        return self.digest

    @property
    def is_variable(self):
        return type(self.head) is str and "A" <= self.head[0] <= "Z"

    @property
    def is_number(self):
        return type(self.head) is int

    def too_big(self):
        return self.depth > MAX_DEPTH or self.size > MAX_PARTS


def variables_of(*terms):
    """Variable names in order of first occurrence."""
    found, seen = {}, set()
    stack = list(reversed(terms))
    while stack:
        term = stack.pop()
        if id(term) in seen:
            continue
        seen.add(id(term))
        if term.is_variable:
            found.setdefault(term.head, None)
        stack.extend(reversed(term.args))
    return list(found)


def substitute(term, bindings, memo=None):
    """Replace variables (simultaneously) according to `bindings`."""
    if memo is None:
        memo = {}
    result = memo.get(id(term))
    if result is None:
        if term.is_variable:
            result = bindings.get(term.head, term)
        elif not term.args:
            result = term
        else:
            args = tuple(substitute(a, bindings, memo) for a in term.args)
            same = all(a is b for a, b in zip(args, term.args))
            result = term if same else Term(term.head, args)
        memo[id(term)] = result
    return result


def match(pattern, term, bindings):
    if pattern.is_variable:
        bound = bindings.get(pattern.head)
        if bound is None:
            bindings[pattern.head] = term
            return True
        return bound == term
    if pattern.head != term.head or len(pattern.args) != len(term.args):
        return False
    return all(match(p, t, bindings) for p, t in zip(pattern.args, term.args))


def unify(first, second):
    """Return the bindings that make both terms the same, or None."""
    bindings = {}
    pairs = [(first, second)]
    while pairs:
        a, b = pairs.pop()
        memo = {}
        a = substitute(a, bindings, memo)
        b = substitute(b, bindings, memo)
        if a == b:
            continue
        if a.is_variable or b.is_variable:
            var, value = (a.head, b) if a.is_variable else (b.head, a)
            if var in variables_of(value):
                return None
            step, memo = {var: value}, {}
            for name in bindings:
                bindings[name] = substitute(bindings[name], step, memo)
            bindings[var] = value
        elif a.head == b.head and len(a.args) == len(b.args):
            pairs.extend(reversed(list(zip(a.args, b.args))))
        else:
            return None
    return bindings


# ---------------------------------------------------------------- operators

class Operators:
    def __init__(self):
        self.prefix = {}   # sign -> (level, kind)
        self.infix = {}
        self.level_kind = {}

    def define(self, sign, level, kind):
        other = self.level_kind.get(level)
        if other is not None and other != kind:
            raise CommandError(f"level {level} is {other}")
        table = self.prefix if kind == "prefix" else self.infix
        if sign in table:
            raise CommandError(f"operator {sign} is there already")
        table[sign] = (level, kind)
        self.level_kind[level] = kind

    def table_for(self, term):
        if len(term.args) == 1:
            return self.prefix.get(term.head)
        if len(term.args) == 2:
            return self.infix.get(term.head)
        return None

    def format(self, term):
        operator = self.table_for(term)
        if operator is None:
            if not term.args:
                return str(term.head)
            return f"{term.head}({', '.join(self.format(a) for a in term.args)})"
        level, kind = operator
        if kind == "prefix":
            inner = self._wrapped(term.args[0], level)
            space = " " if inner[0] in SIGN_CHARS else ""
            return f"{term.head}{space}{inner}"
        left = self._wrapped(term.args[0], level if kind == "left" else level + 1)
        right = self._wrapped(term.args[1], level if kind == "right" else level + 1)
        return f"{left} {term.head} {right}"

    def _wrapped(self, term, minimum):
        operator = self.table_for(term)
        text = self.format(term)
        if operator is not None and operator[0] < minimum:
            return f"({text})"
        return text


# ---------------------------------------------------------------- reading

class Token:
    __slots__ = ("kind", "text", "column")

    def __init__(self, kind, text, column):
        self.kind, self.text, self.column = kind, text, column


def tokenize(line, start):
    tokens = []
    position, end = start, len(line.rstrip(" "))
    while position < end:
        if line[position] == " ":
            position += 1
            continue
        found = TOKEN_RE.match(line, position)
        kind = found.lastgroup if found else None
        if kind is None or (kind == "calc" and found.group() not in CALC_NAMES):
            raise CommandError(f"column {position + 1}: unexpected character {line[position]}")
        text = found.group()
        if kind == "number" and int(text) > MAX_NUMBER:
            raise CommandError(f"column {position + 1}: number too large")
        tokens.append(Token(kind, text, position + 1))
        position = found.end()
    tokens.append(Token("end", "", end + 1))
    return tokens


class Parser:
    def __init__(self, line, start, operators):
        self.tokens = tokenize(line, start)
        self.index = 0
        self.operators = operators

    @property
    def current(self):
        return self.tokens[self.index]

    def advance(self):
        token = self.current
        self.index += 1
        return token

    def fail(self):
        token = self.current
        what = "end of line" if token.kind == "end" else token.text
        raise CommandError(f"column {token.column}: unexpected {what}")

    def accept(self, text):
        if self.current.text == text:
            self.index += 1
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def expect_end(self):
        if self.current.kind != "end":
            self.fail()

    def term(self):
        return self._expression(0)[0]

    def _expression(self, minimum):
        """Parse a term whose outer operator has at least level `minimum`."""
        left, left_level = self._primary(minimum)
        while self.current.kind == "sign" and self.current.text in self.operators.infix:
            level, kind = self.operators.infix[self.current.text]
            needed = level if kind == "left" else level + 1
            if level < minimum or left_level < needed:
                break
            sign = self.advance().text
            right, _ = self._expression(level if kind == "right" else level + 1)
            left, left_level = Term(sign, (left, right)), level
        return left, left_level

    def _primary(self, minimum):
        token = self.current
        if token.kind == "number":
            self.advance()
            return Term(int(token.text)), 10
        if token.kind == "word" and "A" <= token.text[0] <= "Z":
            self.advance()
            return Term(token.text), 10
        if token.kind == "calc" or (token.kind == "word" and token.text != "when"):
            self.advance()
            args = []
            if self.accept("("):
                args.append(self.term())
                while self.accept(","):
                    args.append(self.term())
                self.expect(")")
            return Term(token.text, tuple(args)), 10
        if token.text == "(":
            self.advance()
            inner = self.term()
            self.expect(")")
            return inner, 10
        if token.kind == "sign" and token.text in self.operators.prefix:
            level = self.operators.prefix[token.text][0]
            if level >= minimum:
                self.advance()
                argument, _ = self._expression(level)
                return Term(token.text, (argument,)), level
        self.fail()

    def operand(self):
        """A variable or a number, as used in tests."""
        token = self.current
        if token.kind == "number":
            self.advance()
            return Term(int(token.text))
        if token.kind == "word" and "A" <= token.text[0] <= "Z":
            self.advance()
            return Term(token.text)
        self.fail()


# ---------------------------------------------------------------- rules

class Test:
    def __init__(self, left, relation, right):
        self.left, self.relation, self.right = left, relation, right

    def holds(self, bindings):
        a = substitute(self.left, bindings)
        if self.relation == "is number":
            return a.is_number
        if self.relation == "is name":
            return not a.args and type(a.head) is str and "a" <= a.head[0] <= "z"
        b = substitute(self.right, bindings)
        if self.relation == "less":
            return a.is_number and b.is_number and a.head < b.head
        return a != b

    def terms(self):
        return (self.left,) if self.right is None else (self.left, self.right)

    def format(self):
        text = f"{self.left.head} {self.relation}"
        return text if self.right is None else f"{text} {self.right.head}"


class Rule:
    def __init__(self, label, left, right, tests):
        self.label, self.left, self.right, self.tests = label, left, right, tests

    def apply(self, term):
        bindings = {}
        if match(self.left, term, bindings) and all(t.holds(bindings) for t in self.tests):
            return substitute(self.right, bindings)
        return None

    def format(self, operators):
        text = f"{self.label}: {operators.format(self.left)} -> {operators.format(self.right)}"
        if self.tests:
            text += " when " + ", ".join(t.format() for t in self.tests)
        return text


def parse_test(parser):
    left = parser.operand()
    if parser.accept("less"):
        return Test(left, "less", parser.operand())
    if parser.accept("not"):
        return Test(left, "not", parser.operand())
    parser.expect("is")
    for word in ("number", "name"):
        if parser.accept(word):
            return Test(left, f"is {word}", None)
    parser.fail()


def parse_rule(line, operators, labels):
    parser = Parser(line, 0, operators)
    token = parser.current
    if token.kind != "word" or not is_name(token.text):
        parser.fail()
    label = parser.advance().text
    parser.expect(":")
    left = parser.term()
    parser.expect("->")
    right = parser.term()
    tests = []
    if parser.accept("when"):
        tests.append(parse_test(parser))
        while parser.accept(","):
            tests.append(parse_test(parser))
    parser.expect_end()
    if left.is_variable:
        raise CommandError("left side is a variable")
    known = set(variables_of(left))
    used = variables_of(right, *(t for test in tests for t in test.terms()))
    for name in used:
        if name not in known:
            raise CommandError(f"variable {name} is not on the left side")
    if label in labels:
        raise CommandError(f"rule {label} is there already")
    return Rule(label, left, right, tests)


# ---------------------------------------------------------------- rewriting

def calculate(term):
    """Result of a calculating symbol at the top of `term`, or None."""
    head, args = term.head, term.args
    if head not in CALC_NAMES or len(args) != 2:
        return None
    if not (args[0].is_number and args[1].is_number):
        return None
    a, b = args[0].head, args[1].head
    if head == "$lt":
        return Term("true" if a < b else "false")
    if head == "$eq":
        return Term("true" if a == b else "false")
    if head in ("$div", "$mod") and b == 0:
        return None
    if head == "$add":
        value = a + b
    elif head == "$sub":
        value = a - b
    elif head == "$mul":
        value = a * b
    elif head == "$div":
        value = a // b
    else:
        value = a % b
    return Term(value) if 0 <= value <= MAX_NUMBER else None


class RuleSet:
    """The rules in use, indexed by the symbol of their left side."""

    def __init__(self, entries=()):
        self.entries = list(entries)  # (display name, Rule)
        self.index = {}
        for place, (_, rule) in enumerate(self.entries):
            key = (rule.left.head, len(rule.left.args))
            self.index.setdefault(key, []).append((place, rule))

    def results_at(self, term):
        """All (who, result) at the top; `who` is a calc name or rule place."""
        result = calculate(term)
        if result is not None:
            yield term.head, result
        for place, rule in self.index.get((term.head, len(term.args)), ()):
            result = rule.apply(term)
            if result is not None:
                yield place, result

    def step(self, term, outermost):
        """First step as (new term, who, path), or None."""
        if term.normal_for is self:
            return None
        if outermost:
            found = next(self.results_at(term), None)
            if found:
                return found[1], found[0], ()
        for number, arg in enumerate(term.args):
            found = self.step(arg, outermost)
            if found:
                new, who, path = found
                args = term.args[:number] + (new,) + term.args[number + 1:]
                return Term(term.head, args), who, (number + 1,) + path
        if not outermost:
            found = next(self.results_at(term), None)
            if found:
                return found[1], found[0], ()
        term.normal_for = self
        return None

    def all_steps(self, term):
        """Yield every term reachable from `term` in exactly one step."""
        if term.normal_for is self:
            return
        for _, result in self.results_at(term):
            yield result
        for number, arg in enumerate(term.args):
            for new in self.all_steps(arg):
                yield Term(term.head, term.args[:number] + (new,) + term.args[number + 1:])

    def name(self, who):
        return who if type(who) is str else self.entries[who][0]


class Outcome:
    def __init__(self, term, steps, status):
        self.term, self.steps, self.status = term, steps, status  # done/limit/big

    def summary(self, operators):
        if self.status == "big":
            return f"too big after {self.steps} steps"
        prefix = "limit after " if self.status == "limit" else ""
        return f"{prefix}{self.steps} steps: {operators.format(self.term)}"


def reduce_term(rules, term, limit, outermost, on_step=None):
    if term.too_big():
        return Outcome(term, 0, "big")
    steps = 0
    while True:
        found = rules.step(term, outermost)
        if found is None:
            return Outcome(term, steps, "done")
        if steps >= limit:
            return Outcome(term, steps, "limit")
        term, who, path = found
        steps += 1
        if on_step:
            on_step(steps, who, path, term)
        if term.too_big():
            return Outcome(term, steps, "big")


def positions(term, path=()):
    """Places without variables, in outermost order."""
    if term.is_variable:
        return
    yield path, term
    for number, arg in enumerate(term.args):
        yield from positions(arg, path + (number,))


def replace_at(term, path, new):
    if not path:
        return new
    number = path[0]
    args = term.args[:number] + (replace_at(term.args[number], path[1:], new),) + term.args[number + 1:]
    return Term(term.head, args)


def place_name(path):
    return ".".join(map(str, path)) if path else "top"


# ---------------------------------------------------------------- commands

def parse_number(field, low, high):
    if not re.fullmatch(r"[0-9]+", field) or not low <= int(field) <= high:
        raise CommandError(f"bad field {field}")
    return int(field)


def check_field(condition, field):
    if not condition:
        raise CommandError(f"bad field {field}")


class Interpreter:
    # command -> number of fields
    PLAIN = {"operator": 3, "list": 1, "strategy": 1, "limit": 1, "overlaps": 0, "usage": 0}
    # command -> (has a count before the terms, highest count, number of terms)
    TERM_COMMANDS = {
        "reduce": (None, 1), "trace": (100, 1), "equal": (None, 2), "explore": (20, 1),
        "match": (None, 2), "unify": (None, 2), "tree": (None, 1),
    }

    def __init__(self, lines, out):
        self.lines = lines
        self.out = out
        self.operators = Operators()
        self.collections = {}
        self.rules = RuleSet()
        self.outermost = False
        self.limit = 1000
        self.counts = {}

    def emit(self, text):
        self.out.append(text)

    def error(self, number, message):
        self.emit(f"line {number}: {message}")

    def text(self, term):
        return self.operators.format(term)

    def run(self):
        index = 0
        while index < len(self.lines):
            line = self.lines[index]
            fields = line.split()
            number = index + 1
            index += 1
            if not fields or fields[0].startswith("#"):
                continue
            if fields[0] == "rules":
                index = self.rules_block(number, fields[1:], index)
                continue
            try:
                self.command(line, fields[0], fields[1:])
            except CommandError as error:
                self.error(number, error)

    def command(self, line, word, fields):
        if word in self.PLAIN:
            if len(fields) != self.PLAIN[word]:
                raise CommandError("wrong number of fields")
            getattr(self, "do_" + word)(*fields)
        elif word == "use":
            if not fields:
                raise CommandError("wrong number of fields")
            self.do_use(fields)
        elif word in self.TERM_COMMANDS:
            self.term_command(line, word, fields)
        else:
            raise CommandError(f"unknown command {word}")

    def term_command(self, line, word, fields):
        highest, count = self.TERM_COMMANDS[word]
        skip = 2 if highest else 1
        if len(fields) < skip:
            raise CommandError("wrong number of fields")
        steps = parse_number(fields[0], 1, highest) if highest else None
        start = list(re.finditer(r"[^ ]+", line))[skip - 1].end()
        parser = Parser(line, start, self.operators)
        terms = [parser.term()]
        for _ in range(count - 1):
            parser.expect(",")
            terms.append(parser.term())
        parser.expect_end()
        arguments = ([steps] if highest else []) + terms
        getattr(self, "do_" + word)(*arguments)

    def rules_block(self, number, fields, index):
        body = []
        ended = False
        while index < len(self.lines):
            line = self.lines[index]
            index += 1
            words = line.split()
            if words == ["end"]:
                ended = True
                break
            if words and not words[0].startswith("#"):
                body.append((index, line))
        try:
            if len(fields) != 1:
                raise CommandError("wrong number of fields")
            name = fields[0]
            check_field(is_name(name), name)
            if not ended:
                raise CommandError("rules without end")
        except CommandError as error:
            self.error(number, error)
            return index
        rules, labels, failed = [], set(), False
        for line_number, line in body:
            try:
                rule = parse_rule(line, self.operators, labels)
            except CommandError as error:
                self.error(line_number, error)
                failed = True
                continue
            rules.append(rule)
            labels.add(rule.label)
        if not failed:
            self.collections[name] = rules
            self.emit(f"{name}: {len(rules)} rules")
        return index

    def do_operator(self, sign, level, kind):
        check_field(re.fullmatch("[" + re.escape(SIGN_CHARS) + "]{1,3}", sign) and sign != "->", sign)
        value = parse_number(level, 1, 9)
        check_field(kind in ("left", "right", "none", "prefix"), kind)
        self.operators.define(sign, value, kind)

    def collection(self, name):
        if name not in self.collections:
            raise CommandError(f"no rules {name}")
        return self.collections[name]

    def do_list(self, name):
        check_field(is_name(name), name)
        rules = self.collection(name)
        for rule in rules:
            self.emit(rule.format(self.operators))
        if not rules:
            self.emit("no rules here")

    def do_use(self, names):
        for name in names:
            check_field(is_name(name), name)
        entries = [(f"{name}.{rule.label}", rule)
                   for name in names for rule in self.collection(name)]
        self.rules = RuleSet(entries)
        self.counts = {}

    def do_strategy(self, word):
        check_field(word in ("innermost", "outermost"), word)
        self.outermost = word == "outermost"

    def do_limit(self, field):
        self.limit = parse_number(field, 1, 100000)

    def count_step(self, who):
        self.counts[who] = self.counts.get(who, 0) + 1

    def counted_reduce(self, term, limit, show=False):
        def on_step(step, who, path, result):
            self.count_step(who)
            if show:
                self.emit(f"{step}. {self.rules.name(who)} at {place_name(path)}: {self.text(result)}")

        return reduce_term(self.rules, term, limit, self.outermost, on_step)

    def do_reduce(self, term):
        self.emit(self.counted_reduce(term, self.limit).summary(self.operators))

    def do_trace(self, limit, term):
        self.emit(self.counted_reduce(term, limit, show=True).summary(self.operators))

    def do_equal(self, first, second):
        a = self.counted_reduce(first, self.limit)
        b = self.counted_reduce(second, self.limit)
        if a.status != "done" or b.status != "done":
            self.emit("not finished")
        elif a.term == b.term:
            self.emit(f"equal after {a.steps} and {b.steps} steps: {self.text(a.term)}")
        else:
            self.emit(f"different after {a.steps} and {b.steps} steps: "
                      f"{self.text(a.term)} / {self.text(b.term)}")

    def do_explore(self, limit, term):
        seen = {term}
        frontier = [term]
        finals = []
        for distance in range(limit + 1):
            following = []
            for current in frontier:
                possible = False
                for new in self.rules.all_steps(current):
                    possible = True
                    if distance == limit:
                        break
                    if new.too_big() or new in seen:
                        continue
                    seen.add(new)
                    following.append(new)
                    if len(seen) > MAX_EXPLORED:
                        self.emit(f"more than {MAX_EXPLORED} terms")
                        return
                if not possible:
                    finals.append((distance, self.text(current)))
            frontier = following
        self.emit(f"{len(seen)} terms, {len(finals)} final")
        for distance, text in sorted(finals):
            self.emit(f"{distance} steps: {text}")

    def print_bindings(self, names, bindings):
        lines = [f"{n} = {self.text(bindings[n])}" for n in names if n in bindings]
        self.out.extend(lines or ["same"])

    def do_match(self, pattern, term):
        bindings = {}
        if match(pattern, term, bindings):
            self.print_bindings(variables_of(pattern), bindings)
        else:
            self.emit("no match")

    def do_unify(self, first, second):
        bindings = unify(first, second)
        if bindings is None:
            self.emit("no unifier")
        else:
            self.print_bindings(variables_of(first, second), bindings)

    def do_tree(self, term):
        def walk(node, indent):
            self.emit(f"{'  ' * indent}{node.head}")
            for arg in node.args:
                walk(arg, indent + 1)

        walk(term, 0)
        self.emit(f"size {term.size}, depth {term.depth}")

    def do_overlaps(self):
        plain = [(place, name, rule) for place, (name, rule) in enumerate(self.rules.entries)
                 if not rule.tests]

        def renamed(rule, mark):
            names = {v: Term(v + mark) for v in variables_of(rule.left)}
            return substitute(rule.left, names), substitute(rule.right, names)

        first_side = [(place, name) + renamed(rule, "'") for place, name, rule in plain]
        second_side = [(place, name) + renamed(rule, '"') for place, name, rule in plain]
        total = open_count = 0
        for place_one, name_one, left_one, right_one in first_side:
            for path, part in positions(left_one):
                for place_two, name_two, left_two, right_two in second_side:
                    if not path and place_two <= place_one:
                        continue
                    if part.head != left_two.head or len(part.args) != len(left_two.args):
                        continue
                    bindings = unify(part, left_two)
                    if bindings is None:
                        continue
                    total += 1
                    overlap = substitute(left_one, bindings)
                    results = (substitute(right_one, bindings),
                               replace_at(overlap, path, substitute(right_two, bindings)))
                    names = {v: Term(f"V{i}") for i, v in enumerate(variables_of(overlap), 1)}
                    overlap, a, b = (substitute(t, names) for t in (overlap,) + results)
                    where = place_name(tuple(n + 1 for n in path))
                    self.emit(f"{name_one} and {name_two} at {where}: {self.text(overlap)}")
                    open_count += not self.report_join(a, b)
        self.emit(f"{total} overlaps, {open_count} not joined")

    def report_join(self, first, second):
        a, b = (reduce_term(self.rules, t, self.limit, self.outermost) for t in (first, second))
        if a.status != "done" or b.status != "done":
            self.emit("  not finished")
        elif a.term == b.term:
            self.emit(f"  joined: {self.text(a.term)}")
            return True
        else:
            self.emit(f"  open: {self.text(a.term)} / {self.text(b.term)}")
        return False

    def do_usage(self):
        keys = list(range(len(self.rules.entries))) + list(CALC_NAMES)
        lines = [f"{self.rules.name(k)}: {self.counts[k]} steps" for k in keys if self.counts.get(k)]
        self.out.extend(lines or ["nothing used"])


def main():
    sys.setrecursionlimit(20000)
    lines = [line.rstrip("\r") for line in sys.stdin.read().split("\n")]
    out = []
    Interpreter(lines, out).run()
    sys.stdout.write("".join(line + "\n" for line in out))


if __name__ == "__main__":
    main()
