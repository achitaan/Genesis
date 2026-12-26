"""Run a parsing expression grammar on sample texts and print the parse trees.

The input has a grammar, a line of dashes, and then one text per line.

    Sum    <- Product (('+' / '-') Product)*
    Digit  <- [0-9]
    ~Space <- ' '*              results of a ~rule are left out of the tree
    @Name  <- [a-z]+            a @rule becomes a leaf holding the matched text

Expressions: 'text', "text", [a-z], [^a-z], . (any), names, grouping, sequence,
ordered choice /, repetition * + ?, and the predicates &e and !e.  A rule may
be directly or indirectly left-recursive.  A definition can continue on
indented lines.  `text => Rule` on a sample line starts from another rule.

Each expression is compiled to a closure taking a position and returning either
None or a pair (end position, list of child nodes).
"""

import re
import sys

ESCAPES = {"n": "\n", "t": "\t", "\\": "\\"}


class GrammarError(Exception):
    pass


class Node:
    __slots__ = ("name", "start", "end", "children")

    def __init__(self, name, start, end, children):
        self.name, self.start, self.end, self.children = name, start, end, children

    def render(self, text, indent=0):
        pad = "  " * indent
        if not self.children:
            return [f"{pad}{self.name} {text[self.start:self.end]!r}"]
        lines = [f"{pad}{self.name}"]
        for child in self.children:
            lines += child.render(text, indent + 1)
        return lines


class Matcher:
    """Everything that changes while one text is parsed."""

    def __init__(self, text):
        self.text = text
        self.memo = {}
        self.growing = []           # left-recursive heads being evaluated
        self.furthest = 0
        self.expected = set()
        self.quiet = 0              # inside a predicate, failures are not reported

    def miss(self, pos, what):
        if self.quiet:
            return
        if pos > self.furthest:
            self.furthest = pos
            self.expected.clear()
        if pos == self.furthest:
            self.expected.add(what)


# ------------------------------------------------------------ combinators

def literal(string):
    def match(m, pos):
        if m.text.startswith(string, pos):
            return pos + len(string), []
        m.miss(pos, repr(string))
    return match


def char_class(allowed, label):
    def match(m, pos):
        if pos < len(m.text) and allowed(m.text[pos]):
            return pos + 1, []
        m.miss(pos, label)
    return match


def sequence(items):
    if len(items) == 1:
        return items[0]

    def match(m, pos):
        nodes = []
        for item in items:
            result = item(m, pos)
            if result is None:
                return None
            pos = result[0]
            nodes += result[1]
        return pos, nodes
    return match


def choice(options):
    if len(options) == 1:
        return options[0]

    def match(m, pos):
        for option in options:
            result = option(m, pos)
            if result is not None:
                return result
    return match


def repeat(item, least, most=None):
    def match(m, pos):
        nodes, count = [], 0
        while most is None or count < most:
            result = item(m, pos)
            if result is None or (result[0] == pos and count >= least):
                break               # an empty match would repeat for ever
            pos = result[0]
            nodes += result[1]
            count += 1
        return (pos, nodes) if count >= least else None
    return match


def predicate(item, wanted):
    def match(m, pos):
        m.quiet += 1
        found = item(m, pos) is not None
        m.quiet -= 1
        if found == wanted:
            return pos, []
        m.miss(pos, "something else")
    return match


def rule(name, style, body):
    """Memoise a rule, growing the result when it calls itself at one position."""

    def wrap(pos, result):
        if result is None:
            return None
        end, nodes = result
        if style == "~":
            return end, []
        return end, [Node(name, pos, end, [] if style == "@" else nodes)]

    def match(m, pos):
        key = (name, pos)
        if key in m.memo:
            if key in m.growing:
                # Everything computed since depends on this unfinished answer.
                m.growing.append(key)
            return m.memo[key]
        m.memo[key] = None          # the seed: a left-recursive call fails at first
        m.growing.append(key)
        depth = len(m.growing)
        before = set(m.memo)
        result = wrap(pos, body(m, pos))
        recursive = key in m.growing[depth:]
        while recursive and result is not None:
            for stale in m.memo.keys() - before:
                del m.memo[stale]
            m.memo[key] = result
            longer = wrap(pos, body(m, pos))
            if longer is None or longer[0] <= result[0]:
                break
            result = longer
        # Inner results that used an outer unfinished rule must not be kept.
        outer = [k for k in m.growing[depth:] if k != key and k in m.growing[:depth - 1]]
        del m.growing[depth - 1:]
        m.growing += outer
        if outer:
            del m.memo[key]
        else:
            m.memo[key] = result
        return result
    return match


# --------------------------------------------------------- reading grammars

GRAMMAR_TOKEN = re.compile(r"""
    \s+ | \#.*
  | (?P<string>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")
  | (?P<set>\[(?:\\.|[^\]\\])*\])
  | (?P<name>[A-Za-z_]\w*)
  | (?P<op>[/*+?&!().])
  | (?P<bad>.)
""", re.X)


def unescape(text):
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m[1], m[1]), text, flags=re.S)


def compile_set(source):
    body = source[1:-1]
    inverted = body.startswith("^")
    ranges = []
    for item in re.finditer(r"(\\.|[^\\])(?:-(\\.|[^\\]))?", body[inverted:], re.S):
        low = unescape(item[1])
        high = unescape(item[2]) if item[2] else low
        if high < low:
            raise GrammarError(f"backwards range in {source}")
        ranges.append((low, high))
    if not ranges:
        raise GrammarError("empty character class")

    def allowed(ch):
        return any(low <= ch <= high for low, high in ranges) != inverted
    return char_class(allowed, source)


class GrammarReader:
    def __init__(self, source, rules, used):
        self.tokens = [(m.lastgroup, m[0]) for m in GRAMMAR_TOKEN.finditer(source) if m.lastgroup]
        self.tokens.reverse()
        self.rules, self.used = rules, used

    def next_op(self, *ops):
        if self.tokens and self.tokens[-1][0] == "op" and self.tokens[-1][1] in ops:
            return self.tokens.pop()[1]
        return None

    def read(self):
        result = self.choice()
        if self.tokens:
            raise GrammarError(f"unexpected {self.tokens[-1][1]!r}")
        return result

    def choice(self):
        options = [self.sequence()]
        while self.next_op("/"):
            options.append(self.sequence())
        return choice(options)

    def sequence(self):
        items = []
        while self.tokens and self.tokens[-1] not in (("op", "/"), ("op", ")")):
            items.append(self.prefixed())
        return sequence(items) if items else literal("")

    def prefixed(self):
        op = self.next_op("&", "!")
        if op:
            return predicate(self.prefixed(), op == "&")
        item = self.primary()
        while op := self.next_op("*", "+", "?"):
            item = repeat(item, int(op == "+"), 1 if op == "?" else None)
        return item

    def primary(self):
        kind, text = self.tokens.pop() if self.tokens else ("end", "end of rule")
        if kind == "string":
            return literal(unescape(text[1:-1]))
        if kind == "set":
            return compile_set(text)
        if kind == "name":
            self.used.append(text)
            return lambda m, pos: self.rules[text](m, pos)      # looked up late: it may come later
        if text == ".":
            return char_class(lambda ch: True, "any character")
        if text == "(":
            inner = self.choice()
            if not self.next_op(")"):
                raise GrammarError("missing )")
            return inner
        raise GrammarError(f"unexpected {text!r}")


def read_grammar(lines):
    """Return (rules, name of the first rule, list of problems)."""
    definitions, problems = [], []
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        if line[0].isspace() and definitions:
            definitions[-1][1] += "\n" + line
        else:
            definitions.append([number, line])

    rules, users = {}, []
    for number, source in definitions:
        head = re.match(r"([~@]?)([A-Za-z_]\w*)\s*<-", source)
        try:
            if not head:
                raise GrammarError("a rule looks like: Name <- expression")
            style, name = head.groups()
            if name in rules:
                raise GrammarError(f"{name} is defined twice")
            used = []
            rules[name] = None      # so a broken rule still counts as defined
            rules[name] = rule(name, style, GrammarReader(source[head.end():], rules, used).read())
            users += [(number, other) for other in used]
        except GrammarError as exc:
            problems.append((number, str(exc)))
    problems += [(number, f"{name} is not defined") for number, name in users if name not in rules]
    if not definitions:
        problems.append((1, "the grammar has no rules"))
    return rules, next(iter(rules), None), sorted(set(problems))


def parse(rules, start, text):
    matcher = Matcher(text)
    result = rules[start](matcher, 0)
    if result is not None and result[0] == len(text):
        return [line for node in result[1] for line in node.render(text)] or ["(nothing kept)"]
    if result is not None:
        matcher.miss(result[0], "end of text")
    wanted = " or ".join(sorted(matcher.expected))
    pos = matcher.furthest
    found = repr(text[pos]) if pos < len(text) else "end of text"
    return [f"{text}", " " * pos + "^", f"expected {wanted}, found {found}"]


def main():
    lines = sys.stdin.read().splitlines()
    split = next((i for i, line in enumerate(lines) if re.fullmatch(r"-{3,}\s*", line)), len(lines))
    rules, first, problems = read_grammar(lines[:split])
    if problems:
        for number, message in problems:
            print(f"grammar line {number}: {message}")
        return 1
    print(f"{len(rules)} rules, starting with {first}")
    for line in lines[split + 1:]:
        text, arrow, start = line.rpartition(" => ")
        if not arrow:
            text, start = line, first
        print(f"\n{start}: {text!r}")
        if start not in rules:
            print(f"  no rule called {start}")
            continue
        try:
            print("\n".join("  " + row for row in parse(rules, start, text)))
        except RecursionError:
            print("  nested too deeply")
    return 0


if __name__ == "__main__":
    sys.exit(main())
