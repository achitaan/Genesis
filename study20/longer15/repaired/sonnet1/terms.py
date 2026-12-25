#!/usr/bin/env python3
"""Term rewriting tool: reads commands from stdin and prints the results."""

import re
import sys

MAX_NUMBER = 999999999999
MAX_DEPTH = 100
MAX_PARTS = 1000
MAX_EXPLORED = 2000
CALC_SYMBOLS = ("$add", "$sub", "$mul", "$div", "$mod", "$lt", "$eq")
SIGN_CHARS = r"[+\-*/<>=&|^~!?@%]"
TOKEN_RE = re.compile(
    r"(?P<word>[A-Za-z][A-Za-z0-9_]*)|(?P<num>[0-9]+)"
    r"|(?P<calc>\$[A-Za-z0-9_]*)|(?P<sign>" + SIGN_CHARS + r"+)|(?P<punct>[(),:])")
NAME_RE = re.compile(r"[a-z][A-Za-z0-9_]*")


class CommandError(Exception):
    """An error message for the line of the command being processed."""


# ----------------------------------------------------------------- terms

class Term:
    """An immutable term: a variable, a number or a symbol with arguments."""

    __slots__ = ("kind", "head", "args", "size", "depth", "key_hash", "normal")

    def __init__(self, kind, head, args=()):
        self.kind = kind
        self.head = head
        self.args = args
        size, depth = 1, 0
        for arg in args:
            size += arg.size
            if arg.depth > depth:
                depth = arg.depth
        self.size = size
        self.depth = depth + 1
        self.key_hash = hash((kind, head, tuple(a.key_hash for a in args)))
        self.normal = None  # rule set for which no step is possible inside

    def __hash__(self):
        return self.key_hash

    def __eq__(self, other):
        if self is other:
            return True
        return (self.key_hash == other.key_hash and self.kind == other.kind
                and self.head == other.head and self.args == other.args)

    def too_big(self):
        return self.depth > MAX_DEPTH or self.size > MAX_PARTS

    def with_arg(self, index, arg):
        args = self.args[:index] + (arg,) + self.args[index + 1:]
        return Term(self.kind, self.head, args)


def substitute(term, bindings, memo=None):
    """Replace the variables of term that are bound."""
    if term.kind == "var":
        return bindings.get(term.head, term)
    if not term.args:
        return term
    if memo is None:
        memo = {}
    result = memo.get(id(term))
    if result is None:
        args = tuple(substitute(a, bindings, memo) for a in term.args)
        same = all(x is y for x, y in zip(args, term.args))
        result = term if same else Term(term.kind, term.head, args)
        memo[id(term)] = result
    return result


def match(pattern, term, bindings):
    """Extend bindings so that pattern becomes term; report success."""
    if pattern.kind == "var":
        bound = bindings.get(pattern.head)
        if bound is None:
            bindings[pattern.head] = term
            return True
        return bound == term
    if (pattern.kind != term.kind or pattern.head != term.head
            or len(pattern.args) != len(term.args)):
        return False
    return all(match(p, t, bindings) for p, t in zip(pattern.args, term.args))


def variables(term, found=None):
    """Names of the variables of term in order of first occurrence."""
    if found is None:
        found = {}
    seen = set()

    def walk(node):
        if node.kind == "var":
            found.setdefault(node.head, None)
        elif node.args and id(node) not in seen:
            seen.add(id(node))
            for arg in node.args:
                walk(arg)

    walk(term)
    return found


def unify(first, second):
    """Return the replacements which make both terms the same, or None."""
    subst = {}

    def bind(name, value):
        if name in variables(value):
            return False
        single = {name: value}
        for key in subst:
            subst[key] = substitute(subst[key], single)
        subst[name] = value
        return True

    def solve(a, b):
        a = substitute(a, subst)
        b = substitute(b, subst)
        if a == b:
            return True
        if a.kind == "var":
            return bind(a.head, b)
        if b.kind == "var":
            return bind(b.head, a)
        if a.kind != "sym" or b.kind != "sym" or a.head != b.head \
                or len(a.args) != len(b.args):
            return False
        return all(solve(x, y) for x, y in zip(a.args, b.args))

    return subst if solve(first, second) else None


def positions(term, path=()):
    """All places of a term, every term before its arguments."""
    yield path, term
    for index, arg in enumerate(term.args):
        yield from positions(arg, path + (index,))


def replace_at(term, path, new):
    if not path:
        return new
    return term.with_arg(path[0], replace_at(term.args[path[0]], path[1:], new))


def place_name(path):
    return ".".join(str(i + 1) for i in path) if path else "top"


# ----------------------------------------------------------------- operators

class Operators:
    def __init__(self):
        self.prefix = {}  # sign -> level
        self.infix = {}   # sign -> (level, kind)
        self.kinds = {}   # level -> kind

    def define(self, sign, level, kind):
        if self.kinds.get(level, kind) != kind:
            raise CommandError("level %d is %s" % (level, self.kinds[level]))
        table = self.prefix if kind == "prefix" else self.infix
        if sign in table:
            raise CommandError("operator %s is there already" % sign)
        table[sign] = level if kind == "prefix" else (level, kind)
        self.kinds[level] = kind

    def level_of(self, term):
        if term.kind == "sym":
            if len(term.args) == 1 and term.head in self.prefix:
                return self.prefix[term.head]
            if len(term.args) == 2 and term.head in self.infix:
                return self.infix[term.head][0]
        return 10

    def format(self, term):
        if term.kind != "sym":
            return str(term.head)
        args = term.args
        if len(args) == 1 and term.head in self.prefix:
            text = self._wrap(args[0], self.level_of(args[0]) < self.prefix[term.head])
            gap = " " if re.match(SIGN_CHARS, text) else ""
            return term.head + gap + text
        if len(args) == 2 and term.head in self.infix:
            level, kind = self.infix[term.head]
            sides = []
            for arg, side in zip(args, ("left", "right")):
                inner = self.level_of(arg)
                fits = inner > level or (inner == level and kind == side)
                sides.append(self._wrap(arg, not fits))
            return "%s %s %s" % (sides[0], term.head, sides[1])
        if not args:
            return term.head
        return "%s(%s)" % (term.head, ", ".join(self.format(a) for a in args))

    def _wrap(self, term, parens):
        text = self.format(term)
        return "(%s)" % text if parens else text


# ----------------------------------------------------------------- reading

class Token:
    __slots__ = ("kind", "text", "column")

    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


def tokenize(line, start):
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        found = TOKEN_RE.match(line, pos)
        if not found or (found.lastgroup == "calc"
                         and found.group() not in CALC_SYMBOLS):
            raise CommandError("column %d: unexpected character %s"
                               % (pos + 1, line[pos]))
        kind = found.lastgroup
        if kind == "num":
            digits = found.group().lstrip("0")
            if len(digits) > 12:
                raise CommandError("column %d: number too large" % (pos + 1))
        tokens.append(Token(kind, found.group(), pos + 1))
        pos = found.end()
    tokens.append(Token("end", "", len(line.rstrip(" ")) + 1))
    return tokens


class Parser:
    """Operator precedence parser which stops at the first impossible token."""

    def __init__(self, line, start, operators):
        self.tokens = tokenize(line, start)
        self.index = 0
        self.ops = operators

    @property
    def token(self):
        return self.tokens[self.index]

    def fail(self):
        token = self.token
        what = "end of line" if token.kind == "end" else token.text
        raise CommandError("column %d: unexpected %s" % (token.column, what))

    def advance(self):
        token = self.token
        self.index += 1
        return token

    def accept(self, text):
        if self.token.kind != "end" and self.token.text == text:
            self.index += 1
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def end(self):
        if self.token.kind != "end":
            self.fail()

    def name(self):
        token = self.token
        if token.kind != "word" or not is_name(token.text):
            self.fail()
        return self.advance().text

    def term(self, minimum=1):
        """Read a term whose level is at least minimum."""
        left, level = self.operand(minimum)
        while self.token.kind == "sign" and self.token.text in self.ops.infix:
            sign = self.token.text
            op_level, kind = self.ops.infix[sign]
            left_fits = level > op_level or (level == op_level and kind == "left")
            if op_level < minimum or not left_fits:
                break
            self.advance()
            right = self.term(op_level if kind == "right" else op_level + 1)
            left, level = Term("sym", sign, (left, right)), op_level
        return left

    def operand(self, minimum):
        token = self.token
        if token.kind == "num":
            self.advance()
            return Term("num", int(token.text)), 10
        if token.kind == "word" and token.text[0].isupper():
            self.advance()
            return Term("var", token.text), 10
        if token.kind == "calc" or (token.kind == "word" and is_name(token.text)):
            self.advance()
            args = []
            if self.accept("("):
                args.append(self.term())
                while self.accept(","):
                    args.append(self.term())
                self.expect(")")
            return Term("sym", token.text, tuple(args)), 10
        if token.text == "(":
            self.advance()
            inner = self.term()
            self.expect(")")
            return inner, 10
        if token.kind == "sign":
            level = self.ops.prefix.get(token.text)
            if level is not None and level >= minimum:
                self.advance()
                return Term("sym", token.text, (self.term(level),)), level
        self.fail()


def is_name(word):
    return NAME_RE.fullmatch(word) is not None and word != "when"


# ----------------------------------------------------------------- rules

class Rule:
    def __init__(self, label, left, right, tests):
        self.label = label
        self.left = left
        self.right = right
        self.tests = tests  # list of (word, first operand, second operand)

    def holds(self, bindings):
        for word, first, second in self.tests:
            a = substitute(first, bindings)
            if word == "less":
                b = substitute(second, bindings)
                ok = a.kind == b.kind == "num" and a.head < b.head
            elif word == "not":
                ok = a != substitute(second, bindings)
            elif word == "number":
                ok = a.kind == "num"
            else:
                ok = a.kind == "sym" and not a.args and is_name(a.head)
            if not ok:
                return False
        return True

    def apply(self, term):
        bindings = {}
        if match(self.left, term, bindings) and self.holds(bindings):
            return substitute(self.right, bindings)
        return None

    def format(self, ops):
        text = "%s: %s -> %s" % (self.label, ops.format(self.left),
                                 ops.format(self.right))
        if self.tests:
            parts = []
            for word, first, second in self.tests:
                if second is None:
                    parts.append("%s is %s" % (first.head, word))
                else:
                    parts.append("%s %s %s" % (first.head, word, second.head))
            text += " when " + ", ".join(parts)
        return text


def read_test_operand(parser):
    token = parser.token
    if token.kind == "num":
        parser.advance()
        return Term("num", int(token.text))
    if token.kind == "word" and token.text[0].isupper():
        parser.advance()
        return Term("var", token.text)
    parser.fail()


def read_test(parser):
    first = read_test_operand(parser)
    if parser.accept("is"):
        for word in ("number", "name"):
            if parser.accept(word):
                return (word, first, None)
        parser.fail()
    for word in ("less", "not"):
        if parser.accept(word):
            return (word, first, read_test_operand(parser))
    parser.fail()


def read_rule(line, ops):
    parser = Parser(line, 0, ops)
    label = parser.name()
    parser.expect(":")
    left = parser.term()
    parser.expect("->")
    right = parser.term()
    tests = []
    if parser.accept("when"):
        tests.append(read_test(parser))
        while parser.accept(","):
            tests.append(read_test(parser))
    parser.end()
    if left.kind == "var":
        raise CommandError("left side is a variable")
    known = variables(left)
    used = variables(right)
    for _, first, second in tests:
        for operand in (first, second):
            if operand is not None:
                variables(operand, used)
    for name in used:
        if name not in known:
            raise CommandError("variable %s is not on the left side" % name)
    return Rule(label, left, right, tests)


def calculate(term):
    """The result of a calculating symbol at the root, or None."""
    if (term.kind != "sym" or term.head not in CALC_SYMBOLS
            or len(term.args) != 2):
        return None
    first, second = term.args
    if first.kind != "num" or second.kind != "num":
        return None
    a, b, op = first.head, second.head, term.head
    if op in ("$lt", "$eq"):
        truth = a < b if op == "$lt" else a == b
        return Term("sym", "true" if truth else "false")
    if op in ("$div", "$mod") and b == 0:
        return None
    if op == "$add":
        value = a + b
    elif op == "$sub":
        value = a - b
    elif op == "$mul":
        value = a * b
    elif op == "$div":
        value = a // b
    else:
        value = a % b
    return Term("num", value) if 0 <= value <= MAX_NUMBER else None


class RuleSet:
    """The rules in use. A new object is made by every use command."""

    def __init__(self, rules=()):
        self.rules = list(rules)  # (full name, rule)
        self.by_head = {}
        for index, (_, rule) in enumerate(self.rules):
            self.by_head.setdefault(self._key(rule.left), []).append(index)

    @staticmethod
    def _key(term):
        return (term.kind, term.head, len(term.args))

    def results_at_root(self, term):
        """(used, result) for everything that fits, in order of preference."""
        result = calculate(term)
        if result is not None:
            yield term.head, result
        for index in self.by_head.get(self._key(term), ()):
            result = self.rules[index][1].apply(term)
            if result is not None:
                yield index, result

    def name_of(self, used):
        return used if isinstance(used, str) else self.rules[used][0]

    def find_step(self, term, outermost):
        """(path, used, replacement) of the next step, or None."""
        if term.normal is self:
            return None
        if outermost:
            for used, result in self.results_at_root(term):
                return (), used, result
        for index, arg in enumerate(term.args):
            found = self.find_step(arg, outermost)
            if found:
                return (index,) + found[0], found[1], found[2]
        if not outermost:
            for used, result in self.results_at_root(term):
                return (), used, result
        term.normal = self
        return None

    def successors(self, term):
        """All terms which one step can make from term."""
        if term.normal is self:
            return
        any_step = False
        for _, result in self.results_at_root(term):
            any_step = True
            yield result
        for index, arg in enumerate(term.args):
            for new in self.successors(arg):
                any_step = True
                yield term.with_arg(index, new)
        if not any_step:
            term.normal = self


class Reduction:
    def __init__(self, term, steps, status):
        self.term = term
        self.steps = steps
        self.status = status  # "done", "limit" or "big"


# ----------------------------------------------------------------- program

class Session:
    def __init__(self):
        self.ops = Operators()
        self.rule_lists = {}
        self.active = RuleSet()
        self.outermost = False
        self.limit = 1000
        self.counts = {}  # used -> number of steps
        self.output = []

    def say(self, text):
        self.output.append(text)

    def reduce(self, term, limit, count=True, trace=False):
        steps = 0
        while True:
            found = self.active.find_step(term, self.outermost)
            if found is None:
                return Reduction(term, steps, "done")
            if steps >= limit:
                return Reduction(term, steps, "limit")
            path, used, result = found
            term = replace_at(term, path, result)
            steps += 1
            if count:
                self.counts[used] = self.counts.get(used, 0) + 1
            if trace:
                self.say("%d. %s at %s: %s" % (steps, self.active.name_of(used),
                                               place_name(path), self.ops.format(term)))
            if term.too_big():
                return Reduction(term, steps, "big")

    def report(self, result):
        if result.status == "big":
            self.say("too big after %d steps" % result.steps)
        else:
            prefix = "limit after " if result.status == "limit" else ""
            self.say("%s%d steps: %s" % (prefix, result.steps,
                                         self.ops.format(result.term)))

    def read_terms(self, line, start, count):
        parser = Parser(line, start, self.ops)
        terms = [parser.term()]
        for _ in range(count - 1):
            parser.expect(",")
            terms.append(parser.term())
        parser.end()
        return terms

    # commands without a term

    def cmd_operator(self, sign, level, kind):
        self.ops.define(sign, level, kind)

    def cmd_rules(self, name, body):
        rules = []
        labels = set()
        failed = False
        for number, line in body:
            try:
                rule = read_rule(line, self.ops)
                if rule.label in labels:
                    raise CommandError("rule %s is there already" % rule.label)
            except CommandError as error:
                self.say("line %d: %s" % (number, error))
                failed = True
                continue
            labels.add(rule.label)
            rules.append(rule)
        if not failed:
            self.rule_lists[name] = rules
            self.say("%s: %d rules" % (name, len(rules)))

    def lookup(self, name):
        if name not in self.rule_lists:
            raise CommandError("no rules %s" % name)
        return self.rule_lists[name]

    def cmd_list(self, name):
        rules = self.lookup(name)
        for rule in rules:
            self.say(rule.format(self.ops))
        if not rules:
            self.say("no rules here")

    def cmd_use(self, *names):
        used = []
        for name in names:
            used.extend(("%s.%s" % (name, r.label), r) for r in self.lookup(name))
        self.active = RuleSet(used)
        self.counts = {}

    def cmd_strategy(self, word):
        self.outermost = word == "outermost"

    def cmd_limit(self, number):
        self.limit = number

    # commands with terms

    def cmd_reduce(self, term):
        self.report(self.reduce(term, self.limit))

    def cmd_trace(self, number, term):
        self.report(self.reduce(term, number, trace=True))

    def compare(self, first, second, count):
        return (self.reduce(first, self.limit, count),
                self.reduce(second, self.limit, count))

    def cmd_equal(self, first, second):
        a, b = self.compare(first, second, True)
        if a.status != "done" or b.status != "done":
            self.say("not finished")
        elif a.term == b.term:
            self.say("equal after %d and %d steps: %s"
                     % (a.steps, b.steps, self.ops.format(a.term)))
        else:
            self.say("different after %d and %d steps: %s / %s"
                     % (a.steps, b.steps, self.ops.format(a.term),
                        self.ops.format(b.term)))

    def cmd_explore(self, number, term):
        seen = {term}
        frontier = [term]
        finals = []
        for distance in range(number + 1):
            following = []
            for current in frontier:
                any_step = False
                for new in self.active.successors(current):
                    any_step = True
                    if distance == number:
                        break
                    if new.too_big() or new in seen:
                        continue
                    seen.add(new)
                    following.append(new)
                    if len(seen) > MAX_EXPLORED:
                        self.say("more than %d terms" % MAX_EXPLORED)
                        return
                if not any_step:
                    finals.append((distance, self.ops.format(current)))
            frontier = following
        self.say("%d terms, %d final" % (len(seen), len(finals)))
        for distance, text in sorted(finals):
            self.say("%d steps: %s" % (distance, text))

    def show_replacements(self, names, bindings):
        for name in names:
            self.say("%s = %s" % (name, self.ops.format(bindings[name])))
        if not names:
            self.say("same")

    def cmd_match(self, pattern, term):
        bindings = {}
        if match(pattern, term, bindings):
            self.show_replacements(list(variables(pattern)), bindings)
        else:
            self.say("no match")

    def cmd_unify(self, first, second):
        subst = unify(first, second)
        if subst is None:
            self.say("no unifier")
            return
        order = variables(second, variables(first))
        self.show_replacements([n for n in order if n in subst], subst)

    def cmd_tree(self, term):
        def walk(node, indent):
            self.say("  " * indent + str(node.head))
            for arg in node.args:
                walk(arg, indent + 1)

        walk(term, 0)
        self.say("size %d, depth %d" % (term.size, term.depth))

    def cmd_overlaps(self):
        rules = self.active.rules
        total = failed = 0
        for one, (one_name, first) in enumerate(rules):
            if first.tests:
                continue
            tag = {n: Term("var", n + "#1") for n in variables(first.left)}
            left = substitute(first.left, tag)
            right = substitute(first.right, tag)
            for path, part in positions(left):
                if part.kind == "var":
                    continue
                for two, (two_name, second) in enumerate(rules):
                    if second.tests or (not path and two <= one):
                        continue
                    other = {n: Term("var", n + "#2") for n in variables(second.left)}
                    subst = unify(part, substitute(second.left, other))
                    if subst is None:
                        continue
                    total += 1
                    overlap = substitute(left, subst)
                    by_first = substitute(right, subst)
                    second_right = substitute(substitute(second.right, other), subst)
                    by_second = replace_at(overlap, path, second_right)
                    names = {n: Term("var", "V%d" % (i + 1))
                             for i, n in enumerate(variables(overlap))}
                    self.say("%s and %s at %s: %s"
                             % (one_name, two_name, place_name(path),
                                self.ops.format(substitute(overlap, names))))
                    a, b = self.compare(substitute(by_first, names),
                                        substitute(by_second, names), False)
                    if a.status != "done" or b.status != "done":
                        self.say("  not finished")
                        failed += 1
                    elif a.term == b.term:
                        self.say("  joined: %s" % self.ops.format(a.term))
                    else:
                        self.say("  open: %s / %s" % (self.ops.format(a.term),
                                                      self.ops.format(b.term)))
                        failed += 1
        self.say("%d overlaps, %d not joined" % (total, failed))

    def cmd_usage(self):
        lines = ["%s: %d steps" % (self.active.name_of(used), self.counts[used])
                 for used in list(range(len(self.active.rules))) + list(CALC_SYMBOLS)
                 if self.counts.get(used)]
        for line in lines or ["nothing used"]:
            self.say(line)


# ----------------------------------------------------------------- commands

def matching(pattern, convert=str):
    regex = re.compile(pattern)

    def check(word):
        return convert(word) if regex.fullmatch(word) else None

    return check


def number_field(low, high):
    def check(word):
        if not re.fullmatch(r"[0-9]+", word):
            return None
        value = int(word)
        return value if low <= value <= high else None

    return check


def sign_field(word):
    if re.fullmatch(SIGN_CHARS + "{1,3}", word) and word != "->":
        return word
    return None


def name_field(word):
    return word if is_name(word) else None


# command -> (field checks, number of terms or None)
COMMANDS = {
    "operator": ((sign_field, number_field(1, 9),
                  matching("left|right|none|prefix")), None),
    "rules": ((name_field,), None),
    "list": ((name_field,), None),
    "use": ((name_field,), None),
    "strategy": ((matching("innermost|outermost"),), None),
    "limit": ((number_field(1, 100000),), None),
    "reduce": ((), 1),
    "trace": ((number_field(1, 100),), 1),
    "equal": ((), 2),
    "explore": ((number_field(1, 20),), 1),
    "match": ((), 2),
    "unify": ((), 2),
    "tree": ((), 1),
    "overlaps": ((), None),
    "usage": ((), None),
}
BLOCK_COMMANDS = {"rules"}


def execute(session, line, body, closed):
    words = list(re.finditer(r"[^ ]+", line))
    command = words[0].group()
    if command not in COMMANDS:
        raise CommandError("unknown command %s" % command)
    checks, terms = COMMANDS[command]
    fields = [w.group() for w in words[1:]]
    if command == "use":
        if not fields:
            raise CommandError("wrong number of fields")
        checks = checks * len(fields)
    elif terms is None:
        if len(fields) != len(checks):
            raise CommandError("wrong number of fields")
    elif len(fields) <= len(checks):
        raise CommandError("wrong number of fields")
    values = []
    for field, check in zip(fields, checks):
        value = check(field)
        if value is None:
            raise CommandError("bad field %s" % field)
        values.append(value)
    if command in BLOCK_COMMANDS:
        if not closed:
            raise CommandError("%s without end" % command)
        values.append(body)
    if terms is not None:
        values.extend(session.read_terms(line, words[len(checks)].end(), terms))
    getattr(session, "cmd_" + command)(*values)


def is_ignored(line):
    text = line.strip(" ")
    return not text or text.startswith("#")


def run(text):
    session = Session()
    lines = text.split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if is_ignored(line):
            continue
        number = index
        body, closed = [], False
        if line.split()[0] in BLOCK_COMMANDS:
            while index < len(lines):
                inner = lines[index]
                index += 1
                if inner.strip(" ") == "end":
                    closed = True
                    break
                if not is_ignored(inner):
                    body.append((index, inner))
        try:
            execute(session, line, body, closed)
        except CommandError as error:
            session.say("line %d: %s" % (number, error))
    return "".join(out + "\n" for out in session.output)


def main():
    sys.setrecursionlimit(20000)
    sys.stdout.write(run(sys.stdin.read()))


if __name__ == "__main__":
    main()
