"""Keep facts and rules, and answer questions about what follows from them."""
import sys
from fractions import Fraction

KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
COMPARE_OPS = ("=", "!=", "<", "<=", ">", ">=")
TEXT_COMMANDS = ("fact", "forget", "restore", "rule", "never", "ask", "suppose", "count", "why")
# The lowest and the highest number of fields.
FIELD_COUNTS = {"drop": (1, 2), "off": (1, 2), "on": (1, 2), "facts": (1, 1), "rules": (0, 1),
                "check": (0, 0), "relations": (0, 0), "source": (1, 1), "sources": (0, 0),
                "revoke": (1, 1), "bin": (0, 0), "empty": (0, 0), "undrop": (2, 2),
                "audit": (0, 0), "label": (3, 3), "labels": (0, 0), "guard": (1, 1)}
# The commands that the guard can refuse.
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never", "drop", "undrop",
                    "off", "on")
MAX_NUMBER = 999999
MAX_DERIVED = 2000
ZERO = Fraction(0)


class CommandError(Exception):
    pass


class TooMany(Exception):
    pass


def number_value(n):
    """Values sort numbers before names: (0, number, "") and (1, 0, name).

    The number is always a Fraction, also if it is whole.
    """
    return (0, n, "")


def name_value(name):
    return (1, ZERO, name)


def show_value(value):
    if value[0] == 0:
        return str(value[1])
    return value[2]


def show_fact(relation, values):
    if not values:
        return relation
    return relation + "(" + ", ".join([show_value(v) for v in values]) + ")"


def show_sources(sources, words):
    """The sources of a fact, after the words, or nothing if it has none."""
    if not sources:
        return ""
    return f", {words} " + ", ".join(sources)


def show_given(fact, given):
    """What is printed after a fact: nothing if it is not given."""
    if fact not in given:
        return ""
    return ", given" + show_sources(given[fact], "from")


class Term:
    def __init__(self, kind, value, name):
        self.kind = kind  # "const", "var" or "any"
        self.value = value
        self.name = name

    def show(self, binding):
        if self.kind == "const":
            return show_value(self.value)
        if self.kind == "any":
            return "_"
        if self.name in binding:
            return show_value(binding[self.name])
        return self.name


class Atom:
    def __init__(self, relation, terms):
        self.relation = relation
        self.terms = terms

    def show(self, binding):
        if not self.terms:
            return self.relation
        return self.relation + "(" + ", ".join([t.show(binding) for t in self.terms]) + ")"


class Expr:
    def __init__(self, op, number, name, left, right):
        self.op = op  # "num", "var" or an operator
        self.number = number
        self.name = name
        self.left = left
        self.right = right

    def rank(self):
        if self.op in ("+", "-"):
            return 1
        if self.op in ("*", "/", "div", "mod"):
            return 2
        return 3

    def show(self, binding):
        if self.op == "num":
            return str(self.number)
        if self.op == "var":
            if self.name in binding:
                return show_value(binding[self.name])
            return self.name
        left = self.left.show_operand(binding, self.rank())
        right = self.right.show_operand(binding, self.rank() + 1)
        return left + " " + self.op + " " + right

    def show_operand(self, binding, lowest_rank):
        """The text next to an operator, in parentheses if it needs them."""
        text = self.show(binding)
        is_fraction = self.op == "var" and "/" in text
        if self.rank() < lowest_rank or is_fraction:
            return "(" + text + ")"
        return text

    def variables(self, found):
        if self.op == "var":
            found.append(self.name)
        elif self.op != "num":
            self.left.variables(found)
            self.right.variables(found)

    def evaluate(self, binding):
        """The number, or None if the calculation cannot be done."""
        if self.op == "num":
            return self.number
        if self.op == "var":
            value = binding[self.name]
            if value[0] != 0:
                return None
            return value[1]
        a = self.left.evaluate(binding)
        if a is None:
            return None
        b = self.right.evaluate(binding)
        if b is None:
            return None
        if self.op == "+":
            result = a + b
        elif self.op == "-":
            result = a - b
        elif self.op == "*":
            result = a * b
        else:
            if b == 0:
                return None
            if self.op == "/":
                result = a / b
            else:
                result = Fraction(a // b)
                if self.op == "mod":
                    result = a - b * result
        if result < -MAX_NUMBER or result > MAX_NUMBER or result.denominator > MAX_NUMBER:
            return None
        return result


class Cond:
    def __init__(self, kind, atom, op, left, right, expr):
        self.kind = kind  # "atom", "not", "compare" or "is"
        self.atom = atom
        self.op = op
        self.left = left
        self.right = right
        self.expr = expr

    def show(self, binding):
        if self.kind == "atom":
            return self.atom.show(binding)
        if self.kind == "not":
            return "not " + self.atom.show(binding)
        if self.kind == "compare":
            return self.left.show(binding) + " " + self.op + " " + self.right.show(binding)
        return self.left.show(binding) + " is " + self.expr.show(binding)


def atoms_of(conds):
    return [c.atom for c in conds if c.atom is not None]


def variables_of(conds):
    """All variables in the order of their first occurrence."""
    found = []
    for cond in conds:
        if cond.kind in ("atom", "not"):
            found.extend([t.name for t in cond.atom.terms if t.kind == "var"])
        elif cond.kind == "compare":
            for term in (cond.left, cond.right):
                if term.kind == "var":
                    found.append(term.name)
        else:
            found.append(cond.left.name)
            cond.expr.variables(found)
    return list(dict.fromkeys(found))


# ---------------------------------------------------------------- reading texts

class Token:
    def __init__(self, kind, text, column):
        self.kind = kind  # "name", "var", "num", "any", "key", "sym" or "end"
        self.text = text
        self.column = column


def is_word_char(c):
    return c.isalnum() or c == "_"


def classify(word):
    if word in KEYWORDS:
        return "key"
    if word == "_":
        return "any"
    if word.isdigit():
        return "num"
    if "a" <= word[0] <= "z":
        return "name"
    if "A" <= word[0] <= "Z":
        return "var"
    return ""


def tokenize(line, start):
    tokens = []
    i = start
    while i < len(line):
        c = line[i]
        column = i + 1
        if c == " ":
            i += 1
        elif is_word_char(c):
            j = i
            while j < len(line) and is_word_char(line[j]):
                j += 1
            word = line[i:j]
            kind = classify(word)
            if kind == "":
                raise CommandError(f"column {column}: bad word {word}")
            if kind == "num" and len(word.lstrip("0")) > 6:
                raise CommandError(f"column {column}: number too large")
            tokens.append(Token(kind, word, column))
            i = j
        elif line[i:i + 2] in ("!=", "<=", ">="):
            tokens.append(Token("sym", line[i:i + 2], column))
            i += 2
        elif c in "(),=<>+-*/":
            tokens.append(Token("sym", c, column))
            i += 1
        else:
            raise CommandError(f"column {column}: unexpected character {c}")
    tokens.append(Token("end", "", len(line.rstrip(" ")) + 1))
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def peek(self):
        return self.tokens[self.position]

    def take(self):
        token = self.tokens[self.position]
        self.position += 1
        return token

    def fail(self):
        token = self.peek()
        if token.kind == "end":
            raise CommandError(f"column {token.column}: unexpected end")
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def accept(self, text):
        if self.peek().text == text:
            self.take()
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def finish(self):
        if self.peek().kind != "end":
            self.fail()

    def term(self, allow_any):
        token = self.peek()
        if token.kind == "name":
            self.take()
            return Term("const", name_value(token.text), "")
        if token.kind == "num":
            return Term("const", number_value(self.fraction()), "")
        if token.kind == "var":
            self.take()
            return Term("var", number_value(ZERO), token.text)
        if token.kind == "any" and allow_any:
            self.take()
            return Term("any", number_value(ZERO), "")
        if token.text == "-":
            self.take()
            return Term("const", number_value(-self.fraction()), "")
        self.fail()

    def fraction(self):
        """NUMBER or NUMBER / NUMBER."""
        top = self.number()
        if not self.accept("/"):
            return Fraction(top)
        token = self.peek()
        bottom = self.number()
        if bottom == 0:
            raise CommandError(f"column {token.column}: division by zero")
        return Fraction(top, bottom)

    def number(self):
        token = self.peek()
        if token.kind != "num":
            self.fail()
        self.take()
        return int(token.text.lstrip("0") or "0")

    def atom(self):
        relation = self.name()
        terms = []
        if self.accept("("):
            terms.append(self.term(True))
            while self.accept(","):
                terms.append(self.term(True))
            self.expect(")")
        return Atom(relation, terms)

    def name(self):
        token = self.peek()
        if token.kind != "name":
            self.fail()
        self.take()
        return token.text

    def sources(self):
        """The names after a from at the end of the text, if there is one."""
        result = []
        if self.accept("from"):
            result.append(self.name())
            while self.accept(","):
                result.append(self.name())
        return result

    def atoms(self):
        result = [self.atom()]
        while self.accept(","):
            result.append(self.atom())
        return result

    def cond(self):
        token = self.peek()
        if token.text == "not":
            self.take()
            return Cond("not", self.atom(), "", None, None, None)
        if token.kind == "name" and self.tokens[self.position + 1].text not in COMPARE_OPS:
            return Cond("atom", self.atom(), "", None, None, None)
        left = self.term(False)
        if left.kind == "var" and self.accept("is"):
            return Cond("is", None, "", left, None, self.expression())
        op = self.peek().text
        if op not in COMPARE_OPS:
            self.fail()
        self.take()
        return Cond("compare", None, op, left, self.term(False), None)

    def conds(self):
        result = [self.cond()]
        while self.accept(","):
            result.append(self.cond())
        return result

    def expression(self):
        result = self.product()
        while self.peek().text in ("+", "-"):
            op = self.take().text
            result = Expr(op, ZERO, "", result, self.product())
        return result

    def product(self):
        result = self.factor()
        while self.peek().text in ("*", "/", "div", "mod"):
            op = self.take().text
            result = Expr(op, ZERO, "", result, self.factor())
        return result

    def factor(self):
        token = self.peek()
        if token.kind == "num":
            return Expr("num", Fraction(self.number()), "", None, None)
        if token.kind == "var":
            self.take()
            return Expr("var", ZERO, token.text, None, None)
        if self.accept("-"):
            return Expr("num", Fraction(-self.number()), "", None, None)
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        self.fail()


# ---------------------------------------------------------------- facts and rules

class Rule:
    """A rule, or a never, which has no head."""

    def __init__(self, kind, number, head, conds):
        self.kind = kind  # "rule" or "never"
        self.number = number
        self.head = head
        self.conds = conds
        self.variables = variables_of(conds)
        self.on = True
        self.label = ""  # "" if it has none

    def name(self):
        return f"{self.kind} {self.number}"

    def title(self):
        """The name with the label, if there is one."""
        if self.label == "":
            return self.name()
        return f"{self.name()} ({self.label})"

    def show(self):
        text = ", ".join([c.show({}) for c in self.conds])
        if self.head is not None:
            text = self.head.show({}) + " if " + text
        state = "" if self.on else ", off"
        return f"{self.title()}{state}: {text}"

    def mentions(self, relation):
        if self.head is not None and self.head.relation == relation:
            return True
        return any([atom.relation == relation for atom in atoms_of(self.conds)])


def find_rule(rules, kind, number):
    for rule in rules:
        if rule.kind == kind and rule.number == number:
            return rule
    raise CommandError(f"no {kind} {number}")


class Store:
    """A set of facts with an index on every argument."""

    def __init__(self):
        self.facts = set()
        self.by_relation = {}
        self.index = {}

    def add(self, fact):
        if fact in self.facts:
            return
        self.facts.add(fact)
        relation, values = fact
        self.by_relation.setdefault(relation, []).append(fact)
        for position, value in enumerate(values):
            self.index.setdefault((relation, position, value), []).append(fact)

    def candidates(self, atom, binding):
        for position, term in enumerate(atom.terms):
            if term.kind == "const":
                return self.index.get((atom.relation, position, term.value), [])
            if term.kind == "var" and term.name in binding:
                return self.index.get((atom.relation, position, binding[term.name]), [])
        return self.by_relation.get(atom.relation, [])


def match(atom, values, binding):
    """The binding extended so that the atom fits the values, or None."""
    result = binding
    for term, value in zip(atom.terms, values):
        if term.kind == "const":
            if term.value != value:
                return None
        elif term.kind == "var":
            if term.name in result:
                if result[term.name] != value:
                    return None
            else:
                if result is binding:
                    result = dict(binding)
                result[term.name] = value
    return result


def fitting_facts(facts, atoms):
    """The facts that fit at least one of the atoms."""
    return [fact for fact in facts
            if any(a.relation == fact[0] and match(a, fact[1], {}) is not None for a in atoms)]


def count_sources(facts):
    """For every source, how many of the facts have it, and how many only it."""
    counts = {}
    alone = {}
    for sources in facts.values():
        for source in sources:
            counts[source] = counts.get(source, 0) + 1
            if len(sources) == 1:
                alone[source] = alone.get(source, 0) + 1
    return counts, alone


def compare(op, a, b):
    if op == "=":
        return a == b
    if op == "!=":
        return a != b
    if op == "<":
        return a < b
    if op == "<=":
        return a <= b
    if op == ">":
        return a > b
    return a >= b


def solve(conds, index, binding, store, delta, delta_at, negated):
    """All bindings under which the conditions from index on hold.

    The atom at position delta_at is looked up in delta instead of the store,
    and "not" is decided on the facts in negated.
    """
    if index == len(conds):
        yield binding
        return
    cond = conds[index]
    if cond.kind == "atom":
        source = delta if index == delta_at else store
        for fact in source.candidates(cond.atom, binding):
            extended = match(cond.atom, fact[1], binding)
            if extended is not None:
                yield from solve(conds, index + 1, extended, store, delta, delta_at, negated)
        return
    if cond.kind == "not":
        for fact in negated.candidates(cond.atom, binding):
            if match(cond.atom, fact[1], binding) is not None:
                return
    elif cond.kind == "compare":
        left = cond.left.value if cond.left.kind == "const" else binding[cond.left.name]
        right = cond.right.value if cond.right.kind == "const" else binding[cond.right.name]
        if not compare(cond.op, left, right):
            return
    else:
        number = cond.expr.evaluate(binding)
        if number is None:
            return
        name = cond.left.name
        if name not in binding:
            binding = dict(binding)
            binding[name] = number_value(number)
        elif binding[name] != number_value(number):
            return
    yield from solve(conds, index + 1, binding, store, delta, delta_at, negated)


def head_fact(rule, binding):
    values = [t.value if t.kind == "const" else binding[t.name] for t in rule.head.terms]
    return (rule.head.relation, tuple(values))


def compute_layers(rules):
    """The layer of every relation that has a rule, or None if there is none."""
    layers = {rule.head.relation: 1 for rule in rules}
    limit = len(layers)
    changed = True
    while changed:
        changed = False
        for rule in rules:
            head = rule.head.relation
            for cond in rule.conds:
                if cond.kind not in ("atom", "not"):
                    continue
                needed = layers.get(cond.atom.relation, 0)
                if cond.kind == "not":
                    needed += 1
                if needed > layers[head]:
                    if needed > limit:
                        return None
                    layers[head] = needed
                    changed = True
    return layers


def new_facts(rules, store, delta, derived_before, negated):
    """The facts not yet in the store that the rules give in one round."""
    found = []
    seen = set()
    for rule in rules:
        if delta is None:
            positions = [-1]
        else:
            positions = [i for i, c in enumerate(rule.conds)
                         if c.kind == "atom" and c.atom.relation in delta.by_relation]
        for position in positions:
            for binding in solve(rule.conds, 0, {}, store, delta, position, negated):
                fact = head_fact(rule, binding)
                if fact not in store.facts and fact not in seen:
                    seen.add(fact)
                    found.append(fact)
                    if derived_before + len(found) > MAX_DERIVED:
                        raise TooMany()
    return found


def close_under(rules, store, derived_before, heights, negated):
    """Add everything that the rules give, round by round."""
    delta = None
    height = 0
    derived = derived_before
    while True:
        found = new_facts(rules, store, delta, derived, negated)
        if not found:
            return derived
        height += 1
        derived += len(found)
        delta = Store()
        for fact in found:
            store.add(fact)
            delta.add(fact)
            heights[fact] = height


def build_model(given, rules):
    """All facts that follow from the given ones, or None if there are too many."""
    store = Store()
    for fact in sorted(given):
        store.add(fact)
    layers = compute_layers(rules)
    derived = 0
    try:
        for layer in sorted(set(layers.values())):
            selected = [r for r in rules if layers[r.head.relation] == layer]
            derived = close_under(selected, store, derived, {}, store)
    except TooMany:
        return None
    return store


class Prover:
    """Proofs of facts of one model."""

    def __init__(self, given, rules, model):
        self.given = given
        self.rules = rules
        self.model = model
        self.heights = {fact: 0 for fact in given}
        # Rounds over all rules at once give the height of every fact. A "not"
        # is decided on the complete model.
        known = Store()
        for fact in sorted(given):
            known.add(fact)
        close_under(rules, known, 0, self.heights, model)

    def lowest_way(self, fact):
        """The rule, binding and facts used to prove a derived fact."""
        limit = self.heights[fact] - 1
        for rule in self.rules:
            if rule.head.relation != fact[0]:
                continue
            start = match(rule.head, fact[1], {})
            if start is None:
                continue
            best_key = None
            best = None
            for binding in solve(rule.conds, 0, start, self.model, None, -1, self.model):
                facts = self.first_facts(rule, binding, limit)
                if facts is None:
                    continue
                key = [binding[name] for name in rule.variables]
                if best_key is None or key < best_key:
                    best_key = key
                    best = (rule, binding, facts)
            if best is not None:
                return best
        return None

    def first_facts(self, rule, binding, limit):
        chosen = []
        for cond in rule.conds:
            if cond.kind != "atom":
                continue
            fitting = [f for f in self.model.candidates(cond.atom, binding)
                       if self.heights[f] <= limit and match(cond.atom, f[1], binding) is not None]
            if not fitting:
                return None
            chosen.append(min(fitting))
        return chosen

    def proof(self, root):
        lines = []
        printed = set()
        stack = [(0, root, "")]
        while stack:
            indent, fact, text = stack.pop()
            margin = " " * indent
            if fact is None:
                lines.append(margin + text)
                continue
            shown = show_fact(fact[0], fact[1])
            if self.heights[fact] == 0:
                lines.append(margin + shown + show_given(fact, self.given))
                continue
            if fact in printed:
                lines.append(margin + shown + ", see above")
                continue
            printed.add(fact)
            rule, binding, facts = self.lowest_way(fact)
            lines.append(f"{margin}{shown}, by {rule.title()}")
            steps = []
            used = 0
            for cond in rule.conds:
                if cond.kind == "atom":
                    steps.append((indent + 2, facts[used], ""))
                    used += 1
                else:
                    steps.append((indent + 2, None, cond.show(binding)))
            steps.reverse()
            stack.extend(steps)
        return lines


# ---------------------------------------------------------------- the commands

class Snapshot:
    """Everything that a guarded command can change, as it is now."""

    def __init__(self, database):
        self.arity = dict(database.arity)
        self.given = dict(database.given)
        self.bin = dict(database.bin)
        self.rules = list(database.rules)
        self.nevers = list(database.nevers)
        self.dropped = list(database.dropped)
        self.switches = [rule.on for rule in self.rules + self.nevers + self.dropped]
        self.rule_count = database.rule_count
        self.never_count = database.never_count
        self.output_length = len(database.output)

    def restore(self, database):
        database.arity = self.arity
        database.given = self.given
        database.bin = self.bin
        database.rules = self.rules
        database.nevers = self.nevers
        database.dropped = self.dropped
        for rule, on in zip(self.rules + self.nevers + self.dropped, self.switches):
            rule.on = on
        database.rule_count = self.rule_count
        database.never_count = self.never_count
        del database.output[self.output_length:]
        database.changed()


class Database:
    def __init__(self):
        self.arity = {}
        self.given = {}  # every given fact with a sorted tuple of its sources
        self.bin = {}  # the removed facts, in the same way
        self.rules = []
        self.nevers = []
        self.dropped = []  # rules and nevers
        self.rule_count = 0
        self.never_count = 0
        self.model_cache = None
        self.model_valid = False
        self.prover_cache = None
        self.guard_on = False
        self.output = []

    def emit(self, line):
        self.output.append(line)

    def changed(self):
        self.model_valid = False
        self.prover_cache = None

    def active_rules(self):
        return [rule for rule in self.rules if rule.on]

    def model(self):
        if not self.model_valid:
            self.model_cache = build_model(self.given, self.active_rules())
            self.model_valid = True
        if self.model_cache is None:
            raise CommandError("too many facts")
        return self.model_cache

    def other_model(self, given):
        """The model with other given facts."""
        model = build_model(given, self.active_rules())
        if model is None:
            raise CommandError("too many facts")
        return model

    def check_relations(self, atoms, may_add):
        """Check the atoms against the known relations; return the new ones."""
        added = {}
        for atom in atoms:
            name = atom.relation
            if name in self.arity:
                size = self.arity[name]
            elif name in added:
                size = added[name]
            elif may_add:
                added[name] = len(atom.terms)
                size = len(atom.terms)
            else:
                raise CommandError(f"no relation {name}")
            if size != len(atom.terms):
                raise CommandError(f"{name} has {size} terms")
        return added

    def check_ground(self, atoms):
        for atom in atoms:
            for term in atom.terms:
                if term.kind != "const":
                    raise CommandError(f"{term.show({})} is not known")

    def check_known(self, conds):
        """Check the order of the variables; return those that are known."""
        known = set()

        def require(name):
            if name not in known:
                raise CommandError(f"{name} is not known")

        for cond in conds:
            if cond.kind == "atom":
                known.update([t.name for t in cond.atom.terms if t.kind == "var"])
            elif cond.kind == "not":
                for term in cond.atom.terms:
                    if term.kind == "var":
                        require(term.name)
            elif cond.kind == "compare":
                for term in (cond.left, cond.right):
                    if term.kind == "var":
                        require(term.name)
            else:
                needed = []
                cond.expr.variables(needed)
                for name in needed:
                    require(name)
                known.add(cond.left.name)
        return known

    def run_text(self, command, parser):
        if command == "fact":
            self.fact(parser)
        elif command == "forget":
            self.forget(parser)
        elif command == "restore":
            self.restore(parser)
        elif command == "rule":
            self.rule(parser)
        elif command == "never":
            self.never(parser)
        elif command == "ask":
            self.ask(parser)
        elif command == "suppose":
            self.suppose(parser)
        elif command == "count":
            self.count(parser)
        else:
            self.why(parser)

    def ground_facts(self, atoms):
        return [(a.relation, tuple([t.value for t in a.terms])) for a in atoms]

    def fact(self, parser):
        atoms = parser.atoms()
        sources = parser.sources()
        parser.finish()
        added = self.check_relations(atoms, True)
        self.check_ground(atoms)
        self.arity.update(added)
        before = len(self.given)
        for fact in self.ground_facts(atoms):
            known = self.given.get(fact, ())
            self.given[fact] = tuple(sorted(set(list(known) + sources)))
            if fact in self.bin:
                del self.bin[fact]
        self.changed()
        self.emit(f"{len(self.given) - before} new facts")

    def forget(self, parser):
        atoms = parser.atoms()
        sources = parser.sources()
        parser.finish()
        self.check_relations(atoms, False)
        for source in sources:
            self.facts_from(source)
        facts = fitting_facts(self.given, atoms)
        if sources:
            self.remove_sources(facts, sources)
        else:
            self.remove_given(facts)

    def remove_given(self, gone):
        """Move given facts into the bin."""
        for fact in gone:
            self.bin[fact] = self.given[fact]
            del self.given[fact]
        self.changed()
        self.emit(f"{len(gone)} facts gone")

    def remove_sources(self, facts, sources):
        """Take the sources away; facts that lose their last one are gone."""
        gone = []
        staying = 0
        for fact in facts:
            left = [s for s in self.given[fact] if s not in sources]
            if len(left) == len(self.given[fact]):
                continue
            if left:
                self.given[fact] = tuple(left)
                staying += 1
            else:
                gone.append(fact)
        self.remove_given(gone)
        if staying > 0:
            self.emit(f"{staying} facts stay")

    def revoke(self, source):
        self.remove_sources(self.facts_from(source), [source])

    def restore(self, parser):
        atoms = parser.atoms()
        parser.finish()
        self.check_relations(atoms, False)
        back = fitting_facts(self.bin, atoms)
        for fact in back:
            self.given[fact] = self.bin[fact]
            del self.bin[fact]
        self.changed()
        self.emit(f"{len(back)} facts back")

    def list_bin(self):
        for fact in sorted(self.bin):
            self.emit(show_fact(fact[0], fact[1]) + show_sources(self.bin[fact], "from"))
        if self.bin:
            self.emit(f"{len(self.bin)} facts")
        else:
            self.emit("nothing in the bin")

    def empty_bin(self):
        self.emit(f"{len(self.bin)} facts lost")
        self.bin = {}

    def facts_from(self, source):
        found = sorted([fact for fact in self.given if source in self.given[fact]])
        if not found:
            raise CommandError(f"no source {source}")
        return found

    def list_source(self, source):
        facts = self.facts_from(source)
        for fact in facts:
            others = tuple([s for s in self.given[fact] if s != source])
            self.emit(show_fact(fact[0], fact[1]) + show_sources(others, "also from"))
        self.emit(f"{len(facts)} facts")

    def list_sources(self):
        counts, alone = count_sources(self.given)
        for source in sorted(counts):
            self.emit(f"{source}: {counts[source]} facts, {alone.get(source, 0)} alone")
        if not counts:
            self.emit("no sources")

    def rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        conds = parser.conds()
        parser.finish()
        added = self.check_relations([head] + atoms_of(conds), True)
        known = self.check_known(conds)
        for term in head.terms:
            if term.kind == "any" or (term.kind == "var" and term.name not in known):
                raise CommandError(f"{term.show({})} is not known")
        rule = Rule("rule", self.rule_count + 1, head, conds)
        self.check_layers(rule)
        self.arity.update(added)
        self.rule_count += 1
        self.rules.append(rule)
        self.changed()
        self.emit(f"rule {self.rule_count}")

    def check_layers(self, rule):
        """Check that a rule can be added to those that are there, on or off."""
        if compute_layers(self.rules + [rule]) is None:
            raise CommandError(f"{rule.head.relation} depends on its own negation")

    def never(self, parser):
        conds = parser.conds()
        parser.finish()
        added = self.check_relations(atoms_of(conds), True)
        self.check_known(conds)
        self.arity.update(added)
        self.never_count += 1
        self.nevers.append(Rule("never", self.never_count, None, conds))
        self.emit(f"never {self.never_count}")

    def answers(self, conds, names, model):
        found = set()
        for binding in solve(conds, 0, {}, model, None, -1, model):
            found.add(tuple([binding[name] for name in names]))
        return sorted(found)

    def show_answer(self, names, values):
        return ", ".join([f"{n} = {show_value(v)}" for n, v in zip(names, values)])

    def emit_answers(self, conds, model):
        names = variables_of(conds)
        found = self.answers(conds, names, model)
        if not found:
            self.emit("no")
        elif not names:
            self.emit("yes")
        else:
            for values in found:
                self.emit(self.show_answer(names, values))
            self.emit(f"{len(found)} answers")

    def ask(self, parser):
        conds = parser.conds()
        parser.finish()
        self.check_relations(atoms_of(conds), False)
        self.check_known(conds)
        self.emit_answers(conds, self.model())

    def suppose(self, parser):
        atoms = parser.atoms()
        parser.expect("then")
        conds = parser.conds()
        parser.finish()
        self.check_relations(atoms + atoms_of(conds), False)
        self.check_ground(atoms)
        self.check_known(conds)
        given = dict(self.given)
        for fact in self.ground_facts(atoms):
            given.setdefault(fact, ())
        model = self.other_model(given)
        broken = []
        if self.guard_on:
            broken = self.newly_broken(self.never_answers(self.model()), model)
        self.emit_answers(conds, model)
        for line in broken:
            self.emit(line)

    def count(self, parser):
        conds = parser.conds()
        parser.expect("by")
        groups_by = []
        while True:
            token = parser.peek()
            if token.kind != "var":
                parser.fail()
            parser.take()
            groups_by.append(token.text)
            if not parser.accept(","):
                break
        parser.finish()
        self.check_relations(atoms_of(conds), False)
        known = self.check_known(conds)
        for name in groups_by:
            if name not in known:
                raise CommandError(f"{name} is not known")
        model = self.model()
        names = variables_of(conds)
        places = [names.index(name) for name in groups_by]
        groups = {}
        for values in self.answers(conds, names, model):
            key = tuple([values[i] for i in places])
            groups[key] = groups.get(key, 0) + 1
        for key in sorted(groups):
            self.emit(f"{self.show_answer(groups_by, key)}: {groups[key]}")
        self.emit(f"{len(groups)} groups")

    def why(self, parser):
        atom = parser.atom()
        parser.finish()
        self.check_relations([atom], False)
        self.check_ground([atom])
        model = self.model()
        fact = self.ground_facts([atom])[0]
        if fact not in model.facts:
            self.emit("no")
            return
        if self.prover_cache is None:
            self.prover_cache = Prover(self.given, self.active_rules(), model)
        for line in self.prover_cache.proof(fact):
            self.emit(line)

    def rules_of(self, kind):
        return self.rules if kind == "rule" else self.nevers

    def chosen_rules(self, arguments):
        """The rules and nevers that the fields KIND N or LABEL stand for."""
        if len(arguments) == 1:
            label = label_field(arguments[0])
            chosen = [rule for rule in self.rules + self.nevers if rule.label == label]
            if not chosen:
                raise CommandError(f"no label {label}")
            return chosen
        kind = kind_field(arguments[0])
        number = number_field(arguments[1])
        return [find_rule(self.rules_of(kind), kind, number)]

    def drop(self, chosen):
        for rule in chosen:
            self.rules_of(rule.kind).remove(rule)
            self.dropped.append(rule)
        self.changed()

    def undrop(self, kind, number):
        if any([rule.number == number for rule in self.rules_of(kind)]):
            raise CommandError(f"{kind} {number} is there")
        rule = find_rule(self.dropped, kind, number)
        if kind == "rule":
            self.check_layers(rule)
        self.dropped.remove(rule)
        self.rules_of(kind).append(rule)
        self.rules_of(kind).sort(key=lambda r: r.number)
        if kind == "rule":
            self.changed()
        self.emit(f"{rule.name()} is back")

    def switch(self, chosen, on):
        switched = 0
        for rule in chosen:
            if rule.on != on:
                rule.on = on
                switched += 1
        self.changed()
        state = "on" if on else "off"
        self.emit(f"{switched} switched {state}")

    def list_labels(self):
        names = {}
        for rule in self.rules + self.nevers:
            if rule.label != "":
                names.setdefault(rule.label, []).append(rule.name())
        for label in sorted(names):
            self.emit(f"{label}: " + ", ".join(names[label]))
        if not names:
            self.emit("no labels")

    def list_facts(self, relation):
        if relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        facts = sorted(self.model().by_relation.get(relation, []))
        for fact in facts:
            self.emit(show_fact(fact[0], fact[1]) + show_given(fact, self.given))
        self.emit(f"{len(facts)} facts")

    def list_rules(self, shown):
        for rule in shown:
            self.emit(rule.show())
        if not shown:
            self.emit("no rules")

    def list_rules_with(self, relation):
        if relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        self.list_rules([r for r in self.rules + self.nevers if r.mentions(relation)])

    def check(self):
        model = self.model()
        if not self.nevers:
            self.emit("nothing to check")
        for never in self.nevers:
            if not never.on:
                self.emit(f"{never.title()}: off")
                continue
            found = self.answers(never.conds, never.variables, model)
            if not found:
                self.emit(f"{never.title()}: holds")
            elif not never.variables:
                self.emit(f"{never.title()}: broken")
            else:
                for values in found:
                    self.emit(f"{never.title()}: {self.show_answer(never.variables, values)}")

    def never_answers(self, model):
        """The answers to every never that is on, by its number."""
        return {never.number: self.answers(never.conds, never.variables, model)
                for never in self.nevers if never.on}

    def newly_broken(self, before, model):
        """A line for every answer to a never in the model that is not in before."""
        lines = []
        after = self.never_answers(model)
        for never in self.nevers:
            if not never.on:
                continue
            old = set(before.get(never.number, []))
            for values in after[never.number]:
                if values in old:
                    continue
                line = f"{never.title()} would be broken"
                if never.variables:
                    line += ": " + self.show_answer(never.variables, values)
                lines.append(line)
        return lines

    def switch_guard(self, on):
        if on:
            answers = self.never_answers(self.model())
            broken = len([number for number in answers if answers[number]])
            self.emit(f"guard on, {broken} broken")
        else:
            self.emit("guard off")
        self.guard_on = on

    def run_guarded(self, command, arguments, line):
        """Run a command, but undo it if it breaks a never."""
        before = self.never_answers(self.model())
        snapshot = Snapshot(self)
        try:
            self.run_command(command, arguments, line)
            broken = self.newly_broken(before, self.model())
            if broken:
                raise CommandError(broken[0])
        except CommandError:
            snapshot.restore(self)
            raise

    def audit(self):
        model = self.model()
        lines = (self.audit_sources(model) + self.audit_rules(model)
                 + self.audit_nevers(model) + self.audit_dropped())
        if not lines:
            lines.append("nothing to report")
        for line in lines:
            self.emit(line)

    def audit_sources(self, model):
        given, alone = count_sources(self.given)
        binned, _ = count_sources(self.bin)
        lines = []
        for source in sorted(set(list(given) + list(binned))):
            only = alone.get(source, 0)
            share = Fraction(only, len(self.given)) if self.given else ZERO
            lines.append(f"{source}: {given.get(source, 0)} given, {only} alone, "
                         f"{binned.get(source, 0)} in the bin, "
                         f"{self.count_dependent(source, model)} would go, share {share}")
        return lines

    def count_dependent(self, source, model):
        """How many derived facts would be lost with the source."""
        left = {}
        for fact, sources in self.given.items():
            if sources != (source,):
                left[fact] = sources
        if len(left) == len(self.given):
            return 0
        remaining = self.other_model(left)
        return len([fact for fact in model.facts
                    if fact not in self.given and fact not in remaining.facts])

    def audit_rules(self, model):
        derived = {}  # the derived facts that each rule gives, by its number
        givers = {}  # the number of rules that give a fact
        for rule in self.active_rules():
            facts = set()
            for binding in solve(rule.conds, 0, {}, model, None, -1, model):
                fact = head_fact(rule, binding)
                if fact not in self.given:
                    facts.add(fact)
            derived[rule.number] = facts
            for fact in facts:
                givers[fact] = givers.get(fact, 0) + 1
        lines = []
        for rule in self.rules:
            if rule.on:
                facts = derived[rule.number]
                only = len([fact for fact in facts if givers[fact] == 1])
                lines.append(f"{rule.title()}: {len(facts)} facts, {only} only by it")
            else:
                lines.append(f"{rule.title()}: off")
        return lines

    def audit_nevers(self, model):
        lines = []
        for never in self.nevers:
            if never.on:
                found = self.answers(never.conds, never.variables, model)
                lines.append(f"{never.title()}: {len(found)} answers")
            else:
                lines.append(f"{never.title()}: off")
        return lines

    def audit_dropped(self):
        if not self.dropped:
            return []
        dropped = sorted(self.dropped, key=lambda r: (r.kind == "never", r.number))
        return ["dropped: " + ", ".join([rule.title() for rule in dropped])]

    def list_relations(self):
        model = self.model()
        layers = compute_layers(self.active_rules())
        if not self.arity:
            self.emit("no relations")
        for name in sorted(self.arity):
            facts = model.by_relation.get(name, [])
            given = len([f for f in facts if f in self.given])
            self.emit(f"{name}/{self.arity[name]}: {given} given, "
                      f"{len(facts) - given} derived, layer {layers.get(name, 0)}")

    def run_line(self, line):
        fields = [f for f in line.split(" ") if f]
        command = fields[0]
        if self.guard_on and command in GUARDED_COMMANDS:
            self.run_guarded(command, fields[1:], line)
        else:
            self.run_command(command, fields[1:], line)

    def run_command(self, command, arguments, line):
        if command in TEXT_COMMANDS:
            if not arguments:
                raise CommandError("wrong number of fields")
            start = line.index(command) + len(command)
            self.run_text(command, Parser(tokenize(line, start)))
            return
        if command not in FIELD_COUNTS:
            raise CommandError(f"unknown command {command}")
        lowest, highest = FIELD_COUNTS[command]
        if len(arguments) < lowest or len(arguments) > highest:
            raise CommandError("wrong number of fields")
        if command == "drop":
            chosen = self.chosen_rules(arguments)
            self.drop(chosen)
            if len(arguments) == 1:
                self.emit(f"{len(chosen)} dropped")
        elif command == "undrop":
            self.undrop(kind_field(arguments[0]), number_field(arguments[1]))
        elif command in ("off", "on"):
            self.switch(self.chosen_rules(arguments), command == "on")
        elif command == "label":
            kind = kind_field(arguments[0])
            number = number_field(arguments[1])
            label = "" if arguments[2] == "-" else label_field(arguments[2])
            find_rule(self.rules_of(kind), kind, number).label = label
        elif command == "labels":
            self.list_labels()
        elif command == "guard":
            if arguments[0] not in ("on", "off"):
                raise CommandError(f"bad field {arguments[0]}")
            self.switch_guard(arguments[0] == "on")
        elif command == "facts":
            self.list_facts(name_field(arguments[0]))
        elif command == "source":
            self.list_source(name_field(arguments[0]))
        elif command == "sources":
            self.list_sources()
        elif command == "revoke":
            self.revoke(name_field(arguments[0]))
        elif command == "rules":
            if arguments:
                self.list_rules_with(name_field(arguments[0]))
            else:
                self.list_rules(self.rules + self.nevers)
        elif command == "bin":
            self.list_bin()
        elif command == "empty":
            self.empty_bin()
        elif command == "check":
            self.check()
        elif command == "audit":
            self.audit()
        else:
            self.list_relations()


def is_name(text):
    if text in KEYWORDS or not ("a" <= text[0] <= "z"):
        return False
    return all([is_word_char(c) for c in text])


def name_field(text):
    if not is_name(text):
        raise CommandError(f"bad field {text}")
    return text


def label_field(text):
    if not is_name(text) or text in ("rule", "never"):
        raise CommandError(f"bad field {text}")
    return text


def kind_field(text):
    if text not in ("rule", "never"):
        raise CommandError(f"bad field {text}")
    return text


def number_field(text):
    """A number from 1 to 9999."""
    digits = text.lstrip("0")
    if not text.isdigit() or len(digits) > 4 or not digits:
        raise CommandError(f"bad field {text}")
    return int(digits)


def main():
    sys.setrecursionlimit(20000)
    database = Database()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        text = line.strip(" ")
        if not text or text.startswith("#"):
            continue
        try:
            database.run_line(line)
        except CommandError as error:
            database.emit(f"line {number}: {error}")
    if database.output:
        print("\n".join(database.output))


if __name__ == "__main__":
    main()
