"""Fill templates with data."""
import re
import sys

LIMIT = 999999999999
LONGEST = 10000
MOST_CALLS = 40
MOST_STEPS = 100000
RESERVED = ("and", "or", "not", "in")
NOTHING = None


class Problem(Exception):
    """An error message for one line; line 0 stands for the line of the command."""

    def __init__(self, text, line=0):
        super().__init__(text)
        self.text = text
        self.line = line


def is_name(word):
    return re.fullmatch(r"[a-z][a-z0-9_]*", word) is not None and word not in RESERVED


def convert(text):
    if re.fullmatch(r"0|-?[1-9][0-9]{0,11}", text):
        return int(text)
    return text


# ------------------------------------------------------------ values
def kind(value):
    if value is NOTHING:
        return "nothing"
    return {int: "number", str: "text", list: "list", dict: "record"}[type(value)]


def written(value):
    if value is NOTHING:
        return "nothing"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return '"%s"' % value
    if isinstance(value, list):
        return "[%s]" % ", ".join(map(written, value))
    return "{%s}" % ", ".join("%s: %s" % (k, written(v)) for k, v in value.items())


def need(value, kinds, who):
    if kind(value) not in kinds.split():
        raise Problem("%s cannot take %s" % (who, kind(value)))
    return value


def as_text(value, who):
    return str(need(value, "number text", who))


def in_range(number):
    if abs(number) > LIMIT:
        raise Problem("number too large")
    return number


def not_long(text):
    if len(text) > LONGEST:
        raise Problem("text too long")
    return text


def order(value):
    return (0, value, "") if isinstance(value, int) else (1, 0, value)


# ----------------------------------------------------------- filters
def f_sort(value, who="sort"):
    need(value, "list", who)
    for item in value:
        need(item, "number text", who)
    return sorted(value, key=order)


def f_sum(value):
    for item in need(value, "list", "sum"):
        need(item, "number", "sum")
    return in_range(sum(value))


def f_money(value):
    need(value, "number", "money")
    whole, rest = divmod(abs(value), 100)
    return "%s%s.%02d" % ("-" if value < 0 else "", format(whole, ","), rest)


def f_pad(value, width, who="pad"):
    text = as_text(value, who)
    need(width, "number", who)
    if max(width, len(text)) > LONGEST:
        raise Problem("text too long")
    return text.ljust(width) if who == "pad" else text.rjust(width)


def f_cut(value, width):
    return as_text(value, "cut")[:max(0, need(width, "number", "cut"))]


def f_join(value, between):
    need(value, "list", "join")
    between = as_text(between, "join")
    return not_long(between.join([as_text(item, "join") for item in value]))


def f_split(value, between):
    text, between = as_text(value, "split"), as_text(between, "split")
    parts = text.split(between) if between else list(text)
    return [convert(part) for part in parts]


def f_replace(value, old, new):
    text, old, new = (as_text(item, "replace") for item in (value, old, new))
    return not_long(text.replace(old, new)) if old else text


def records(value, key, who):
    need(value, "list", who)
    key = as_text(key, who)
    for item in value:
        need(item, "record", who)
    return key


def f_by(value, key):
    key = records(value, key, "by")
    for item in value:
        need(item.get(key), "number text", "by")
    return sorted(value, key=lambda item: order(item[key]))


def f_pick(value, key):
    key = records(value, key, "pick")
    return [item[key] for item in value if key in item]


def f_where(value, key, wanted):
    key = records(value, key, "where")
    return [item for item in value if item.get(key) == wanted]


def f_group(value, key):
    key = records(value, key, "group")
    groups = {}
    for item in value:
        part = need(item.get(key), "number text", "group")
        groups.setdefault(part, []).append(item)
    return [{"key": part, "items": items} for part, items in groups.items()]


def ends(who, spot):
    def chosen(value):
        need(value, "list", who)
        return value[spot] if value else NOTHING
    return chosen


def extreme(who, spot):
    def chosen(value):
        ranked = f_sort(value, who)
        return ranked[spot] if ranked else NOTHING
    return chosen

FILTERS = {
    "upper": (0, lambda v: as_text(v, "upper").upper()),
    "lower": (0, lambda v: as_text(v, "lower").lower()),
    "size": (0, lambda v: len(str(v)) if isinstance(v, int) else len(need(v, "text list record", "size"))),
    "money": (0, f_money),
    "first": (0, ends("first", 0)), "last": (0, ends("last", -1)),
    "sort": (0, f_sort), "sum": (0, f_sum),
    "min": (0, extreme("min", 0)), "max": (0, extreme("max", -1)),
    "keys": (0, lambda v: list(need(v, "record", "keys"))),
    "pad": (1, f_pad), "right": (1, lambda v, n: f_pad(v, n, "right")), "cut": (1, f_cut),
    "join": (1, f_join), "split": (1, f_split), "by": (1, f_by), "pick": (1, f_pick), "group": (1, f_group),
    "default": (1, lambda v, other: other if v is NOTHING else v), "where": (2, f_where), "replace": (2, f_replace),
}


# ------------------------------------------------------- expressions
# Expressions are tuples: ("value", v) ("name", n) ("dot", e, key) ("index", e, e)
# ("minus", e) ("not", e) ("two", sign, e, e) ("filter", e, name, args)
LEVELS = [("or",), ("and",), ("not",), ("=", "!=", "<", "<=", ">", ">=", "in"), ("&",), ("+", "-"), ("*", "/", "%")]
LEVEL_OF = {sign: k + 1 for k, signs in enumerate(LEVELS) for sign in signs}
TOKEN = re.compile(r' *(?:([0-9]+)|"([^"]*)"|([a-z][a-z0-9_]*)|(!=|<=|>=|[()\[\],.|=<>+*/%&-]))')


def cut_tokens(text, column):
    """(kind, value, column, as typed) for every token, with the end as the last."""
    tokens, spot = [], 0
    text = text.rstrip(" ")
    while spot < len(text):
        found = TOKEN.match(text, spot)
        if not found:
            rest = text[spot:].lstrip(" ")
            place = column + len(text) - len(rest)
            raise Problem("column %d: %s" % (place, "text without end" if rest[0] == '"' else "unexpected character " + rest[0]))
        typed = found.group().lstrip(" ")
        place = column + found.end() - len(typed)
        number, string, word, _ = found.groups()
        if number is not None:
            if int(number) > LIMIT:
                raise Problem("column %d: number too large" % place)
            tokens.append(("number", int(number), place, typed))
        elif string is not None:
            tokens.append(("text", string, place, typed))
        elif word is not None and word not in RESERVED:
            tokens.append(("name", word, place, typed))
        else:
            tokens.append((typed, typed, place, typed))
        spot = found.end()
    return tokens + [("end", None, column + len(text), "")]


class Reader:
    def __init__(self, text, column):
        self.tokens = cut_tokens(text, column)
        self.spot = 0

    def unexpected(self):
        _, _, column, typed = self.tokens[self.spot]
        raise Problem("column %d: unexpected %s" % (column, typed or "end"))

    def next_is(self, *kinds):
        return self.tokens[self.spot][0] in kinds

    def take(self, *kinds):
        if not self.next_is(*kinds):
            self.unexpected()
        self.spot += 1
        return self.tokens[self.spot - 1][1]

    def skip(self, token):
        if self.next_is(token):
            self.spot += 1
            return True
        return False

    def full(self):
        left = self.level(1)
        while self.skip("|"):
            _, name, column, _ = self.tokens[self.spot]
            self.take("name")
            if name not in FILTERS:
                raise Problem("column %d: unknown filter %s" % (column, name))
            left = ("filter", left, name, tuple(self.primary() for _ in range(FILTERS[name][0])))
        return left

    def level(self, number):
        if number > len(LEVELS):
            if self.skip("-"):
                return ("minus", self.level(number))
            return self.primary()
        signs = LEVELS[number - 1]
        if signs == ("not",):
            if self.skip("not"):
                return ("not", self.level(number))
            return self.level(number + 1)
        left = self.level(number + 1)
        while self.next_is(*signs):
            sign = self.take(*signs)
            left = ("two", sign, left, self.level(number + 1))
            if "=" in signs:
                break
        return left

    def primary(self):
        if self.skip("("):
            inner = self.full()
            self.take(")")
        elif self.next_is("name"):
            inner = ("name", self.take("name"))
        else:
            inner = ("value", self.take("number", "text"))
        while self.next_is(".", "["):
            if self.skip("."):
                inner = ("dot", inner, self.take("name"))
            else:
                self.take("[")
                inner = ("index", inner, self.full())
                self.take("]")
        return inner

    def several(self):
        result = [self.full()]
        while self.skip(","):
            result.append(self.full())
        return result

    def done(self):
        if not self.next_is("end"):
            self.unexpected()


def read_expression(text, column):
    reader = Reader(text, column)
    result = reader.full()
    reader.done()
    return result


def binding(e):
    if e[0] == "filter":
        return 0
    if e[0] == "two":
        return LEVEL_OF[e[1]]
    return {"not": 3, "minus": 8}.get(e[0], 9)


def show(e, least=0):
    word = e[0]
    if word == "value":
        text = written(e[1])
    elif word == "name":
        text = e[1]
    elif word == "dot":
        text = "%s.%s" % (show(e[1], 9), e[2])
    elif word == "index":
        text = "%s[%s]" % (show(e[1], 9), show(e[2]))
    elif word == "minus":
        text = "-" + show(e[1], 8)
    elif word == "not":
        text = "not " + show(e[1], 3)
    elif word == "filter":
        text = " ".join(["%s | %s" % (show(e[1]), e[2])] + [show(a, 9) for a in e[3]])
    else:
        level = LEVEL_OF[e[1]]
        text = "%s %s %s" % (show(e[2], level + (level == 4)), e[1], show(e[3], level + 1))
    return "(%s)" % text if binding(e) < least else text


def calculate(sign, a, b):
    if sign in ("=", "!="):
        return int((a == b) == (sign == "="))
    if sign == "&":
        return not_long(as_text(a, sign) + as_text(b, sign))
    if sign == "in":
        need(b, "text list record", sign)
        if isinstance(b, list):
            return int(a in b)
        return int(as_text(a, sign) in b)
    if sign in ("<", "<=", ">", ">="):
        need(a, "number text", sign)
        need(b, kind(a), sign)
        return int({"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[sign])
    need(a, "number", sign)
    need(b, "number", sign)
    if sign in "/%":
        if b == 0:
            raise Problem("division by zero")
        return a // b if sign == "/" else a % b
    return in_range({"+": a + b, "-": a - b, "*": a * b}[sign])


def evaluate(e, local, world):
    word = e[0]
    if word == "value":
        return e[1]
    if word == "name":
        return local[e[1]] if e[1] in local else world.get(e[1])
    if word == "two" and e[1] in ("and", "or"):
        left = evaluate(e[2], local, world)
        return evaluate(e[3], local, world) if bool(left) == (e[1] == "and") else left
    if word == "two":
        left = evaluate(e[2], local, world)
        return calculate(e[1], left, evaluate(e[3], local, world))
    value = evaluate(e[1], local, world)
    if word == "not":
        return int(not value)
    if word == "minus":
        return -need(value, "number", "-")
    if word == "dot":
        return NOTHING if value is NOTHING else need(value, "record", ".").get(e[2])
    if word == "index":
        spot = evaluate(e[2], local, world)
        if value is NOTHING:
            return value
        if isinstance(need(value, "list record", "[]"), list):
            need(spot, "number", "[]")
            return value[spot - 1] if 1 <= spot <= len(value) else NOTHING
        return value.get(as_text(spot, "[]"))
    return FILTERS[e[2]][1](value, *[evaluate(a, local, world) for a in e[3]])


# --------------------------------------------------------- templates
class Part:
    """One line of a template; the parts inside it are in one or two branches."""

    def __init__(self, word, line):
        self.word, self.line = word, line
        self.pieces = []       # of a text line: texts and expressions
        self.names = []        # assigned, or the called template
        self.values = []       # expressions
        self.branches = []     # lists of parts, the second one after else


class Template:
    def __init__(self, name, params):
        """params: words as in the command, NAME or NAME=TEXT."""
        self.name, self.words, self.parts = name, params, []
        self.params = [word.partition("=")[0] for word in params]
        self.defaults = [convert(word.partition("=")[2]) for word in params if "=" in word]

    def variables(self, values):
        """The variables at the beginning; values may be fewer than the params."""
        most, optional = len(self.params), len(self.defaults)
        if not most - optional <= len(values) <= most:
            wanted = "%d to %d" % (most - optional, most) if optional else str(most)
            raise Problem("%s takes %s values" % (self.name, wanted))
        missing = most - len(values)
        return dict(zip(self.params, values + self.defaults[optional - missing:]))

    def called(self):
        """The names in the calls of this template."""
        names, todo = set(), list(self.parts)
        while todo:
            part = todo.pop()
            if part.word == "call":
                names.update(part.names)
            for branch in part.branches:
                todo += branch
        return names


def read_text_line(text, column):
    pieces, spot = [], 0
    while spot < len(text):
        if text[spot:spot + 2] in ("{{", "}}"):
            pieces.append(text[spot])
            spot += 2
        elif text[spot] == "{":
            close = text.find("}", spot)
            if close < 0:
                raise Problem("column %d: { without }" % (column + spot))
            pieces.append(read_expression(text[spot + 1:close], column + spot + 1))
            spot = close + 1
        elif text[spot] == "}":
            raise Problem("column %d: } without {" % (column + spot))
        else:
            pieces.append(text[spot])
            spot += 1
    return pieces


def read_statement(part, text, column):
    """What follows the word of a statement."""
    word, reader = part.word, Reader(text, column)
    if word == "for":
        part.names.append(reader.take("name"))
        if reader.skip(","):
            part.names.append(reader.take("name"))
        reader.take("in")
    elif word == "let":
        part.names.append(reader.take("name"))
        reader.take("=")
    elif word == "call":
        part.names.append(reader.take("name"))
        if not reader.next_is("end"):
            read_with(reader, part)
    if word not in ("else", "end", "call", "skip", "leave"):
        part.values.append(reader.full())
    reader.done()


def read_with(reader, part):
    if not (reader.next_is("name") and reader.tokens[reader.spot][1] == "with"):
        reader.unexpected()
    reader.take("name")
    part.values += reader.several()


def read_template(template, block):
    """Reads the lines of a block; gives the errors as (line, text)."""
    errors, stack, parts = [], [], template.parts
    for number, raw in block:
        text = raw.strip(" ")
        column = len(raw) - len(raw.lstrip(" ")) + 1
        part = Part("text", number)
        try:
            if text[0] != "%":
                parts.append(part)
                part.pieces = read_text_line(text, column)
                continue
            found = re.match(r"% *([^ ]*)", text)
            word = part.word = found.group(1)
            if word not in ("for", "if", "else", "end", "let", "call", "prefix", "join", "skip", "leave"):
                raise Problem("unknown statement %s" % word if word else "empty statement")
            if word in ("else", "end"):
                if not stack:
                    raise Problem("%s does not fit here" % word)
                owner = stack[-1][0]
                if word != "end" and (owner.word not in ("for", "if") or stack[-1][1]):
                    raise Problem("%s does not fit here" % word)
                if word == "end":
                    stack.pop()
                    parts = (stack[-1][0].branches[-1]) if stack else template.parts
                else:
                    owner.branches.append([])
                    parts = owner.branches[-1]
                    stack[-1][1] = True
                read_statement(part, text[found.end():], column + found.end())
                continue
            if word in ("skip", "leave") and not any(owner.word == "for" and not other for owner, other in stack):
                raise Problem("%s does not fit here" % word)
            parts.append(part)
            if word in ("for", "if", "prefix", "join"):
                part.branches.append([])
                stack.append([part, False])
                parts = part.branches[0]
            read_statement(part, text[found.end():], column + found.end())
        except Problem as problem:
            errors.append((number, problem.text))
    return errors + [(part.line, "%s is not ended" % part.word) for part, _ in stack]


def listing(parts, depth):
    result = []
    for part in parts:
        values = ", ".join(show(e) for e in part.values)
        if part.word == "text":
            text = "".join("{%s}" % show(p) if isinstance(p, tuple) else p * 2 if p in "{}" else p for p in part.pieces)
        elif part.word == "for":
            text = "%% for %s in %s" % (", ".join(part.names), values)
        elif part.word == "let":
            text = "%% let %s = %s" % (part.names[0], values)
        elif part.word == "call":
            text = "%% call %s" % part.names[0] + (" with " + values if values else "")
        elif part.word in ("skip", "leave"):
            text = "% " + part.word
        else:
            text = "%% %s %s" % (part.word, values)
        result.append("  " * depth + text)
        for number, inner in enumerate(part.branches):
            if number:
                result.append("  " * depth + "% else")
            result += listing(inner, depth + 1)
        if part.branches:
            result.append("  " * depth + "% end")
    return result


class Rendering:
    def __init__(self, templates, world):
        self.templates, self.world = templates, world
        self.steps = 0
        self.depth = 0
        self.leaving = None    # skip or leave, while it looks for its for

    def call(self, name, values):
        template = self.templates.get(name)
        if template is None:
            raise Problem("no template " + name)
        local = template.variables(values)
        if self.depth == MOST_CALLS:
            raise Problem("calls nested too deep")
        self.depth += 1
        lines = self.body(template.parts, local)
        self.depth -= 1
        return lines

    def body(self, parts, local):
        lines = []
        for part in parts:
            if self.leaving:
                break
            try:
                self.steps += 1
                if self.steps > MOST_STEPS:
                    raise Problem("too many steps")
                lines += self.one(part, local)
            except Problem as problem:
                problem.line = problem.line or part.line
                raise
        return lines

    def one(self, part, local):
        word = part.word
        if word == "text":
            return [not_long("".join(as_text(evaluate(p, local, self.world), "insertion") if isinstance(p, tuple) else p
                                     for p in part.pieces))]
        values = [evaluate(e, local, self.world) for e in part.values]
        if word == "let":
            local[part.names[0]] = values[0]
            return []
        if word in ("skip", "leave"):
            self.leaving = word
            return []
        if word == "call":
            return self.call(part.names[0], values)
        if word == "if":
            branch = 0 if values[0] else 1
            return self.body(part.branches[branch], local) if branch < len(part.branches) else []
        if word == "for":
            return self.loop(part, values[0], local)
        mark = as_text(values[0], word)
        lines = self.body(part.branches[0], local)
        if word == "prefix":
            return [not_long(mark + line) for line in lines]
        return [not_long(mark.join(lines))] if lines else []

    def loop(self, part, value, local):
        need(value, "list record", "for")
        pairs = list(value.items()) if isinstance(value, dict) else list(enumerate(value, 1))
        if not pairs and len(part.branches) > 1:
            return self.body(part.branches[1], local)
        lines = []
        for key, item in pairs:
            local[part.names[0]] = item
            if len(part.names) > 1:
                local[part.names[1]] = key
            lines += self.body(part.branches[0], local)
            how, self.leaving = self.leaving, None
            if how == "leave":
                break
        return lines


# -------------------------------------------------------------- data
def read_data(block):
    """The record in a data block and the number of its texts and numbers."""
    top, count = {}, 0
    stack = [top]
    for number, raw in block:
        text, here = raw.strip(" "), stack[-1]
        if len(stack) > 1 and text == ("]" if isinstance(here, list) else "}"):
            stack.pop()
            continue
        found = re.match(r"- *(.*)|([a-z][a-z0-9_]*): *(.*)", text)
        if not found or isinstance(here, list) != (found.group(2) is None) or (found.group(2) and not is_name(found.group(2))):
            raise Problem("bad line", number)
        key = found.group(2)
        rest = found.group(1) if key is None else found.group(3)
        if key is not None and key in here:
            raise Problem("%s is there twice" % key, number)
        value = [] if rest == "[" else {} if rest == "{" else convert(rest)
        if key is None:
            here.append(value)
        else:
            here[key] = value
        if rest in ("[", "{"):
            stack.append(value)
        else:
            count += 1
    if len(stack) > 1:
        raise Problem("%d parts are open" % (len(stack) - 1))
    return top, count


class Program:
    def __init__(self, text):
        self.lines = text.split("\n")
        self.out = []
        self.world = {}
        self.templates = {}

    def say(self, text):
        self.out.append(text)

    def error(self, line, text):
        self.say("line %d: %s" % (line, text))

    def run(self):
        spot = 0
        while spot < len(self.lines):
            number, raw = spot + 1, self.lines[spot]
            spot += 1
            words = raw.split()
            if not words or words[0][0] == "#":
                continue
            block, ended = [], True
            if words[0] in ("data", "template"):
                ended = False
                while spot < len(self.lines) and not ended:
                    inner = self.lines[spot]
                    spot += 1
                    ended = inner.strip() == "end"
                    if not ended and inner.strip() and inner.strip()[0] != "#":
                        block.append((spot, inner))
            try:
                self.command(words, raw, block, ended, number)
            except Problem as problem:
                self.error(problem.line or number, problem.text)

    def command(self, words, raw, block, ended, number):
        word, fields = words[0], words[1:]
        forms = {"data": (1, 1), "set": (2, 999), "drop": (1, 1), "print": (1, 999), "template": (1, 999), "render": (1, 999),
                 "show": (1, 1), "calls": (1, 1)}
        if word not in forms:
            raise Problem("unknown command " + word)
        if not forms[word][0] <= len(fields) <= forms[word][1] or (word == "render" and len(fields) == 2):
            raise Problem("wrong number of fields")
        check = {"set": 1, "print": 0, "render": 2}.get(word, len(fields))
        for k, field in enumerate(fields[:check]):
            if word in ("set", "drop"):
                fine = self.path(field)
            elif word == "template" and k:
                fine = is_name(field.partition("=")[0])
            else:
                fine = is_name(field) if (word, k) != ("render", 1) else field == "with"
            if not fine:
                raise Problem("bad field " + field)
        rest, column = raw, 1
        for _ in range({"set": 2, "print": 1, "render": 3}.get(word, 0)):
            found = re.match(r" *[^ ]+ *", rest)
            rest, column = (rest[found.end():], column + found.end()) if found else ("", column)
        if word in ("data", "template"):
            if not ended:
                raise Problem(word + " without end")
            getattr(self, "do_" + word)(fields, block)
        elif word in ("set", "print", "render"):
            getattr(self, "do_" + word)(fields, rest.rstrip(" "), column)
        else:
            getattr(self, "do_" + word)(*fields)

    @staticmethod
    def path(field):
        """The parts of a path, or None."""
        parts = field.split(".")
        if not is_name(parts[0]):
            return None
        for k, part in enumerate(parts):
            if re.fullmatch(r"[0-9]+", part) and k:
                if not 1 <= int(part) <= 9999:
                    return None
                parts[k] = int(part)
            elif not is_name(part):
                return None
        return parts

    def find(self, parts, adding):
        """The holder of the last part of a path and its key there."""
        here, way = self.world, ""
        for k, part in enumerate(parts):
            if isinstance(here, list):
                fits, new = isinstance(part, int) and part <= len(here), isinstance(part, int) and part == len(here) + 1
                key = part - 1 if isinstance(part, int) else part
            elif isinstance(here, dict):
                fits, new, key = part in here, isinstance(part, str), part
            else:
                raise Problem("%s has no parts" % way)
            if not fits and not (adding and new and k == len(parts) - 1):
                raise Problem("%s has no part %s" % (way, part) if way else "no value %s" % part)
            if k == len(parts) - 1:
                return here, key
            here = here[key]
            way += "." * bool(way) + str(part)
        return None

    def do_data(self, fields, block):
        self.world[fields[0]], count = read_data(block)
        self.say("data %s: %d values" % (fields[0], count))

    def do_set(self, fields, rest, _):
        holder, key = self.find(self.path(fields[0]), True)
        if isinstance(holder, list) and key == len(holder):
            holder.append(convert(rest))
        else:
            holder[key] = convert(rest)

    def do_drop(self, field):
        holder, key = self.find(self.path(field), False)
        del holder[key]

    def do_print(self, _, rest, column):
        self.say(written(evaluate(read_expression(rest, column), {}, self.world)))

    def do_template(self, fields, block):
        template = Template(fields[0], fields[1:])
        for k, param in enumerate(template.params):
            if param in template.params[:k]:
                raise Problem("%s is there twice" % param)
        for k, word in enumerate(template.words[1:], 1):
            if "=" not in word and "=" in template.words[k - 1]:
                raise Problem("%s has no default" % word)
        errors = read_template(template, block)
        for line, text in errors:
            self.error(line, text)
        if not errors:
            self.templates[fields[0]] = template
            self.say("template %s: %d lines" % (fields[0], len(block)))

    def known(self, name):
        if name not in self.templates:
            raise Problem("no template " + name)
        return self.templates[name]

    def do_render(self, fields, rest, column):
        values = []
        if len(fields) > 1:
            reader = Reader(rest, column)
            values = reader.several()
            reader.done()
        self.known(fields[0]).variables(values)
        values = [evaluate(e, {}, self.world) for e in values]
        try:
            lines = Rendering(self.templates, self.world).call(fields[0], values)
        except Problem as problem:
            raise Problem("stopped at line %d: %s" % (problem.line, problem.text)) from None
        lines = [line.rstrip(" ") for line in lines if line.strip(" ")]
        self.out += lines or ["nothing to print"]

    def do_show(self, name):
        template = self.known(name)
        self.out += [" ".join(["template", name] + template.words)] + listing(template.parts, 1) + ["end"]

    def do_calls(self, name):
        names = sorted(self.known(name).called())
        texts = [other if other in self.templates else other + " (not there)" for other in names]
        self.say("%s calls %s" % (name, ", ".join(texts) or "nothing"))
        users = sorted(other for other, template in self.templates.items() if name in template.called())
        self.say("%s is called by %s" % (name, ", ".join(users) or "nothing"))


def main():
    program = Program(sys.stdin.read())
    program.run()
    if program.out:
        print("\n".join(program.out))

main()
