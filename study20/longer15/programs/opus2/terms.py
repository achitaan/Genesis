"""Rewrite terms with rules until no rule fits any more.

Commands are read from stdin, results are written to stdout.  The program is
built from these layers, each using only the ones above it:

  Term and functions on terms (match, substitute, unify)
  Operators      the operator table; it also prints terms
  tokenize, Reader   from text to terms and rules
  Rule, Rewriter     single steps, whole reductions, exploring
  find_overlaps      critical pairs of rules
  Interpreter    the commands
"""

import re
import sys
from collections import Counter

MAX_NUMBER = 999_999_999_999
MAX_DEPTH = 100
MAX_SIZE = 1000
MAX_EXPLORED = 2000
ATOM_LEVEL = 10

SIGN_CHARACTERS = "+-*/<>=&|^~!?@%"
ARROW = "->"
WHEN = "when"
NAME = re.compile(r"(?!when\Z)[a-z][A-Za-z0-9_]*")
SIGN = re.compile(r"(?!->\Z)[-+*/<>=&|^~!?@%]{1,3}")
NUMBER = re.compile(r"[0-9]+")


class CommandError(Exception):
    """An error message for a line; for the line of the command by default."""


# ---------------------------------------------------------------- terms


class Term:
    """An immutable term.

    Numbers, variables and symbols are all kept as text in `symbol`; the first
    character tells them apart.
    """

    __slots__ = ("symbol", "args", "size", "depth", "is_variable",
                 "has_variables", "normal_for", "_hash")

    def __init__(self, symbol, args=()):
        self.symbol = symbol
        self.args = args
        self.is_variable = "A" <= symbol[0] <= "Z"
        self.normal_for = None  # the Rewriter that found no step in this term
        self._hash = None
        size = 1
        depth = 0
        has_variables = self.is_variable
        for arg in args:
            size += arg.size
            if arg.depth > depth:
                depth = arg.depth
            if arg.has_variables:
                has_variables = True
        self.size = size
        self.depth = depth + 1
        self.has_variables = has_variables

    def __hash__(self):
        if self._hash is None:
            self._hash = hash((self.symbol, self.args))
        return self._hash

    def __eq__(self, other):
        if self is other:
            return True
        return (self.symbol == other.symbol and self.size == other.size
                and hash(self) == hash(other) and self.args == other.args)

    @property
    def is_number(self):
        return "0" <= self.symbol[0] <= "9"

    @property
    def is_plain_name(self):
        return not self.args and "a" <= self.symbol[0] <= "z"

    @property
    def is_too_big(self):
        return self.depth > MAX_DEPTH or self.size > MAX_SIZE

    def with_arg(self, index, arg):
        return Term(self.symbol,
                    self.args[:index] + (arg,) + self.args[index + 1:])


def variables_of(*terms):
    """The names of all variables, in the order in which they first occur."""
    found = {}
    seen = set()

    def visit(term):
        if not term.has_variables or id(term) in seen:
            return
        seen.add(id(term))
        if term.is_variable:
            found[term.symbol] = True
        for arg in term.args:
            visit(arg)

    for term in terms:
        visit(term)
    return list(found)


def substitute(term, bindings):
    """Replace variables by terms, all at the same time."""
    done = {}  # shared parts are replaced only once

    def replace(part):
        if not part.has_variables:
            return part
        if part.is_variable:
            return bindings.get(part.symbol, part)
        result = done.get(id(part))
        if result is None:
            result = Term(part.symbol, tuple([replace(a) for a in part.args]))
            done[id(part)] = result
        return result

    return replace(term)


def match(pattern, term, bindings):
    """Extend `bindings` so that `pattern` becomes `term`; False if it cannot."""
    if pattern.is_variable:
        bound = bindings.setdefault(pattern.symbol, term)
        return bound is term or bound == term
    if pattern.symbol != term.symbol or len(pattern.args) != len(term.args):
        return False
    for sub_pattern, sub_term in zip(pattern.args, term.args):
        if not match(sub_pattern, sub_term, bindings):
            return False
    return True


def unify(first, second):
    """The replacements that make both terms the same, or None."""
    bindings = {}
    pairs = [(first, second)]
    while pairs:
        one, two = pairs.pop()
        one = substitute(one, bindings)
        two = substitute(two, bindings)
        if one == two:
            continue
        if not one.is_variable and two.is_variable:
            one, two = two, one
        if one.is_variable:
            if one.symbol in variables_of(two):
                return None
            replacement = {one.symbol: two}
            for name, value in bindings.items():
                bindings[name] = substitute(value, replacement)
            bindings[one.symbol] = two
        elif one.symbol == two.symbol and len(one.args) == len(two.args):
            pairs.extend(reversed(list(zip(one.args, two.args))))
        else:
            return None
    return bindings


def places_of(term, path=()):
    """All places as (path, part), every term before its arguments."""
    yield path, term
    for index, arg in enumerate(term.args):
        yield from places_of(arg, path + (index,))


def replace_at(term, path, part):
    if not path:
        return part
    index = path[0]
    return term.with_arg(index, replace_at(term.args[index], path[1:], part))


def format_place(path):
    return ".".join(str(index + 1) for index in path) or "top"


# ------------------------------------------------------------ operators


class Operator:
    """An operator with the lowest levels that its arguments may have."""

    def __init__(self, sign, level, kind):
        self.sign = sign
        self.level = level
        self.kind = kind
        self.left_minimum = level if kind == "left" else level + 1
        self.right_minimum = level if kind in ("right", "prefix") else level + 1


class Operators:
    KINDS = ("left", "right", "none", "prefix")

    def __init__(self):
        self.prefix = {}
        self.binary = {}
        self._kind_of_level = {}

    def define(self, sign, level, kind):
        known_kind = self._kind_of_level.get(level, kind)
        if known_kind != kind:
            raise CommandError(f"level {level} is {known_kind}")
        table = self.prefix if kind == "prefix" else self.binary
        if sign in table:
            raise CommandError(f"operator {sign} is there already")
        self._kind_of_level[level] = kind
        table[sign] = Operator(sign, level, kind)

    def _operator_of(self, term):
        if len(term.args) == 2:
            return self.binary.get(term.symbol)
        if len(term.args) == 1:
            return self.prefix.get(term.symbol)
        return None

    def format(self, term, minimum=1):
        """The text of a term, in parentheses if its level is below minimum."""
        operator = self._operator_of(term)
        if operator is None:
            if not term.args:
                return term.symbol
            return f"{term.symbol}({', '.join(map(self.format, term.args))})"
        if operator.kind == "prefix":
            arg = self.format(term.args[0], operator.right_minimum)
            space = " " if arg[0] in SIGN_CHARACTERS else ""
            text = operator.sign + space + arg
        else:
            left = self.format(term.args[0], operator.left_minimum)
            right = self.format(term.args[1], operator.right_minimum)
            text = f"{left} {operator.sign} {right}"
        return f"({text})" if operator.level < minimum else text


# ---------------------------------------------------------- calculating


def _divide(a, b):
    return a // b if b else None


def _remainder(a, b):
    return a % b if b else None


CALCULATIONS = {
    "$add": lambda a, b: a + b,
    "$sub": lambda a, b: a - b,
    "$mul": lambda a, b: a * b,
    "$div": _divide,
    "$mod": _remainder,
    "$lt": lambda a, b: "true" if a < b else "false",
    "$eq": lambda a, b: "true" if a == b else "false",
}


def calculate(term):
    """The result of a calculating symbol, or None if it does not fit."""
    calculation = CALCULATIONS.get(term.symbol)
    if calculation is None or len(term.args) != 2:
        return None
    left, right = term.args
    if not (left.is_number and right.is_number):
        return None
    result = calculation(int(left.symbol), int(right.symbol))
    if result is None:
        return None
    if isinstance(result, int) and not 0 <= result <= MAX_NUMBER:
        return None
    return Term(str(result))


# ---------------------------------------------------------------- rules


class Test:
    """A condition of a rule: "A less B", "A not B", "A is number|name"."""

    def __init__(self, left, relation, right):
        self.left = left
        self.relation = relation
        self.right = right  # a Term, or the word after "is"

    def __str__(self):
        right = self.right.symbol if self.relation != "is" else self.right
        return f"{self.left.symbol} {self.relation} {right}"

    def terms(self):
        return (self.left,) if self.relation == "is" else (self.left, self.right)

    def holds(self, bindings):
        left = substitute(self.left, bindings)
        if self.relation == "is":
            return left.is_number if self.right == "number" else left.is_plain_name
        right = substitute(self.right, bindings)
        if self.relation == "not":
            return left != right
        return (left.is_number and right.is_number
                and int(left.symbol) < int(right.symbol))


class Rule:
    def __init__(self, label, left, right, tests):
        self.label = label
        self.left = left
        self.right = right
        self.tests = tests

    def check(self):
        if self.left.is_variable:
            raise CommandError("left side is a variable")
        known = variables_of(self.left)
        tested = [term for test in self.tests for term in test.terms()]
        for name in variables_of(self.right, *tested):
            if name not in known:
                raise CommandError(f"variable {name} is not on the left side")

    def apply(self, term):
        """The replacement for the whole term, or None if the rule does not fit."""
        bindings = {}
        if not match(self.left, term, bindings):
            return None
        for test in self.tests:
            if not test.holds(bindings):
                return None
        return substitute(self.right, bindings)

    def format(self, operators):
        text = (f"{self.label}: {operators.format(self.left)} {ARROW} "
                f"{operators.format(self.right)}")
        if self.tests:
            text += f" {WHEN} " + ", ".join(map(str, self.tests))
        return text


# -------------------------------------------------------------- reading


class Token:
    __slots__ = ("kind", "text", "column")

    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


TOKEN = re.compile(
    r"(?P<variable>[A-Z][A-Za-z0-9_]*)"
    r"|(?P<name>[a-z][A-Za-z0-9_]*)"
    r"|(?P<number>[0-9]+)"
    r"|(?P<calculation>\$(?:add|sub|mul|div|mod|lt|eq)(?![A-Za-z0-9_]))"
    r"|(?P<sign>[-+*/<>=&|^~!?@%]+)"
    r"|(?P<single>[(),:])")


def tokenize(line, start):
    """Cut the line from index `start` on; the last token has the kind "end"."""
    tokens = []
    end = len(line.rstrip(" "))
    position = start
    while position < end:
        if line[position] == " ":
            position += 1
            continue
        found = TOKEN.match(line, position)
        if found is None:
            raise CommandError(f"column {position + 1}: "
                               f"unexpected character {line[position]}")
        kind = found.lastgroup
        text = found.group()
        if kind == "number" and int(text) > MAX_NUMBER:
            raise CommandError(f"column {position + 1}: number too large")
        if text == WHEN:
            kind = "keyword"
        tokens.append(Token(kind, text, position + 1))
        position = found.end()
    tokens.append(Token("end", "end of line", end + 1))
    return tokens


class Reader:
    """Reads terms and rules from one line by recursive descent."""

    def __init__(self, operators, line, start=0):
        self._operators = operators
        self._tokens = tokenize(line, start)
        self._index = 0

    @property
    def _token(self):
        return self._tokens[self._index]

    def _fail(self):
        token = self._token
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def _take(self):
        token = self._token
        self._index += 1
        return token

    def _accept(self, text):
        if self._token.kind != "end" and self._token.text == text:
            self._index += 1
            return True
        return False

    def _expect(self, text):
        if not self._accept(text):
            self._fail()

    def _expect_kind(self, *kinds):
        if self._token.kind not in kinds:
            self._fail()
        return self._take()

    def read_terms(self, count):
        """Exactly `count` terms with commas between them."""
        terms = [self._term()]
        while len(terms) < count:
            self._expect(",")
            terms.append(self._term())
        self._expect_kind("end")
        return terms

    def read_rule(self):
        label = self._expect_kind("name").text
        self._expect(":")
        left = self._term()
        self._expect(ARROW)
        right = self._term()
        tests = []
        if self._accept(WHEN):
            tests.append(self._test())
            while self._accept(","):
                tests.append(self._test())
        self._expect_kind("end")
        return Rule(label, left, right, tests)

    def _test(self):
        left = self._simple()
        if self._token.text not in ("less", "not", "is"):
            self._fail()
        relation = self._take().text
        if relation != "is":
            return Test(left, relation, self._simple())
        if self._token.text not in ("number", "name"):
            self._fail()
        return Test(left, relation, self._take().text)

    def _simple(self):
        return self._atom(self._expect_kind("variable", "number"))

    @staticmethod
    def _atom(token):
        if token.kind == "number":
            return Term(str(int(token.text)))
        return Term(token.text)

    def _term(self, minimum=1):
        """A term of at least the level `minimum`, as long as possible.

        An operator that is too weak for this term is left to the caller, who
        may have a place for it.
        """
        left, level = self._operand(minimum)
        while self._token.kind == "sign":
            operator = self._operators.binary.get(self._token.text)
            if operator is None or operator.level < minimum:
                break
            if level < operator.left_minimum:
                self._fail()
            self._take()
            right = self._term(operator.right_minimum)
            left = Term(operator.sign, (left, right))
            level = operator.level
        return left

    def _operand(self, minimum):
        """A term that does not begin with another term, and its level."""
        token = self._token
        if token.kind == "sign":
            operator = self._operators.prefix.get(token.text)
            if operator is None or operator.level < minimum:
                self._fail()
            self._take()
            arg = self._term(operator.right_minimum)
            return Term(operator.sign, (arg,)), operator.level
        if self._accept("("):
            inner = self._term()
            self._expect(")")
            return inner, ATOM_LEVEL
        self._expect_kind("variable", "number", "name", "calculation")
        if token.kind in ("variable", "number") or not self._accept("("):
            return self._atom(token), ATOM_LEVEL
        args = [self._term()]
        while self._accept(","):
            args.append(self._term())
        self._expect(")")
        return Term(token.text, tuple(args)), ATOM_LEVEL


# ------------------------------------------------------------ rewriting


class Step:
    """What a step did: `source` is the index of a rule or a calculation."""

    __slots__ = ("source", "path", "term")

    def __init__(self, source, path, term):
        self.source = source
        self.path = path
        self.term = term


class Reduction:
    """The end of a row of steps; `outcome` is one of the constants."""

    DONE = "done"
    LIMIT = "limit"
    TOO_BIG = "too big"

    def __init__(self, outcome, steps, term):
        self.outcome = outcome
        self.steps = steps
        self.term = term


class Rewriter:
    """The rules in use, as a fixed list of (full name, rule)."""

    def __init__(self, named_rules=()):
        self.named_rules = list(named_rules)
        self.used = Counter()
        self._by_symbol = {}
        for index, (_, rule) in enumerate(self.named_rules):
            key = (rule.left.symbol, len(rule.left.args))
            self._by_symbol.setdefault(key, []).append((index, rule))

    def name_of(self, source):
        return source if source in CALCULATIONS else self.named_rules[source][0]

    def usage(self):
        """(name, steps) for all that was used, in the order of the list."""
        sources = list(range(len(self.named_rules))) + list(CALCULATIONS)
        return [(self.name_of(source), self.used[source])
                for source in sources if self.used[source]]

    def _replacements(self, term):
        """(source, result) for all that fits at the top of the term."""
        result = calculate(term)
        if result is not None:
            yield term.symbol, result
        for index, rule in self._by_symbol.get((term.symbol, len(term.args)), ()):
            result = rule.apply(term)
            if result is not None:
                yield index, result

    def _step_at_top(self, term):
        for source, result in self._replacements(term):
            return Step(source, (), result)
        return None

    def next_step(self, term, outermost):
        """The next step in the order of the strategy, or None."""
        if term.normal_for is self:
            return None
        if outermost:
            step = self._step_at_top(term)
            if step is not None:
                return step
        for index, arg in enumerate(term.args):
            step = self.next_step(arg, outermost)
            if step is not None:
                step.path = (index,) + step.path
                step.term = term.with_arg(index, step.term)
                return step
        if not outermost:
            step = self._step_at_top(term)
            if step is not None:
                return step
        term.normal_for = self
        return None

    def reduce(self, term, outermost, limit, on_step=None):
        """Do steps; `on_step` is called with the number and the Step."""
        count = 0
        while True:
            step = self.next_step(term, outermost)
            if step is None:
                return Reduction(Reduction.DONE, count, term)
            if count == limit:
                return Reduction(Reduction.LIMIT, count, term)
            count += 1
            term = step.term
            if on_step is not None:
                on_step(count, step)
            if term.is_too_big:
                return Reduction(Reduction.TOO_BIG, count, term)

    def count_step(self, _number, step):
        """To be used as `on_step` by reductions that count for usage."""
        self.used[step.source] += 1

    def _successors(self, term, known):
        """(all results of one step that are not too big, is a step possible)"""
        if term in known:
            return known[term]
        possible = False
        results = {}
        for _, result in self._replacements(term):
            possible = True
            if not result.is_too_big:
                results[result] = True
        for index, arg in enumerate(term.args):
            arg_results, arg_possible = self._successors(arg, known)
            possible = possible or arg_possible
            for arg_result in arg_results:
                result = term.with_arg(index, arg_result)
                if not result.is_too_big:
                    results[result] = True
        known[term] = (list(results), possible)
        return known[term]

    def explore(self, term, max_steps):
        """(number of terms, [(steps, final term)]), or None if too many."""
        known = {}
        distances = {term: 0}
        finals = []
        queue = [term]
        for current in queue:  # the queue grows meanwhile
            distance = distances[current]
            successors, possible = self._successors(current, known)
            if not possible:
                finals.append((distance, current))
            if distance == max_steps:
                continue
            for successor in successors:
                if successor not in distances:
                    distances[successor] = distance + 1
                    queue.append(successor)
                    if len(queue) > MAX_EXPLORED:
                        return None
        return len(queue), finals


# ------------------------------------------------------------- overlaps


class Overlap:
    def __init__(self, first_name, second_name, path, term, results):
        self.first_name = first_name
        self.second_name = second_name
        self.path = path
        self.term = term
        self.results = results


def _with_own_variables(rule, mark):
    """Both sides of a rule, with names that no other rule can have."""
    renaming = {name: Term(name + mark) for name in variables_of(rule.left)}
    return substitute(rule.left, renaming), substitute(rule.right, renaming)


def find_overlaps(named_rules):
    plain = [(name, rule) for name, rule in named_rules if not rule.tests]
    firsts = [(name, *_with_own_variables(rule, "'1")) for name, rule in plain]
    seconds = [(name, *_with_own_variables(rule, "'2")) for name, rule in plain]
    for position, (first_name, first_left, first_right) in enumerate(firsts):
        for path, part in places_of(first_left):
            if part.is_variable:
                continue
            candidates = seconds if path else seconds[position + 1:]
            for second_name, second_left, second_right in candidates:
                bindings = unify(part, second_left)
                if bindings is None:
                    continue
                term = substitute(first_left, bindings)
                results = (
                    substitute(first_right, bindings),
                    replace_at(term, path, substitute(second_right, bindings)))
                renaming = {name: Term(f"V{number}") for number, name
                            in enumerate(variables_of(term), 1)}
                yield Overlap(first_name, second_name, path,
                              substitute(term, renaming),
                              [substitute(r, renaming) for r in results])


# ------------------------------------------------------------- commands


def name_field(text):
    return text if NAME.fullmatch(text) else None


def sign_field(text):
    return text if SIGN.fullmatch(text) else None


def number_field(low, high):
    def parse(text):
        if NUMBER.fullmatch(text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def word_field(*words):
    return lambda text: text if text in words else None


class Command:
    """How to read a command.

    After the fixed `fields` there may be `terms` terms, or any number of
    further fields of the form `more`, but at least one.
    """

    def __init__(self, run, *fields, terms=0, more=None, block=False):
        self.run = run
        self.fields = fields
        self.terms = terms
        self.more = more
        self.block = block


class Interpreter:
    def __init__(self, text):
        self._lines = [
            (number, line) for number, line in enumerate(text.split("\n"), 1)
            if line.strip() and not line.lstrip().startswith("#")]
        self._position = 0
        self._output = []
        self._operators = Operators()
        self._rule_lists = {}
        self._rewriter = Rewriter()
        self._outermost = False
        self._limit = 1000
        name = name_field
        self._commands = {
            "operator": Command(self._operator, sign_field, number_field(1, 9),
                                word_field(*Operators.KINDS)),
            "rules": Command(self._rules, name, block=True),
            "list": Command(self._list, name),
            "use": Command(self._use, more=name),
            "strategy": Command(self._strategy,
                                word_field("innermost", "outermost")),
            "limit": Command(self._set_limit, number_field(1, 100_000)),
            "reduce": Command(self._reduce, terms=1),
            "trace": Command(self._trace, number_field(1, 100), terms=1),
            "equal": Command(self._equal, terms=2),
            "explore": Command(self._explore, number_field(1, 20), terms=1),
            "match": Command(self._match, terms=2),
            "unify": Command(self._unify, terms=2),
            "tree": Command(self._tree, terms=1),
            "overlaps": Command(self._overlaps),
            "usage": Command(self._usage),
        }

    def run(self):
        while self._position < len(self._lines):
            number, line = self._lines[self._position]
            self._position += 1
            try:
                self._execute(line)
            except CommandError as error:
                self._print_error(number, error)
        return self._output

    def _print(self, text):
        self._output.append(text)

    def _print_error(self, number, error):
        self._print(f"line {number}: {error}")

    def _execute(self, line):
        words = list(re.finditer(r"[^ ]+", line))
        command = self._commands.get(words[0].group())
        if command is None:
            raise CommandError(f"unknown command {words[0].group()}")
        extra = []
        if command.block:
            block, has_end = self._take_block()
            extra.append(block)
        values = self._read_fields(command, words[1:])
        if command.block and not has_end:
            raise CommandError(f"{words[0].group()} without end")
        if command.terms:
            start = words[1 + len(command.fields)].start()
            reader = Reader(self._operators, line, start)
            extra.extend(reader.read_terms(command.terms))
        command.run(*values, *extra)

    @staticmethod
    def _read_fields(command, words):
        fixed = len(command.fields)
        if command.terms or command.more:
            count_is_right = len(words) > fixed
        else:
            count_is_right = len(words) == fixed
        if not count_is_right:
            raise CommandError("wrong number of fields")
        forms = list(command.fields)
        if command.more:
            forms += [command.more] * (len(words) - fixed)
        values = []
        for form, word in zip(forms, words):
            value = form(word.group())
            if value is None:
                raise CommandError(f"bad field {word.group()}")
            values.append(value)
        return values

    def _take_block(self):
        """The lines up to "end", and whether there is an "end"."""
        block = []
        while self._position < len(self._lines):
            number, line = self._lines[self._position]
            self._position += 1
            if line.strip() == "end":
                return block, True
            block.append((number, line))
        return block, False

    def _format(self, term):
        return self._operators.format(term)

    def _print_bindings(self, names, bindings):
        lines = [f"{name} = {self._format(bindings[name])}"
                 for name in names if name in bindings]
        self._output.extend(lines or ["same"])

    def _operator(self, sign, level, kind):
        self._operators.define(sign, level, kind)

    def _rules(self, name, block):
        rules = {}
        failed = False
        for number, line in block:
            try:
                rule = Reader(self._operators, line).read_rule()
                rule.check()
                if rule.label in rules:
                    raise CommandError(f"rule {rule.label} is there already")
                rules[rule.label] = rule
            except CommandError as error:
                self._print_error(number, error)
                failed = True
        if not failed:
            self._rule_lists[name] = list(rules.values())
            self._print(f"{name}: {len(rules)} rules")

    def _rules_named(self, name):
        if name not in self._rule_lists:
            raise CommandError(f"no rules {name}")
        return self._rule_lists[name]

    def _list(self, name):
        rules = self._rules_named(name)
        for rule in rules:
            self._print(rule.format(self._operators))
        if not rules:
            self._print("no rules here")

    def _use(self, *names):
        self._rewriter = Rewriter(
            (f"{name}.{rule.label}", rule)
            for name in names for rule in self._rules_named(name))

    def _strategy(self, word):
        self._outermost = word == "outermost"

    def _set_limit(self, limit):
        self._limit = limit

    def _print_reduction(self, reduction):
        steps = f"{reduction.steps} steps"
        if reduction.outcome == Reduction.TOO_BIG:
            self._print(f"too big after {steps}")
            return
        if reduction.outcome == Reduction.LIMIT:
            steps = f"limit after {steps}"
        self._print(f"{steps}: {self._format(reduction.term)}")

    def _reduce(self, term):
        self._print_reduction(self._rewriter.reduce(
            term, self._outermost, self._limit, self._rewriter.count_step))

    def _trace(self, limit, term):
        def show(number, step):
            self._rewriter.count_step(number, step)
            self._print(f"{number}. {self._rewriter.name_of(step.source)} "
                        f"at {format_place(step.path)}: {self._format(step.term)}")

        self._print_reduction(
            self._rewriter.reduce(term, self._outermost, limit, show))

    def _reduce_both(self, terms, on_step=None):
        """Both reductions, or None if one of them is not finished."""
        reductions = [
            self._rewriter.reduce(term, self._outermost, self._limit, on_step)
            for term in terms]
        if any(r.outcome != Reduction.DONE for r in reductions):
            return None
        return reductions

    def _equal(self, first, second):
        reductions = self._reduce_both((first, second),
                                       self._rewriter.count_step)
        if reductions is None:
            self._print("not finished")
            return
        one, two = reductions
        steps = f"after {one.steps} and {two.steps} steps"
        if one.term == two.term:
            self._print(f"equal {steps}: {self._format(one.term)}")
        else:
            self._print(f"different {steps}: {self._format(one.term)}"
                        f" / {self._format(two.term)}")

    def _explore(self, max_steps, term):
        explored = self._rewriter.explore(term, max_steps)
        if explored is None:
            self._print(f"more than {MAX_EXPLORED} terms")
            return
        count, finals = explored
        self._print(f"{count} terms, {len(finals)} final")
        for steps, text in sorted((steps, self._format(final))
                                  for steps, final in finals):
            self._print(f"{steps} steps: {text}")

    def _match(self, pattern, term):
        bindings = {}
        if match(pattern, term, bindings):
            self._print_bindings(variables_of(pattern), bindings)
        else:
            self._print("no match")

    def _unify(self, first, second):
        bindings = unify(first, second)
        if bindings is None:
            self._print("no unifier")
        else:
            self._print_bindings(variables_of(first, second), bindings)

    def _tree(self, term):
        for path, part in places_of(term):
            self._print("  " * len(path) + part.symbol)
        self._print(f"size {term.size}, depth {term.depth}")

    def _overlaps(self):
        count = 0
        not_joined = 0
        for overlap in find_overlaps(self._rewriter.named_rules):
            count += 1
            self._print(f"{overlap.first_name} and {overlap.second_name} at "
                        f"{format_place(overlap.path)}: "
                        f"{self._format(overlap.term)}")
            reductions = self._reduce_both(overlap.results)
            if reductions is None:
                not_joined += 1
                self._print("  not finished")
                continue
            one, two = (self._format(r.term) for r in reductions)
            if reductions[0].term == reductions[1].term:
                self._print(f"  joined: {one}")
            else:
                not_joined += 1
                self._print(f"  open: {one} / {two}")
        self._print(f"{count} overlaps, {not_joined} not joined")

    def _usage(self):
        lines = [f"{name}: {steps} steps"
                 for name, steps in self._rewriter.usage()]
        self._output.extend(lines or ["nothing used"])


def main():
    sys.setrecursionlimit(20_000)
    output = Interpreter(sys.stdin.read()).run()
    sys.stdout.write("".join(line + "\n" for line in output))


if __name__ == "__main__":
    main()
