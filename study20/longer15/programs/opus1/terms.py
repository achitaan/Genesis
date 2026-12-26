"""Rewrite terms with rules until no rule fits any more.

Reads commands from standard input and prints their results.  The parts are:

  Term               immutable terms
  Operators          the operators defined so far; they decide how terms print
  tokenize, Parser   reading terms and rules
  match, unify       comparing terms that contain variables
  System             the rules in use: single steps, reducing, exploring
  Session            the commands
"""

import re
import sys
from collections import namedtuple

MAX_NUMBER = 999_999_999_999
MAX_DEPTH = 100
MAX_SIZE = 1000
MAX_EXPLORED = 2000
DEFAULT_LIMIT = 1000

SIGN_CHARACTERS = "+-*/<>=&|^~!?@%"
ARROW = "->"
NAME_FORM = re.compile(r"[a-z][A-Za-z0-9_]*")
SIGN_FORM = re.compile(r"[+\-*/<>=&|^~!?@%]{1,3}")
NUMBER_FORM = re.compile(r"[0-9]+")


class CommandError(Exception):
    """An error to be reported for a line of the input."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


# ---------------------------------------------------------------- terms

class Term:
    """A number, a variable, or a symbol with its arguments.

    The head is an int for a number and a str otherwise; only the names of
    variables begin with a capital letter.
    """

    __slots__ = ("head", "args", "size", "depth", "ground", "normal_in", "_hash")

    def __init__(self, head, args=()):
        self.head = head
        self.args = args
        self.normal_in = None  # the System in which no step is possible here
        self._hash = None
        if args:
            size = 1
            depth = 0
            ground = True
            for arg in args:
                size += arg.size
                if arg.depth > depth:
                    depth = arg.depth
                if not arg.ground:
                    ground = False
            self.size = size
            self.depth = depth + 1
            self.ground = ground
        else:
            self.size = 1
            self.depth = 1
            self.ground = not self.is_variable

    @property
    def is_number(self):
        return type(self.head) is int

    @property
    def is_variable(self):
        return type(self.head) is str and "A" <= self.head[0] <= "Z"

    @property
    def is_plain_name(self):
        """Is this a NAME without arguments?"""
        return (type(self.head) is str and not self.args
                and "a" <= self.head[0] <= "z")

    @property
    def is_too_big(self):
        return self.size > MAX_SIZE or self.depth > MAX_DEPTH

    def __eq__(self, other):
        if self is other:
            return True
        return (self.head == other.head and self.size == other.size
                and self.args == other.args)

    def __hash__(self):
        if self._hash is None:
            self._hash = hash((self.head, self.args))
        return self._hash

    def with_arg(self, index, arg):
        args = self.args
        return Term(self.head, args[:index] + (arg,) + args[index + 1:])

    def places(self):
        """Yield (path, part) for every place, a term before its arguments."""
        stack = [((), self)]
        while stack:
            path, part = stack.pop()
            yield path, part
            for index in range(len(part.args) - 1, -1, -1):
                stack.append((path + (index,), part.args[index]))

    def replace_at(self, path, part):
        if not path:
            return part
        index = path[0]
        return self.with_arg(index, self.args[index].replace_at(path[1:], part))

    def variables(self):
        """The names of the variables, in the order of their first occurrence."""
        return list(dict.fromkeys(
            part.head for _, part in self.places() if part.is_variable))


def substitute(term, bindings):
    """Replace the variables that have a binding."""
    if term.ground:
        return term
    if not term.args:
        return bindings.get(term.head, term)
    return Term(term.head, tuple([substitute(arg, bindings) for arg in term.args]))


def match(pattern, term, bindings):
    """Extend the bindings so that the pattern becomes the term, if possible."""
    if pattern.is_variable:
        known = bindings.setdefault(pattern.head, term)
        return known is term or known == term
    if pattern.head != term.head or len(pattern.args) != len(term.args):
        return False
    for pattern_arg, term_arg in zip(pattern.args, term.args):
        if not match(pattern_arg, term_arg, bindings):
            return False
    return True


def unify(first, second):
    """The replacements that make both terms the same, or None."""
    bindings = {}
    pairs = [(first, second)]
    while pairs:
        first, second = pairs.pop()
        first = substitute(first, bindings)
        second = substitute(second, bindings)
        if first == second:
            continue
        if first.is_variable or second.is_variable:
            if first.is_variable:
                name, value = first.head, second
            else:
                name, value = second.head, first
            if name in value.variables():
                return None
            replacement = {name: value}
            for other, old in bindings.items():
                bindings[other] = substitute(old, replacement)
            bindings[name] = value
        elif first.head == second.head and len(first.args) == len(second.args):
            pairs.extend(reversed(list(zip(first.args, second.args))))
        else:
            return None
    return bindings


# ---------------------------------------------------------------- operators

Operator = namedtuple("Operator", "sign level kind")

ATOM_LEVEL = 10


class Operators:
    """The operators that are defined, and the printing of terms with them."""

    KINDS = ("left", "right", "none", "prefix")

    def __init__(self):
        self.prefix = {}
        self.infix = {}
        self._kind_of_level = {}

    def define(self, sign, level, kind):
        known_kind = self._kind_of_level.get(level, kind)
        if known_kind != kind:
            raise CommandError(f"level {level} is {known_kind}")
        table = self.prefix if kind == "prefix" else self.infix
        if sign in table:
            raise CommandError(f"operator {sign} is there already")
        table[sign] = Operator(sign, level, kind)
        self._kind_of_level[level] = kind

    @staticmethod
    def argument_levels(operator):
        """The lowest levels allowed for the left and the right argument."""
        level = operator.level
        return (level if operator.kind == "left" else level + 1,
                level if operator.kind in ("right", "prefix") else level + 1)

    def _operator_of(self, term):
        if len(term.args) == 2:
            return self.infix.get(term.head)
        if len(term.args) == 1:
            return self.prefix.get(term.head)
        return None

    def format(self, term, lowest_level=0):
        if not term.args:
            return str(term.head)
        operator = self._operator_of(term)
        if operator is None:
            args = ", ".join([self.format(arg) for arg in term.args])
            return f"{term.head}({args})"
        left_level, right_level = self.argument_levels(operator)
        last = self.format(term.args[-1], right_level)
        if operator.kind == "prefix":
            space = " " if last[0] in SIGN_CHARACTERS else ""
            text = operator.sign + space + last
        else:
            text = f"{self.format(term.args[0], left_level)} {operator.sign} {last}"
        return f"({text})" if operator.level < lowest_level else text


# ---------------------------------------------------------------- calculating

def _in_range(value):
    return Term(value) if 0 <= value <= MAX_NUMBER else None


def _truth(value):
    return Term("true" if value else "false")


# Every function gives the result as a term, or None if it is not allowed.
CALCULATIONS = {
    "$add": lambda a, b: _in_range(a + b),
    "$sub": lambda a, b: _in_range(a - b),
    "$mul": lambda a, b: _in_range(a * b),
    "$div": lambda a, b: _in_range(a // b) if b else None,
    "$mod": lambda a, b: _in_range(a % b) if b else None,
    "$lt": lambda a, b: _truth(a < b),
    "$eq": lambda a, b: _truth(a == b),
}


# ---------------------------------------------------------------- rules

class Test(namedtuple("Test", "relation left right")):
    """A condition of a rule.

    The relation is "less" or "not" between two terms, or "is", where the
    right side is the word "number" or "name".
    """

    def terms(self):
        return (self.left,) if self.relation == "is" else (self.left, self.right)

    def holds(self, bindings):
        left = substitute(self.left, bindings)
        if self.relation == "is":
            return left.is_number if self.right == "number" else left.is_plain_name
        right = substitute(self.right, bindings)
        if self.relation == "not":
            return left != right
        return left.is_number and right.is_number and left.head < right.head

    def __str__(self):
        right = self.right if self.relation == "is" else self.right.head
        return f"{self.left.head} {self.relation} {right}"


class Rule(namedtuple("Rule", "label left right tests")):

    def apply(self, term):
        """The term after a step with this rule at its top, or None."""
        bindings = {}
        if not match(self.left, term, bindings):
            return None
        for test in self.tests:
            if not test.holds(bindings):
                return None
        return substitute(self.right, bindings)

    def format(self, operators):
        text = (f"{self.label}: {operators.format(self.left)}"
                f" {ARROW} {operators.format(self.right)}")
        if self.tests:
            text += " when " + ", ".join(map(str, self.tests))
        return text


# ---------------------------------------------------------------- reading

Token = namedtuple("Token", "kind text column")

TOKEN_FORM = re.compile(r"""
    (?P<word>   [A-Za-z][A-Za-z0-9_]* )
  | (?P<number> [0-9]+ )
  | (?P<calc>   \$[A-Za-z][A-Za-z0-9_]* )
  | (?P<sign>   [+\-*/<>=&|^~!?@%]+ )
  | (?P<mark>   [(),:] )
""", re.VERBOSE)


def tokenize(line, start=0):
    """Cut the line into tokens, beginning at the index start."""
    end = len(line.rstrip(" "))
    tokens = []
    position = start
    while position < end:
        if line[position] == " ":
            position += 1
            continue
        column = position + 1
        found = TOKEN_FORM.match(line, position, end)
        if found is None or (found.lastgroup == "calc"
                             and found.group() not in CALCULATIONS):
            raise CommandError(
                f"column {column}: unexpected character {line[position]}")
        kind, text = found.lastgroup, found.group()
        if kind == "number" and int(text) > MAX_NUMBER:
            raise CommandError(f"column {column}: number too large")
        tokens.append(Token(kind, text, column))
        position = found.end()
    tokens.append(Token("end", "end of line", end + 1))
    return tokens


class Parser:
    """Reads terms and rules; stops at the first token that cannot be right."""

    def __init__(self, operators, line, start=0):
        self._operators = operators
        self._tokens = tokenize(line, start)
        self._index = 0

    @property
    def _token(self):
        return self._tokens[self._index]

    def _advance(self):
        token = self._token
        self._index += 1
        return token

    def _unexpected(self):
        token = self._token
        return CommandError(f"column {token.column}: unexpected {token.text}")

    def _at(self, kind, *texts):
        return self._token.kind == kind and self._token.text in texts

    def _expect(self, kind, *texts):
        if not self._at(kind, *texts):
            raise self._unexpected()
        return self._advance().text

    def _accept(self, kind, text):
        if self._at(kind, text):
            self._advance()
            return True
        return False

    def _expect_end(self):
        if self._token.kind != "end":
            raise self._unexpected()

    def terms(self, count):
        """Read as many terms, separated by commas, up to the end of the line."""
        terms = [self._term()]
        while len(terms) < count:
            self._expect("mark", ",")
            terms.append(self._term())
        self._expect_end()
        return terms

    def rule(self):
        token = self._token
        if (token.kind != "word" or token.text == "when"
                or not NAME_FORM.fullmatch(token.text)):
            raise self._unexpected()
        label = self._advance().text
        self._expect("mark", ":")
        left = self._term()
        self._expect("sign", ARROW)
        right = self._term()
        tests = []
        if self._accept("word", "when"):
            tests.append(self._test())
            while self._accept("mark", ","):
                tests.append(self._test())
        self._expect_end()
        return Rule(label, left, right, tuple(tests))

    def _test(self):
        left = self._test_operand()
        relation = self._expect("word", "less", "not", "is")
        if relation == "is":
            right = self._expect("word", "number", "name")
        else:
            right = self._test_operand()
        return Test(relation, left, right)

    def _test_operand(self):
        token = self._token
        if token.kind == "number":
            return Term(int(self._advance().text))
        if token.kind == "word" and token.text[0].isupper():
            return Term(self._advance().text)
        raise self._unexpected()

    def _term(self, lowest_level=0):
        """Read the longest term that has at least this level."""
        term, level = self._operand(lowest_level)
        while self._token.kind == "sign":
            operator = self._operators.infix.get(self._token.text)
            if operator is None or operator.level < lowest_level:
                break
            left_level, right_level = self._operators.argument_levels(operator)
            if level < left_level:
                break
            self._advance()
            right = self._term(right_level)
            term, level = Term(operator.sign, (term, right)), operator.level
        return term

    def _operand(self, lowest_level):
        """Read a term up to its first infix operator; gives it and its level."""
        token = self._token
        if token.kind == "sign":
            operator = self._operators.prefix.get(token.text)
            if operator is None or operator.level < lowest_level:
                raise self._unexpected()
            self._advance()
            return Term(token.text, (self._term(operator.level),)), operator.level
        if self._accept("mark", "("):
            term = self._term()
            self._expect("mark", ")")
            return term, ATOM_LEVEL
        if token.kind == "number":
            self._advance()
            return Term(int(token.text)), ATOM_LEVEL
        if token.kind not in ("word", "calc") or token.text == "when":
            raise self._unexpected()
        self._advance()
        args = []
        if not token.text[0].isupper() and self._accept("mark", "("):
            args.append(self._term())
            while self._accept("mark", ","):
                args.append(self._term())
            self._expect("mark", ")")
        return Term(token.text, tuple(args)), ATOM_LEVEL


# ---------------------------------------------------------------- rewriting

UsedRule = namedtuple("UsedRule", "name rule")

Overlap = namedtuple("Overlap", "one two path term first second")

# How reducing ended: the status is one of the three below.
Outcome = namedtuple("Outcome", "status steps term")
FINISHED = "finished"
LIMIT = "limit"
TOO_BIG = "too big"


def format_place(path):
    return ".".join(str(index + 1) for index in path) or "top"


class _Frame:
    """A term that is left open while one of its arguments is worked on."""

    __slots__ = ("term", "index", "outside", "top_candidate")

    def __init__(self, term, index, outside, top_candidate):
        self.term = term
        self.index = index
        # How deep the whole term is, not counting the argument worked on.
        self.outside = outside
        # Number of the outermost frame at which a rule might fit, or None.
        self.top_candidate = top_candidate

    def close(self, arg):
        if arg is self.term.args[self.index]:
            return self.term
        return self.term.with_arg(self.index, arg)


class System:
    """The rules in use, with counts of the steps done by them."""

    def __init__(self, used_rules=()):
        self.rules = list(used_rules)
        self._by_head = {}
        for number, used in enumerate(self.rules):
            left = used.rule.left
            key = left.head, len(left.args)
            self._by_head.setdefault(key, []).append((number, used.rule))
        # Steps are identified by the number of the rule, or the symbol.
        self.counts = dict.fromkeys([*range(len(self.rules)), *CALCULATIONS], 0)

    def step_name(self, step):
        return step if isinstance(step, str) else self.rules[step].name

    def _is_candidate(self, term):
        """May something fit at the top of this term, seeing only its symbol?"""
        return ((term.head, len(term.args)) in self._by_head
                or (len(term.args) == 2 and term.head in CALCULATIONS))

    def _steps_at_top(self, term):
        """Yield (step, result) for everything that fits at the top."""
        args = term.args
        if len(args) == 2 and term.head in CALCULATIONS:
            if args[0].is_number and args[1].is_number:
                result = CALCULATIONS[term.head](args[0].head, args[1].head)
                if result is not None:
                    yield term.head, result
        for number, rule in self._by_head.get((term.head, len(args)), ()):
            result = rule.apply(term)
            if result is not None:
                yield number, result

    def _first_step_at_top(self, term):
        return next(self._steps_at_top(term), None)

    def _first_open_arg(self, term):
        """The index of the first argument not known to be finished, or None."""
        for index, arg in enumerate(term.args):
            if arg.normal_in is not self:
                return index
        return None

    def _open_frame(self, frames, term, index):
        level = len(frames) + 1
        outside = frames[-1].outside if frames else 0
        for other, arg in enumerate(term.args):
            if other != index and level + arg.depth > outside:
                outside = level + arg.depth
        top_candidate = frames[-1].top_candidate if frames else None
        if top_candidate is None and self._is_candidate(term):
            top_candidate = len(frames)
        return _Frame(term, index, outside, top_candidate)

    def reduce(self, term, limit, outermost, *, count=True, on_step=None):
        """Do steps until none is possible or the limit is reached.

        on_step(number, step, path, whole term) is called after every step.

        The search keeps a focus, with frames for the terms around it, and
        moves on from where the last step was done.  Parts in which no step
        is possible are marked, so that they are never searched again.
        """
        frames = []
        focus = term
        size = term.size
        steps = 0
        returning = False  # came back to the focus from one of its arguments

        def whole():
            result = focus
            for frame in reversed(frames):
                result = frame.close(result)
            return result

        while True:
            found = None
            if focus.normal_in is not self:
                if outermost and not returning:
                    found = self._first_step_at_top(focus)
                if found is None:
                    index = self._first_open_arg(focus)
                    if index is not None:
                        frames.append(self._open_frame(frames, focus, index))
                        focus = focus.args[index]
                        returning = False
                        continue
                    if not outermost:
                        found = self._first_step_at_top(focus)
            if found is None:
                focus.normal_in = self
                if not frames:
                    return Outcome(FINISHED, steps, focus)
                focus = frames.pop().close(focus)
                returning = True
                continue

            if steps == limit:
                return Outcome(LIMIT, steps, whole())
            step, result = found
            steps += 1
            if count:
                self.counts[step] += 1
            size += result.size - focus.size
            focus = result
            returning = False
            if on_step:
                path = [frame.index for frame in frames]
                on_step(steps, step, path, whole())
            depth = len(frames) + focus.depth
            if frames:
                depth = max(depth, frames[-1].outside)
            if size > MAX_SIZE or depth > MAX_DEPTH:
                return Outcome(TOO_BIG, steps, None)
            if outermost and frames and frames[-1].top_candidate is not None:
                # The step may have made a rule fit further out.
                top = frames[-1].top_candidate
                while len(frames) > top:
                    focus = frames.pop().close(focus)

    def _successors(self, term, known):
        """All results of one step at any place; known keeps earlier answers."""
        results = known.get(term)
        if results is None:
            results = [result for _, result in self._steps_at_top(term)]
            for index, arg in enumerate(term.args):
                results += [term.with_arg(index, result)
                            for result in self._successors(arg, known)]
            known[term] = results
        return results

    def explore(self, term, max_steps):
        """All terms within max_steps steps, and the final ones.

        Gives (number of terms, [(steps, term), ...]), or None if there are
        too many terms.
        """
        seen = {term}
        final = []
        known = {}
        newest = [term]
        for steps in range(max_steps + 1):
            reached = []
            for current in newest:
                successors = self._successors(current, known)
                if not successors:
                    final.append((steps, current))
                if steps == max_steps:
                    continue
                for result in successors:
                    if result not in seen and not result.is_too_big:
                        seen.add(result)
                        reached.append(result)
                        if len(seen) > MAX_EXPLORED:
                            return None
            newest = reached
        return len(seen), final

    def overlaps(self):
        """Yield an Overlap for all terms on which two rules collide."""
        plain = [(number, used) for number, used in enumerate(self.rules)
                 if not used.rule.tests]
        for one_number, one in plain:
            for path, part in one.rule.left.places():
                if part.is_variable:
                    continue
                for two_number, two in plain:
                    if path or two_number > one_number:
                        overlap = self._overlap(one, two, path, part)
                        if overlap:
                            yield overlap

    @staticmethod
    def _overlap(one, two, path, part):
        # "'" cannot be in the name of a variable, so this keeps them apart.
        apart = {name: Term(name + "'") for name in two.rule.left.variables()}
        bindings = unify(part, substitute(two.rule.left, apart))
        if bindings is None:
            return None
        term = substitute(one.rule.left, bindings)
        first = substitute(one.rule.right, bindings)
        second = term.replace_at(
            path, substitute(substitute(two.rule.right, apart), bindings))
        names = {name: Term(f"V{number}")
                 for number, name in enumerate(term.variables(), 1)}
        return Overlap(one, two, path, substitute(term, names),
                       substitute(first, names), substitute(second, names))


# ---------------------------------------------------------------- commands

def number_field(lowest, highest):
    def read(text):
        if NUMBER_FORM.fullmatch(text) and lowest <= int(text) <= highest:
            return int(text)
        raise ValueError
    return read


def word_field(*words):
    def read(text):
        if text in words:
            return text
        raise ValueError
    return read


def name_field(text):
    if NAME_FORM.fullmatch(text) and text != "when":
        return text
    raise ValueError


def sign_field(text):
    if SIGN_FORM.fullmatch(text) and text != ARROW:
        return text
    raise ValueError


class Command:
    """The form of a command: its fields, and what follows them.

    rest is None, "names" for one or more NAMEs, or the number of TERMs.
    """

    def __init__(self, action, *fields, rest=None, is_block=False):
        self.action = action
        self.fields = fields
        self.rest = rest
        self.is_block = is_block

    def read_fields(self, words):
        fits = (len(words) == len(self.fields) if self.rest is None
                else len(words) > len(self.fields))
        if not fits:
            raise CommandError("wrong number of fields")
        readers = list(self.fields)
        if self.rest == "names":
            readers += [name_field] * (len(words) - len(readers))
        values = []
        for reader, word in zip(readers, words):
            try:
                values.append(reader(word))
            except ValueError:
                raise CommandError(f"bad field {word}") from None
        return values


class Session:
    """Carries out the commands and collects the output."""

    def __init__(self, text):
        self._lines = [(number, line)
                       for number, line in enumerate(text.split("\n"), 1)
                       if line.strip() and not line.lstrip().startswith("#")]
        self._next = 0
        self.output = []
        self._operators = Operators()
        self._rule_sets = {}
        self._system = System()
        self._outermost = False
        self._limit = DEFAULT_LIMIT
        self._commands = {
            "operator": Command(self._operator, sign_field, number_field(1, 9),
                                word_field(*Operators.KINDS)),
            "rules": Command(self._rules, name_field, is_block=True),
            "list": Command(self._list, name_field),
            "use": Command(self._use, rest="names"),
            "strategy": Command(self._strategy, word_field("innermost", "outermost")),
            "limit": Command(self._set_limit, number_field(1, 100_000)),
            "reduce": Command(self._reduce, rest=1),
            "trace": Command(self._trace, number_field(1, 100), rest=1),
            "equal": Command(self._equal, rest=2),
            "explore": Command(self._explore, number_field(1, 20), rest=1),
            "match": Command(self._match, rest=2),
            "unify": Command(self._unify, rest=2),
            "tree": Command(self._tree, rest=1),
            "overlaps": Command(self._overlaps),
            "usage": Command(self._usage),
        }

    def run(self):
        while self._next < len(self._lines):
            number, line = self._lines[self._next]
            self._next += 1
            try:
                self._execute(line)
            except CommandError as error:
                self._report(error, number)

    def _print(self, text):
        self.output.append(text)

    def _report(self, error, number):
        self._print(f"line {number}: {error}")

    def _format(self, term):
        return self._operators.format(term)

    def _execute(self, line):
        words = line.split()
        command = self._commands.get(words[0])
        if command is None:
            raise CommandError(f"unknown command {words[0]}")
        block = self._take_block() if command.is_block else None
        values = command.read_fields(words[1:])
        if command.is_block:
            if block is None:
                raise CommandError(f"{words[0]} without end")
            values.append(block)
        elif isinstance(command.rest, int):
            start = [word.end() for word in re.finditer("[^ ]+", line)][len(values)]
            values += Parser(self._operators, line, start).terms(command.rest)
        command.action(*values)

    def _take_block(self):
        """The lines up to the next end, or None if there is no end."""
        first = self._next
        for index in range(first, len(self._lines)):
            if self._lines[index][1].split() == ["end"]:
                self._next = index + 1
                return self._lines[first:index]
        self._next = len(self._lines)
        return None

    # The actions of the commands.

    def _operator(self, sign, level, kind):
        self._operators.define(sign, level, kind)

    def _rules(self, name, block):
        rules = {}
        failed = False
        for number, line in block:
            try:
                rule = self._read_rule(line)
                if rule.label in rules:
                    raise CommandError(f"rule {rule.label} is there already")
                rules[rule.label] = rule
            except CommandError as error:
                self._report(error, number)
                failed = True
        if not failed:
            self._rule_sets[name] = list(rules.values())
            self._print(f"{name}: {len(rules)} rules")

    def _read_rule(self, line):
        rule = Parser(self._operators, line).rule()
        if rule.left.is_variable:
            raise CommandError("left side is a variable")
        known = set(rule.left.variables())
        for term in [rule.right, *(t for test in rule.tests for t in test.terms())]:
            for name in term.variables():
                if name not in known:
                    raise CommandError(f"variable {name} is not on the left side")
        return rule

    def _rule_set(self, name):
        if name not in self._rule_sets:
            raise CommandError(f"no rules {name}")
        return self._rule_sets[name]

    def _list(self, name):
        rules = self._rule_set(name)
        for rule in rules:
            self._print(rule.format(self._operators))
        if not rules:
            self._print("no rules here")

    def _use(self, *names):
        self._system = System([UsedRule(f"{name}.{rule.label}", rule)
                               for name in names for rule in self._rule_set(name)])

    def _strategy(self, word):
        self._outermost = word == "outermost"

    def _set_limit(self, limit):
        self._limit = limit

    def _reduce(self, term):
        self._print_outcome(self._system.reduce(term, self._limit, self._outermost))

    def _trace(self, limit, term):
        def print_step(number, step, path, whole):
            self._print(f"{number}. {self._system.step_name(step)}"
                        f" at {format_place(path)}: {self._format(whole)}")

        self._print_outcome(self._system.reduce(
            term, limit, self._outermost, on_step=print_step))

    def _print_outcome(self, outcome):
        if outcome.status == TOO_BIG:
            self._print(f"too big after {outcome.steps} steps")
            return
        start = "limit after " if outcome.status == LIMIT else ""
        self._print(f"{start}{outcome.steps} steps: {self._format(outcome.term)}")

    def _reduce_both(self, first, second, count):
        """Both outcomes, or None if one of them is not finished."""
        outcomes = [self._system.reduce(term, self._limit, self._outermost, count=count)
                    for term in (first, second)]
        if any(outcome.status != FINISHED for outcome in outcomes):
            return None
        return outcomes

    def _equal(self, first, second):
        outcomes = self._reduce_both(first, second, count=True)
        if outcomes is None:
            self._print("not finished")
            return
        a, b = outcomes
        steps = f"after {a.steps} and {b.steps} steps: {self._format(a.term)}"
        if a.term == b.term:
            self._print(f"equal {steps}")
        else:
            self._print(f"different {steps} / {self._format(b.term)}")

    def _explore(self, max_steps, term):
        result = self._system.explore(term, max_steps)
        if result is None:
            self._print(f"more than {MAX_EXPLORED} terms")
            return
        count, final = result
        self._print(f"{count} terms, {len(final)} final")
        for steps, text in sorted((steps, self._format(t)) for steps, t in final):
            self._print(f"{steps} steps: {text}")

    def _match(self, pattern, term):
        bindings = {}
        if match(pattern, term, bindings):
            self._print_bindings(pattern.variables(), bindings)
        else:
            self._print("no match")

    def _unify(self, first, second):
        bindings = unify(first, second)
        if bindings is None:
            self._print("no unifier")
            return
        names = dict.fromkeys(first.variables() + second.variables())
        self._print_bindings([name for name in names if name in bindings], bindings)

    def _print_bindings(self, names, bindings):
        for name in names:
            self._print(f"{name} = {self._format(bindings[name])}")
        if not names:
            self._print("same")

    def _tree(self, term):
        for path, part in term.places():
            self._print("  " * len(path) + str(part.head))
        self._print(f"size {term.size}, depth {term.depth}")

    def _overlaps(self):
        count = not_joined = 0
        for overlap in self._system.overlaps():
            count += 1
            self._print(f"{overlap.one.name} and {overlap.two.name}"
                        f" at {format_place(overlap.path)}: {self._format(overlap.term)}")
            outcomes = self._reduce_both(overlap.first, overlap.second, count=False)
            if outcomes and outcomes[0].term == outcomes[1].term:
                self._print(f"  joined: {self._format(outcomes[0].term)}")
                continue
            not_joined += 1
            if outcomes:
                first, second = (self._format(outcome.term) for outcome in outcomes)
                self._print(f"  open: {first} / {second}")
            else:
                self._print("  not finished")
        self._print(f"{count} overlaps, {not_joined} not joined")

    def _usage(self):
        used = [(step, count) for step, count in self._system.counts.items() if count]
        for step, count in used:
            self._print(f"{self._system.step_name(step)}: {count} steps")
        if not used:
            self._print("nothing used")


def main():
    # Terms are handled recursively, and unifying can nest them deeply.
    sys.setrecursionlimit(20_000)
    session = Session(sys.stdin.read())
    session.run()
    if session.output:
        print("\n".join(session.output))


if __name__ == "__main__":
    main()
