"""Keep facts and rules, and answer questions about what follows from them."""
import sys
from fractions import Fraction

KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
PRODUCT_OPS = ("*", "/", "mod", "div")
COMPARE_OPS = ("=", "!=", "<", "<=", ">", ">=")
TEXT_COMMANDS = ("fact", "forget", "restore", "rule", "never", "ask", "suppose", "count", "why")
# The smallest and the largest number of fields.
FIELD_COUNTS = {"drop": (1, 2), "undrop": (2, 2), "off": (1, 2), "on": (1, 2),
                "label": (3, 3), "labels": (0, 0),
                "facts": (1, 1), "rules": (0, 1), "check": (0, 0), "relations": (0, 0),
                "source": (1, 1), "sources": (0, 0), "revoke": (1, 1),
                "bin": (0, 0), "empty": (0, 0), "audit": (0, 0), "guard": (1, 1)}
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never",
                    "drop", "undrop", "off", "on")
ENTRY_KINDS = ("rule", "never")
MAX_NUMBER = 999999  # also the largest denominator
MAX_DERIVED = 2000


class CommandError(Exception):
    pass


class TooMany(Exception):
    pass


def number_value(number):
    """Values sort numbers before names: (0, number, "") and (1, 0, name).

    The number is always a Fraction.
    """
    return (0, number, "")


def name_value(name):
    return (1, Fraction(0), name)


def is_broken(value):
    """Whether the value is a number that is not whole."""
    return value[0] == 0 and value[1].denominator != 1


def show_value(value):
    if value[0] == 0:
        return str(value[1])
    return value[2]


def show_fact(relation, values):
    if not values:
        return relation
    return relation + "(" + ", ".join([show_value(v) for v in values]) + ")"


def source_note(sources):
    """What is printed after a fact for its sources."""
    if sources:
        return ", from " + ", ".join(sources)
    return ""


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
        if self.op in PRODUCT_OPS:
            return 2
        return 3

    def show_operand(self, binding, is_split):
        """The text next to an operator, in parentheses if it would be split without them."""
        text = self.show(binding)
        if self.op == "var" and self.name in binding and is_broken(binding[self.name]):
            is_split = True
        if is_split:
            return "(" + text + ")"
        return text

    def show(self, binding):
        if self.op == "num":
            return str(self.number)
        if self.op == "var":
            if self.name in binding:
                return show_value(binding[self.name])
            return self.name
        left = self.left.show_operand(binding, self.left.rank() < self.rank())
        right = self.right.show_operand(binding, self.right.rank() <= self.rank())
        return left + " " + self.op + " " + right

    def variables(self, found):
        if self.op == "var":
            found.append(self.name)
        elif self.op != "num":
            self.left.variables(found)
            self.right.variables(found)

    def evaluate(self, binding):
        """The number, or None if the calculation cannot be done."""
        if self.op == "num":
            return Fraction(self.number)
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
            elif self.op == "div":
                result = Fraction(a // b)
            else:
                result = a % b
        if abs(result) > MAX_NUMBER or result.denominator > MAX_NUMBER:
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
            return Term("var", number_value(Fraction(0)), token.text)
        if token.kind == "any" and allow_any:
            self.take()
            return Term("any", number_value(Fraction(0)), "")
        if token.text == "-":
            self.take()
            return Term("const", number_value(-self.fraction()), "")
        self.fail()

    def fraction(self):
        """NUMBER or NUMBER / NUMBER"""
        top = self.number()
        if not self.accept("/"):
            return Fraction(top)
        column = self.peek().column
        bottom = self.number()
        if bottom == 0:
            raise CommandError(f"column {column}: division by zero")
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
        """The names of "from NAME, NAME, ..." as typed, or none if there is no from."""
        names = []
        if self.accept("from"):
            names.append(self.name())
            while self.accept(","):
                names.append(self.name())
        return names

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
            result = Expr(op, 0, "", result, self.product())
        return result

    def product(self):
        result = self.factor()
        while self.peek().text in PRODUCT_OPS:
            op = self.take().text
            result = Expr(op, 0, "", result, self.factor())
        return result

    def factor(self):
        token = self.peek()
        if token.kind == "num":
            return Expr("num", self.number(), "", None, None)
        if token.kind == "var":
            self.take()
            return Expr("var", 0, token.text, None, None)
        if self.accept("-"):
            return Expr("num", -self.number(), "", None, None)
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        self.fail()


# ---------------------------------------------------------------- facts and rules

def show_conds(conds):
    return ", ".join([c.show({}) for c in conds])


def conds_mention(conds, relation):
    return any([c.atom is not None and c.atom.relation == relation for c in conds])


class Entry:
    """What rules and nevers have in common."""

    def __init__(self, kind, number, conds):
        self.kind = kind  # one of ENTRY_KINDS
        self.number = number
        self.conds = conds
        self.variables = variables_of(conds)
        self.is_on = True
        self.label = ""  # "" for none

    def title(self):
        if self.label:
            return f"{self.kind} {self.number} ({self.label})"
        return f"{self.kind} {self.number}"

    def title_and_state(self):
        return self.title() + ("" if self.is_on else ", off")


class Rule(Entry):
    def __init__(self, number, head, conds):
        super().__init__("rule", number, conds)
        self.head = head

    def show(self):
        return f"{self.title_and_state()}: {self.head.show({})} if {show_conds(self.conds)}"

    def mentions(self, relation):
        return self.head.relation == relation or conds_mention(self.conds, relation)


class Never(Entry):
    def __init__(self, number, conds):
        super().__init__("never", number, conds)

    def show(self):
        return f"{self.title_and_state()}: {show_conds(self.conds)}"

    def mentions(self, relation):
        return conds_mention(self.conds, relation)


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
    """Proofs of facts of one model. The dict given has the sources of every given fact."""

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
            if fact in self.given:
                lines.append(margin + shown + ", given" + source_note(self.given[fact]))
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

def count_sources(facts):
    """The number of facts for every source that one of them has."""
    counts = {}
    for sources in facts.values():
        for source in sources:
            counts[source] = counts.get(source, 0) + 1
    return counts


def fits_any(atoms, fact):
    return any([a.relation == fact[0] and match(a, fact[1], {}) is not None for a in atoms])


def place_of(items, number):
    """The place of the rule or never with this number in the list, or -1."""
    for i, item in enumerate(items):
        if item.number == number:
            return i
    return -1


class Snapshot:
    """Everything that a guarded command can change, as it was before."""

    def __init__(self, database):
        self.arity = dict(database.arity)
        self.given = dict(database.given)
        self.bin = dict(database.bin)
        self.rules = list(database.rules)
        self.nevers = list(database.nevers)
        self.dropped_rules = list(database.dropped_rules)
        self.dropped_nevers = list(database.dropped_nevers)
        self.rules_on = [rule.is_on for rule in database.rules]
        self.nevers_on = [never.is_on for never in database.nevers]
        self.rule_count = database.rule_count
        self.never_count = database.never_count
        self.output_size = len(database.output)
        self.model = database.model()

    def put_back(self, database):
        database.arity = self.arity
        database.given = self.given
        database.bin = self.bin
        database.rules = self.rules
        database.nevers = self.nevers
        database.dropped_rules = self.dropped_rules
        database.dropped_nevers = self.dropped_nevers
        for rule, is_on in zip(self.rules, self.rules_on):
            rule.is_on = is_on
        for never, is_on in zip(self.nevers, self.nevers_on):
            never.is_on = is_on
        database.rule_count = self.rule_count
        database.never_count = self.never_count
        del database.output[self.output_size:]
        database.changed()
        database.model_cache = self.model
        database.model_valid = True


class Database:
    def __init__(self):
        self.guard_on = False
        self.arity = {}
        self.given = {}  # the sources of every given fact, a sorted list of names
        self.bin = {}  # removed facts and their sources, in the same form
        self.rules = []  # self.rules and self.nevers are sorted by number
        self.nevers = []
        self.dropped_rules = []
        self.dropped_nevers = []
        self.rule_count = 0
        self.never_count = 0
        self.model_cache = None
        self.model_valid = False
        self.prover_cache = None
        self.output = []

    def emit(self, line):
        self.output.append(line)

    def changed(self):
        self.model_valid = False
        self.prover_cache = None

    def active_rules(self):
        return [rule for rule in self.rules if rule.is_on]

    def active_nevers(self):
        return [never for never in self.nevers if never.is_on]

    def model(self):
        if not self.model_valid:
            self.model_cache = build_model(set(self.given), self.active_rules())
            self.model_valid = True
        if self.model_cache is None:
            raise CommandError("too many facts")
        return self.model_cache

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
            self.given[fact] = sorted(set(self.given.get(fact, []) + sources))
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
        fitting = [fact for fact in self.given if fits_any(atoms, fact)]
        if sources:
            self.withdraw(fitting, sources)
        else:
            self.remove_given(fitting)

    def revoke(self, source):
        self.withdraw(self.facts_from(source), [source])

    def withdraw(self, facts, sources):
        """Take the sources away from the facts; those that lose their last one are gone."""
        gone = []
        staying = 0
        for fact in facts:
            left = [name for name in self.given[fact] if name not in sources]
            if len(left) == len(self.given[fact]):
                continue
            if left:
                self.given[fact] = left
                staying += 1
            else:
                gone.append(fact)
        self.remove_given(gone)
        if staying:
            self.emit(f"{staying} facts stay")

    def remove_given(self, gone):
        for fact in gone:
            self.bin[fact] = self.given[fact]
            del self.given[fact]
        self.changed()
        self.emit(f"{len(gone)} facts gone")

    def restore(self, parser):
        atoms = parser.atoms()
        parser.finish()
        self.check_relations(atoms, False)
        back = [fact for fact in self.bin if fits_any(atoms, fact)]
        for fact in back:
            self.given[fact] = self.bin[fact]
            del self.bin[fact]
        self.changed()
        self.emit(f"{len(back)} facts back")

    def list_bin(self):
        for fact in sorted(self.bin):
            self.emit(show_fact(fact[0], fact[1]) + source_note(self.bin[fact]))
        if self.bin:
            self.emit(f"{len(self.bin)} facts")
        else:
            self.emit("nothing in the bin")

    def empty_bin(self):
        self.emit(f"{len(self.bin)} facts lost")
        self.bin = {}

    def rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        conds = parser.conds()
        parser.finish()
        atoms = [head] + [c.atom for c in conds if c.atom is not None]
        added = self.check_relations(atoms, True)
        known = self.check_known(conds)
        for term in head.terms:
            if term.kind == "any" or (term.kind == "var" and term.name not in known):
                raise CommandError(f"{term.show({})} is not known")
        rule = Rule(self.rule_count + 1, head, conds)
        self.check_layers(rule)
        self.arity.update(added)
        self.rule_count += 1
        self.rules.append(rule)
        self.changed()
        self.emit(f"rule {self.rule_count}")

    def check_layers(self, rule):
        """Check that the rule is possible with those that are there, on or off."""
        if compute_layers(self.rules + [rule]) is None:
            raise CommandError(f"{rule.head.relation} depends on its own negation")

    def never(self, parser):
        conds = parser.conds()
        parser.finish()
        added = self.check_relations([c.atom for c in conds if c.atom is not None], True)
        self.check_known(conds)
        self.arity.update(added)
        self.never_count += 1
        self.nevers.append(Never(self.never_count, conds))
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
        self.check_relations([c.atom for c in conds if c.atom is not None], False)
        self.check_known(conds)
        self.emit_answers(conds, self.model())

    def suppose(self, parser):
        atoms = parser.atoms()
        parser.expect("then")
        conds = parser.conds()
        parser.finish()
        self.check_relations(atoms + [c.atom for c in conds if c.atom is not None], False)
        self.check_ground(atoms)
        self.check_known(conds)
        model = build_model(set(self.given).union(self.ground_facts(atoms)), self.active_rules())
        if model is None:
            raise CommandError("too many facts")
        breaches = []
        if self.guard_on:
            nevers = self.active_nevers()
            breaches = self.breaches(model, self.model(), [never.number for never in nevers])
        self.emit_answers(conds, model)
        for breach in breaches:
            self.emit(breach)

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
        self.check_relations([c.atom for c in conds if c.atom is not None], False)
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

    def choose(self, arguments):
        """The rules and the nevers meant by the fields LABEL, rule N or never N."""
        if len(arguments) == 1:
            return self.choose_label(label_field(arguments[0]))
        kind, number = entry_fields(arguments)
        return self.choose_number(kind, number)

    def choose_label(self, label):
        rules = [rule for rule in self.rules if rule.label == label]
        nevers = [never for never in self.nevers if never.label == label]
        if not rules and not nevers:
            raise CommandError(f"no label {label}")
        return rules, nevers

    def choose_number(self, kind, number):
        rules = [rule for rule in self.rules if kind == "rule" and rule.number == number]
        nevers = [never for never in self.nevers if kind == "never" and never.number == number]
        if not rules and not nevers:
            raise CommandError(f"no {kind} {number}")
        return rules, nevers

    def drop(self, arguments):
        rules, nevers = self.choose(arguments)
        for rule in rules:
            self.dropped_rules.append(self.rules.pop(place_of(self.rules, rule.number)))
        for never in nevers:
            self.dropped_nevers.append(self.nevers.pop(place_of(self.nevers, never.number)))
        self.changed()
        if len(arguments) == 1:
            self.emit(f"{len(rules) + len(nevers)} dropped")

    def switch(self, arguments, is_on):
        rules, nevers = self.choose(arguments)
        switched = 0
        for entry in rules + nevers:
            if entry.is_on != is_on:
                entry.is_on = is_on
                switched += 1
        self.changed()
        self.emit(f"{switched} switched {'on' if is_on else 'off'}")

    def label(self, arguments):
        kind, number = entry_fields(arguments[:2])
        label = "" if arguments[2] == "-" else label_field(arguments[2])
        rules, nevers = self.choose_number(kind, number)
        for entry in rules + nevers:
            entry.label = label

    def list_labels(self):
        titles = {}
        for entry in self.rules + self.nevers:
            if entry.label:
                titles.setdefault(entry.label, []).append(f"{entry.kind} {entry.number}")
        if not titles:
            self.emit("no labels")
        for label in sorted(titles):
            self.emit(f"{label}: " + ", ".join(titles[label]))

    def undrop(self, kind, number):
        if place_of(self.rules if kind == "rule" else self.nevers, number) >= 0:
            raise CommandError(f"{kind} {number} is there")
        place = place_of(self.dropped_rules if kind == "rule" else self.dropped_nevers, number)
        if place < 0:
            raise CommandError(f"no {kind} {number}")
        if kind == "rule":
            self.check_layers(self.dropped_rules[place])
            self.rules.append(self.dropped_rules.pop(place))
            self.rules.sort(key=lambda rule: rule.number)
            self.changed()
        else:
            self.nevers.append(self.dropped_nevers.pop(place))
            self.nevers.sort(key=lambda never: never.number)
        self.emit(f"{kind} {number} is back")

    def list_facts(self, relation):
        if relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        facts = sorted(self.model().by_relation.get(relation, []))
        for fact in facts:
            suffix = ", given" + source_note(self.given[fact]) if fact in self.given else ""
            self.emit(show_fact(fact[0], fact[1]) + suffix)
        self.emit(f"{len(facts)} facts")

    def facts_from(self, source):
        """All given facts with this source, sorted; there must be one."""
        facts = sorted([fact for fact in self.given if source in self.given[fact]])
        if not facts:
            raise CommandError(f"no source {source}")
        return facts

    def list_source(self, source):
        facts = self.facts_from(source)
        for fact in facts:
            others = [name for name in self.given[fact] if name != source]
            note = ", also from " + ", ".join(others) if others else ""
            self.emit(show_fact(fact[0], fact[1]) + note)
        self.emit(f"{len(facts)} facts")

    def facts_only_from(self, source):
        """All given facts that have no other source than this one."""
        return [fact for fact in self.given if self.given[fact] == [source]]

    def list_sources(self):
        counts = count_sources(self.given)
        if not counts:
            self.emit("no sources")
        for source in sorted(counts):
            alone = len(self.facts_only_from(source))
            self.emit(f"{source}: {counts[source]} facts, {alone} alone")

    def list_rules(self, relation):
        """List the rules and nevers with this relation, or all if it is ""."""
        if relation and relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        lines = [rule.show() for rule in self.rules
                 if not relation or rule.mentions(relation)]
        lines += [never.show() for never in self.nevers
                  if not relation or never.mentions(relation)]
        if not lines:
            self.emit("no rules")
        for line in lines:
            self.emit(line)

    def switch_guard(self, is_on):
        if is_on:
            model = self.model()
            broken = [never for never in self.active_nevers()
                      if self.answers(never.conds, never.variables, model)]
            self.emit(f"guard on, {len(broken)} broken")
        else:
            self.emit("guard off")
        self.guard_on = is_on

    def breaches(self, model, old_model, old_numbers):
        """Lines for the answers that the active nevers have in the model, but had not before.

        Before, the nevers with the old numbers were active, in the old model.
        """
        lines = []
        for never in self.active_nevers():
            found = self.answers(never.conds, never.variables, model)
            if found and never.number in old_numbers:
                before = set(self.answers(never.conds, never.variables, old_model))
                found = [values for values in found if values not in before]
            for values in found:
                line = f"{never.title()} would be broken"
                if never.variables:
                    line += ": " + self.show_answer(never.variables, values)
                lines.append(line)
        return lines

    def run_guarded(self, line, command, arguments):
        """Run the command, but take it back if it breaks something."""
        old = Snapshot(self)
        old_numbers = [never.number for never in self.active_nevers()]
        self.run_command(line, command, arguments)
        try:
            breaches = self.breaches(self.model(), old.model, old_numbers)
            if breaches:
                raise CommandError(breaches[0])
        except CommandError:
            old.put_back(self)
            raise

    def check(self):
        model = self.model()
        if not self.nevers:
            self.emit("nothing to check")
        for never in self.nevers:
            if not never.is_on:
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

    def audit(self):
        model = self.model()
        lines = self.audit_sources(model) + self.audit_rules(model) + self.audit_nevers(model)
        dropped = [r.title() for r in sorted(self.dropped_rules, key=lambda rule: rule.number)]
        dropped += [n.title() for n in sorted(self.dropped_nevers, key=lambda never: never.number)]
        if dropped:
            lines.append("dropped: " + ", ".join(dropped))
        if not lines:
            self.emit("nothing to report")
        for line in lines:
            self.emit(line)

    def audit_sources(self, model):
        given = count_sources(self.given)
        binned = count_sources(self.bin)
        lines = []
        for source in sorted(set(given).union(set(binned))):
            alone = self.facts_only_from(source)
            lost = self.lost_without(alone, model)
            share = Fraction(len(alone), max(len(self.given), 1))
            lines.append(f"{source}: {given.get(source, 0)} given, {len(alone)} alone, "
                         f"{binned.get(source, 0)} in the bin, {lost} would go, share {share}")
        return lines

    def lost_without(self, facts, model):
        """How many derived facts of the model need these given facts."""
        if not facts:
            return 0
        smaller = build_model(set(self.given).difference(set(facts)), self.active_rules())
        if smaller is None:
            raise CommandError("too many facts")
        return len([f for f in model.facts if f not in self.given and f not in smaller.facts])

    def audit_rules(self, model):
        derived_by = {}  # for every active rule by number
        rule_counts = {}  # for every derived fact, how many rules give it
        for rule in self.active_rules():
            facts = set()
            for binding in solve(rule.conds, 0, {}, model, None, -1, model):
                fact = head_fact(rule, binding)
                if fact not in self.given:
                    facts.add(fact)
            derived_by[rule.number] = facts
            for fact in facts:
                rule_counts[fact] = rule_counts.get(fact, 0) + 1
        lines = []
        for rule in self.rules:
            if rule.is_on:
                facts = derived_by[rule.number]
                only = len([fact for fact in facts if rule_counts[fact] == 1])
                lines.append(f"{rule.title()}: {len(facts)} facts, {only} only by it")
            else:
                lines.append(f"{rule.title()}: off")
        return lines

    def audit_nevers(self, model):
        lines = []
        for never in self.nevers:
            if never.is_on:
                found = self.answers(never.conds, never.variables, model)
                lines.append(f"{never.title()}: {len(found)} answers")
            else:
                lines.append(f"{never.title()}: off")
        return lines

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
        arguments = fields[1:]
        if self.guard_on and command in GUARDED_COMMANDS:
            self.run_guarded(line, command, arguments)
        else:
            self.run_command(line, command, arguments)

    def run_command(self, line, command, arguments):
        if command in TEXT_COMMANDS:
            if not arguments:
                raise CommandError("wrong number of fields")
            start = line.index(command) + len(command)
            self.run_text(command, Parser(tokenize(line, start)))
            return
        if command not in FIELD_COUNTS:
            raise CommandError(f"unknown command {command}")
        least, most = FIELD_COUNTS[command]
        if len(arguments) < least or len(arguments) > most:
            raise CommandError("wrong number of fields")
        if command == "drop":
            self.drop(arguments)
        elif command == "undrop":
            kind, number = entry_fields(arguments)
            self.undrop(kind, number)
        elif command in ("off", "on"):
            self.switch(arguments, command == "on")
        elif command == "label":
            self.label(arguments)
        elif command == "labels":
            self.list_labels()
        elif command == "facts":
            self.list_facts(name_field(arguments[0]))
        elif command == "source":
            self.list_source(name_field(arguments[0]))
        elif command == "sources":
            self.list_sources()
        elif command == "revoke":
            self.revoke(name_field(arguments[0]))
        elif command == "rules":
            self.list_rules(name_field(arguments[0]) if arguments else "")
        elif command == "bin":
            self.list_bin()
        elif command == "empty":
            self.empty_bin()
        elif command == "audit":
            self.audit()
        elif command == "guard":
            if arguments[0] not in ("on", "off"):
                raise CommandError(f"bad field {arguments[0]}")
            self.switch_guard(arguments[0] == "on")
        elif command == "check":
            self.check()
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
    if text in ENTRY_KINDS:
        raise CommandError(f"bad field {text}")
    return name_field(text)


def entry_fields(fields):
    """The kind and the number of the fields rule N or never N."""
    kind, text = fields
    if kind not in ENTRY_KINDS:
        raise CommandError(f"bad field {kind}")
    digits = text.lstrip("0")
    if not text.isdigit() or len(digits) > 4 or not digits:
        raise CommandError(f"bad field {text}")
    return kind, int(digits)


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
