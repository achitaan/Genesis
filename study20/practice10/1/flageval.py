"""Feature flag evaluator.

Input lines:

    segment NAME = CONDITION
    flag NAME [KIND] variants A,B,... default A     (KIND: release, ops, test)
      off                                 always serve the default
      requires FLAG is VARIANT            otherwise serve the default
      when CONDITION serve VARIANT
      split ATTRIBUTE A:WEIGHT B:WEIGHT   deterministic bucketing
    user NAME KEY=VALUE ...
    set USER KEY=VALUE ...                change attributes of a user
    eval FLAG USER                        show the variant and the reason
    table                                 all flags for all users
    spread FLAG ATTRIBUTE COUNT           simulate COUNT ids through a flag
    lint                                  report suspicious definitions

Indented lines belong to the flag above them.  Rules run from top to bottom
and the first that applies decides.  Conditions combine comparisons with
and, or, not and parentheses:

    country in (nl, de) and (age >= 18 or not plan = free)
    email endswith "@corp.example"      segment(beta)      has company
"""

import hashlib
import operator
import re
import sys
from collections import Counter, namedtuple
from functools import partial

TOKEN = re.compile(
    r"""\s*(?:(?P<string>"[^"]*")
          |(?P<symbol><=|>=|!=|[=<>(),])
          |(?P<word>[\w.@+-]+))""",
    re.VERBOSE,
)
KEYWORDS = {"and", "or", "not", "in", "has", "segment", "startswith", "endswith", "contains"}
KINDS = ("release", "ops", "test")
BUCKETS = 10_000

Token = namedtuple("Token", "kind text")
Decision = namedtuple("Decision", "variant reason")
Rule = namedtuple("Rule", "line describe decide targets")


class FlagError(Exception):
    pass


# --- conditions -----------------------------------------------------------
#
# A condition compiles to a function of (attributes, segments).  Comparisons
# with an attribute the user lacks are false rather than an error, and a number
# never equals or orders against text.


def tokenize(text):
    tokens = []
    position = 0
    text = text.rstrip()
    while position < len(text):
        match = TOKEN.match(text, position)
        if match is None:
            raise FlagError(f"unexpected character '{text[position:].strip()[0]}'")
        kind = match.lastgroup
        value = match[kind]
        if kind == "string":
            value = value[1:-1]
        elif kind == "word" and value in KEYWORDS:
            kind = "keyword"
        tokens.append(Token(kind, value))
        position = match.end()
    return tokens


def coerce(value):
    """Turn numeric text into a number so that 9 < 18 compares as expected."""
    try:
        return float(value)
    except ValueError:
        return value


def compare(test, name, expected, attributes, _segments):
    if name not in attributes:
        return False
    left, right = coerce(attributes[name]), coerce(expected)
    if type(left) is not type(right):
        return test is operator.ne
    return test(left, right)


def text_test(method, name, expected, attributes, _segments):
    return name in attributes and method(attributes[name], expected)


def member_test(name, choices, attributes, _segments):
    return attributes.get(name) in choices


def has_test(name, attributes, _segments):
    return name in attributes


def segment_test(name, attributes, segments):
    return segments[name](attributes, segments)


def negate(inner, attributes, segments):
    return not inner(attributes, segments)


def combine(quantifier, parts, attributes, segments):
    return quantifier(part(attributes, segments) for part in parts)


COMPARISONS = {
    "=": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}
TEXT_METHODS = {
    "startswith": str.startswith,
    "endswith": str.endswith,
    "contains": operator.contains,
}


class ConditionParser:
    """Recursive descent parser: or < and < not < primary."""

    def __init__(self, text, segments):
        self.tokens = tokenize(text)
        self.segments = segments
        self.position = 0

    def parse(self):
        condition = self.parse_or()
        if self.position < len(self.tokens):
            raise FlagError(f"unexpected '{self.tokens[self.position].text}' in condition")
        return condition

    def accept(self, *texts):
        if self.position < len(self.tokens):
            token = self.tokens[self.position]
            if token.kind in ("symbol", "keyword") and token.text in texts:
                self.position += 1
                return token.text
        return None

    def expect(self, text):
        if not self.accept(text):
            raise FlagError(f"expected '{text}' in condition")

    def value(self, what):
        if self.position == len(self.tokens):
            raise FlagError(f"condition ends where {what} was expected")
        token = self.tokens[self.position]
        if token.kind not in ("word", "string"):
            raise FlagError(f"expected {what}, got '{token.text}'")
        self.position += 1
        return token.text

    def parse_or(self):
        return self.parse_chain("or", any, self.parse_and)

    def parse_and(self):
        return self.parse_chain("and", all, self.parse_not)

    def parse_chain(self, word, quantifier, parse_part):
        parts = [parse_part()]
        while self.accept(word):
            parts.append(parse_part())
        return parts[0] if len(parts) == 1 else partial(combine, quantifier, parts)

    def parse_not(self):
        if self.accept("not"):
            return partial(negate, self.parse_not())
        return self.parse_primary()

    def parse_primary(self):
        if self.accept("("):
            inner = self.parse_or()
            self.expect(")")
            return inner
        if self.accept("has"):
            return partial(has_test, self.value("an attribute"))
        if self.accept("segment"):
            self.expect("(")
            name = self.value("a segment name")
            self.expect(")")
            if name not in self.segments:
                raise FlagError(f"unknown segment '{name}'")
            return partial(segment_test, name)
        return self.parse_comparison()

    def parse_comparison(self):
        name = self.value("an attribute")
        if self.accept("in"):
            self.expect("(")
            choices = {self.value("a value")}
            while self.accept(","):
                choices.add(self.value("a value"))
            self.expect(")")
            return partial(member_test, name, choices)
        if symbol := self.accept(*COMPARISONS):
            return partial(compare, COMPARISONS[symbol], name, self.value("a value"))
        if word := self.accept(*TEXT_METHODS):
            return partial(text_test, TEXT_METHODS[word], name, self.value("a value"))
        raise FlagError(f"expected a comparison after '{name}'")


# --- flags ----------------------------------------------------------------


class Flag:
    def __init__(self, name, kind, variants, default):
        self.name = name
        self.kind = kind
        self.variants = variants
        self.default = default
        self.enabled = True
        self.rules = []

    def check_variant(self, variant):
        if variant not in self.variants:
            raise FlagError(f"flag {self.name} has no variant '{variant}'")
        return variant


def bucket(flag_name, identity):
    """Map an identity to a stable bucket that differs from flag to flag."""
    digest = hashlib.sha256(f"{flag_name}/{identity}".encode()).digest()
    return int.from_bytes(digest[:4]) % BUCKETS


class Evaluator:
    def __init__(self):
        self.segments = {}
        self.flags = {}
        self.users = {}
        self.current = None  # the flag that indented lines belong to

    # Evaluation

    def evaluate(self, flag, attributes):
        if not flag.enabled:
            return Decision(flag.default, "flag is off")
        for rule in flag.rules:
            decision = rule.decide(attributes)
            if decision is not None:
                return decision
        return Decision(flag.default, "no rule applied")

    def decide_requirement(self, needed, variant, flag, attributes):
        actual = self.evaluate(needed, attributes).variant
        if actual == variant:
            return None
        return Decision(flag.default, f"requires {needed.name} is {variant}, got {actual}")

    def decide_condition(self, condition, variant, reason, attributes):
        if condition(attributes, self.segments):
            return Decision(variant, reason)
        return None

    def decide_split(self, flag, attribute, weights, attributes):
        if attribute not in attributes:
            return None
        position = bucket(flag.name, attributes[attribute])
        threshold = 0
        for variant, weight in weights.items():
            threshold += weight * BUCKETS // 100
            if position < threshold:
                return Decision(variant, f"bucket {position} of split by {attribute}")
        return None

    # Definitions

    def add_segment(self, text):
        name, equals, condition = (part.strip() for part in text.partition("="))
        if not equals or not name.isidentifier():
            raise FlagError("expected: segment NAME = CONDITION")
        if name in self.segments:
            raise FlagError(f"segment '{name}' already exists")
        self.segments[name] = ConditionParser(condition, self.segments).parse()

    def add_flag(self, text):
        match = re.fullmatch(r"(\S+)(?: (\w+))? variants (\S+) default (\S+)", text)
        if match is None:
            raise FlagError("expected: flag NAME [KIND] variants A,B default A")
        name, kind, variants, default = match.groups(default="release")
        if kind not in KINDS:
            raise FlagError(f"unknown flag kind '{kind}'")
        if name in self.flags:
            raise FlagError(f"flag '{name}' already exists")
        flag = Flag(name, kind, variants.split(","), default)
        if len(set(flag.variants)) != len(flag.variants) or not all(flag.variants):
            raise FlagError(f"flag {name} has empty or repeated variants")
        flag.check_variant(default)
        self.flags[name] = self.current = flag

    def add_detail(self, number, text):
        flag = self.current
        if flag is None:
            raise FlagError("rule does not belong to a flag")
        keyword, _, rest = text.partition(" ")
        if text == "off":
            flag.enabled = False
        elif keyword == "requires":
            flag.rules.append(self.parse_requirement(number, flag, rest))
        elif keyword == "when":
            flag.rules.append(self.parse_when(number, flag, rest))
        elif keyword == "split":
            flag.rules.append(self.parse_split(number, flag, rest))
        else:
            raise FlagError(f"unknown rule '{keyword}'")

    def parse_requirement(self, number, flag, text):
        name, separator, variant = text.partition(" is ")
        if not separator:
            raise FlagError("expected: requires FLAG is VARIANT")
        needed = self.find_flag(name)
        # Only earlier flags can be required, which rules out cycles.
        if needed is flag:
            raise FlagError(f"flag {name} cannot require itself")
        needed.check_variant(variant)
        decide = partial(self.decide_requirement, needed, variant, flag)
        return Rule(number, f"requires {text}", decide, {flag.default})

    def parse_when(self, number, flag, text):
        condition_text, separator, variant = text.rpartition(" serve ")
        if not separator:
            raise FlagError("expected: when CONDITION serve VARIANT")
        flag.check_variant(variant)
        condition = ConditionParser(condition_text, self.segments).parse()
        decide = partial(self.decide_condition, condition, variant, f"rule on line {number}")
        return Rule(number, f"when {condition_text}", decide, {variant})

    def parse_split(self, number, flag, text):
        attribute, *shares = text.split() or [""]
        weights = {}
        for share in shares:
            variant, _, weight = share.partition(":")
            if not weight.isdecimal():
                raise FlagError(f"bad weight in '{share}'")
            weights[flag.check_variant(variant)] = int(weight)
        if not weights or sum(weights.values()) > 100:
            raise FlagError("split needs weights that add up to at most 100")
        decide = partial(self.decide_split, flag, attribute, weights)
        targets = {variant for variant, weight in weights.items() if weight}
        return Rule(number, f"split {text}", decide, targets)

    def find_flag(self, name):
        if name not in self.flags:
            raise FlagError(f"unknown flag '{name}'")
        return self.flags[name]

    def add_user(self, text):
        name, *pairs = text.split() or [""]
        if not name or name in self.users:
            raise FlagError(f"user '{name}' is missing or already exists")
        self.users[name] = {"id": name} | parse_attributes(pairs)

    def change_user(self, text):
        name, *pairs = text.split() or [""]
        self.find_user(name).update(parse_attributes(pairs))

    def find_user(self, name):
        if name not in self.users:
            raise FlagError(f"unknown user '{name}'")
        return self.users[name]

    # Reports

    def report_eval(self, text):
        flag_name, _, user_name = text.partition(" ")
        flag, user = self.find_flag(flag_name), self.find_user(user_name)
        variant, reason = self.evaluate(flag, user)
        print(f"{flag.name} for {user_name}: {variant} ({reason})")

    def report_table(self, _text):
        rows = [["user", *self.flags]]
        for name, attributes in sorted(self.users.items()):
            variants = (self.evaluate(f, attributes).variant for f in self.flags.values())
            rows.append([name, *variants])
        widths = [max(map(len, column)) for column in zip(*rows)]
        for row in rows:
            print("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())

    def report_spread(self, text):
        match text.split():
            case [name, attribute, count] if count.isdecimal() and 0 < int(count) <= 10_000:
                flag, total = self.find_flag(name), int(count)
            case _:
                raise FlagError("expected: spread FLAG ATTRIBUTE COUNT")
        tally = Counter(
            self.evaluate(flag, {attribute: f"sim-{i}"}).variant for i in range(total)
        )
        shares = [f"{v} {tally[v]} ({tally[v] / total:.1%})" for v in flag.variants]
        print(f"spread of {name} over {total}: {', '.join(shares)}")

    def report_lint(self, _text):
        warnings = [w for flag in self.flags.values() for w in lint_flag(flag)]
        print("\n".join(warnings) if warnings else "lint: nothing to report")


def parse_attributes(pairs):
    attributes = {}
    for pair in pairs:
        key, equals, value = pair.partition("=")
        if not (key and equals and value):
            raise FlagError(f"expected KEY=VALUE, got '{pair}'")
        attributes[key] = value
    return attributes


def lint_flag(flag):
    if not flag.enabled and flag.rules:
        yield f"lint {flag.name}: off, so its {len(flag.rules)} rules never run"
    if not flag.rules and flag.enabled:
        yield f"lint {flag.name}: has no rules"
    reachable = {flag.default}.union(*(rule.targets for rule in flag.rules))
    for variant in flag.variants:
        if variant not in reachable:
            yield f"lint {flag.name}: variant {variant} is never served"
    if flag.kind == "test" and not any(r.describe.startswith("split") for r in flag.rules):
        yield f"lint {flag.name}: test flag without a split"
    seen = {}
    for rule in flag.rules:
        if rule.describe in seen:
            yield f"lint {flag.name}: line {rule.line} repeats line {seen[rule.describe]}"
        seen.setdefault(rule.describe, rule.line)


def main():
    evaluator = Evaluator()
    commands = {
        "segment": evaluator.add_segment,
        "flag": evaluator.add_flag,
        "user": evaluator.add_user,
        "set": evaluator.change_user,
        "eval": evaluator.report_eval,
        "table": evaluator.report_table,
        "spread": evaluator.report_spread,
        "lint": evaluator.report_lint,
    }
    for number, raw in enumerate(sys.stdin, start=1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        try:
            if raw[0].isspace():
                evaluator.add_detail(number, text)
                continue
            evaluator.current = None
            command, _, rest = text.partition(" ")
            if command not in commands:
                raise FlagError(f"unknown command '{command}'")
            commands[command](rest.strip())
        except FlagError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
