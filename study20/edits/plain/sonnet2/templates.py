"""Keep data and templates of texts, and fill the templates with the data."""

import sys
from typing import Callable, Optional, Union

# nothing, a number, a text, a list or a record
Value = Union[None, int, str, list["Value"], dict[str, "Value"]]

MAX_NUMBER = 999999999999
MAX_TEXT = 10000
MAX_POSITION = 9999
MAX_CALLS = 40
MAX_STEPS = 100000
RESERVED = ("and", "or", "not", "in")


class CommandError(Exception):
    """A command that cannot be done; line is 0 for the line of the command itself."""

    def __init__(self, message: str, line: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.line = line


class ValueProblem(Exception):
    """A value that cannot be calculated."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- input


class Line:
    """An input line; places in raw are the columns counted from 0."""

    def __init__(self, number: int, raw: str) -> None:
        self.number = number
        self.raw = raw.rstrip(" ")
        self.text = self.raw.lstrip(" ")
        self.indent = len(self.raw) - len(self.text)
        self.words = self.text.split()

    def is_ignored(self) -> bool:
        return self.text == "" or self.text.startswith("#")

    def word_end(self, count: int) -> int:
        """Return the place directly after the first words, as many as count says."""
        place = 0
        for word in self.words[:count]:
            place = self.raw.index(word, place) + len(word)
        return place


def is_digits(text: str) -> bool:
    return text != "" and all("0" <= c <= "9" for c in text)


def is_word_character(c: str) -> bool:
    return "a" <= c <= "z" or "0" <= c <= "9" or c == "_"


def is_name(text: str) -> bool:
    if text == "" or not "a" <= text[0] <= "z" or text in RESERVED:
        return False
    return all(is_word_character(c) for c in text)


# ---------------------------------------------------------------- values


def text_to_value(text: str) -> Value:
    """Make a number of a text that is written exactly like one."""
    digits = text[1:] if text.startswith("-") else text
    if is_digits(digits) and len(digits) <= 12:
        if digits[0] != "0" or text == "0":
            return int(text)
    return text


def kind_of(value: Value) -> str:
    if value is None:
        return "nothing"
    if isinstance(value, int):
        return "number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "list"
    return "record"


def is_true(value: Value) -> bool:
    if value is None:
        return False
    if isinstance(value, int):
        return value != 0
    return len(value) > 0


def show_value(value: Value) -> str:
    """Write a value like print does."""
    if value is None:
        return "nothing"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list):
        return "[" + ", ".join(show_value(item) for item in value) + "]"
    return "{" + ", ".join(f"{key}: {show_value(item)}" for key, item in value.items()) + "}"


def cannot_take(operator: str, value: Value) -> ValueProblem:
    return ValueProblem(f"{operator} cannot take {kind_of(value)}")


def need_text(operator: str, value: Value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    raise cannot_take(operator, value)


def need_number(operator: str, value: Value) -> int:
    if isinstance(value, int):
        return value
    raise cannot_take(operator, value)


def need_list(operator: str, value: Value) -> list[Value]:
    if isinstance(value, list):
        return value
    raise cannot_take(operator, value)


def need_record(operator: str, value: Value) -> dict[str, Value]:
    if isinstance(value, dict):
        return value
    raise cannot_take(operator, value)


def check_length(text: str) -> str:
    if len(text) > MAX_TEXT:
        raise ValueProblem("text too long")
    return text


def check_range(number: int) -> int:
    if not -MAX_NUMBER <= number <= MAX_NUMBER:
        raise ValueProblem("number too large")
    return number


# ---------------------------------------------------------------- filters


def filter_upper(value: Value, args: list[Value]) -> Value:
    return need_text("upper", value).upper()


def filter_lower(value: Value, args: list[Value]) -> Value:
    return need_text("lower", value).lower()


def filter_size(value: Value, args: list[Value]) -> Value:
    if isinstance(value, list) or isinstance(value, dict):
        return len(value)
    return len(need_text("size", value))


def filter_money(value: Value, args: list[Value]) -> Value:
    number = need_number("money", value)
    sign = "-" if number < 0 else ""
    return f"{sign}{abs(number) // 100:,}.{abs(number) % 100:02d}"


def filter_first(value: Value, args: list[Value]) -> Value:
    items = need_list("first", value)
    return items[0] if items else None


def filter_last(value: Value, args: list[Value]) -> Value:
    items = need_list("last", value)
    return items[-1] if items else None


def sort_key(name: str, value: Value) -> tuple[int, int, str]:
    """Return a key that puts numbers by size before texts in ASCII order."""
    if isinstance(value, int):
        return (0, value, "")
    return (1, 0, need_text(name, value))


def sorted_items(name: str, value: Value) -> list[Value]:
    return sorted(need_list(name, value), key=lambda item: sort_key(name, item))


def filter_sort(value: Value, args: list[Value]) -> Value:
    return sorted_items("sort", value)


def filter_min(value: Value, args: list[Value]) -> Value:
    items = sorted_items("min", value)
    return items[0] if items else None


def filter_max(value: Value, args: list[Value]) -> Value:
    items = sorted_items("max", value)
    return items[-1] if items else None


def filter_sum(value: Value, args: list[Value]) -> Value:
    numbers = [need_number("sum", item) for item in need_list("sum", value)]
    return check_range(sum(numbers))


def filter_keys(value: Value, args: list[Value]) -> Value:
    keys: list[Value] = []
    keys.extend(need_record("keys", value))
    return keys


def filled_width(name: str, arg: Value) -> int:
    width = need_number(name, arg)
    if width > MAX_TEXT:
        raise ValueProblem("text too long")
    return max(width, 0)


def filter_pad(value: Value, args: list[Value]) -> Value:
    text = need_text("pad", value)
    return text.ljust(filled_width("pad", args[0]))


def filter_right(value: Value, args: list[Value]) -> Value:
    text = need_text("right", value)
    return text.rjust(filled_width("right", args[0]))


def filter_cut(value: Value, args: list[Value]) -> Value:
    text = need_text("cut", value)
    return text[: max(need_number("cut", args[0]), 0)]


def filter_join(value: Value, args: list[Value]) -> Value:
    items = need_list("join", value)
    separator = need_text("join", args[0])
    return check_length(separator.join([need_text("join", item) for item in items]))


def filter_split(value: Value, args: list[Value]) -> Value:
    text = need_text("split", value)
    separator = need_text("split", args[0])
    pieces = list(text) if separator == "" else text.split(separator)
    return [text_to_value(piece) for piece in pieces]


def filter_replace(value: Value, args: list[Value]) -> Value:
    text = need_text("replace", value)
    old = need_text("replace", args[0])
    new = need_text("replace", args[1])
    return check_length(text.replace(old, new)) if old else text


def record_list(name: str, value: Value) -> list[dict[str, Value]]:
    return [need_record(name, item) for item in need_list(name, value)]


def filter_by(value: Value, args: list[Value]) -> Value:
    items = need_list("by", value)
    key = need_text("by", args[0])
    records = record_list("by", items)
    result: list[Value] = []
    result.extend(sorted(records, key=lambda record: sort_key("by", record.get(key))))
    return result


def filter_pick(value: Value, args: list[Value]) -> Value:
    items = need_list("pick", value)
    key = need_text("pick", args[0])
    return [record[key] for record in record_list("pick", items) if key in record]


def filter_where(value: Value, args: list[Value]) -> Value:
    items = need_list("where", value)
    key = need_text("where", args[0])
    result: list[Value] = []
    for record in record_list("where", items):
        if record.get(key) == args[1]:
            result.append(record)
    return result


def filter_group(value: Value, args: list[Value]) -> Value:
    items = need_list("group", value)
    key = need_text("group", args[0])
    members: dict[tuple[int, int, str], list[Value]] = {}
    groups: list[Value] = []
    for record in record_list("group", items):
        found = record.get(key)
        identity = sort_key("group", found)
        if identity not in members:
            members[identity] = []
            groups.append({"key": found, "items": members[identity]})
        members[identity].append(record)
    return groups


def filter_default(value: Value, args: list[Value]) -> Value:
    return args[0] if value is None else value


class Filter:
    def __init__(self, count: int, apply: Callable[[Value, list[Value]], Value]) -> None:
        self.count = count
        self.apply = apply


FILTERS = {
    "upper": Filter(0, filter_upper),
    "lower": Filter(0, filter_lower),
    "size": Filter(0, filter_size),
    "money": Filter(0, filter_money),
    "first": Filter(0, filter_first),
    "last": Filter(0, filter_last),
    "sort": Filter(0, filter_sort),
    "min": Filter(0, filter_min),
    "max": Filter(0, filter_max),
    "sum": Filter(0, filter_sum),
    "keys": Filter(0, filter_keys),
    "pad": Filter(1, filter_pad),
    "right": Filter(1, filter_right),
    "cut": Filter(1, filter_cut),
    "join": Filter(1, filter_join),
    "split": Filter(1, filter_split),
    "replace": Filter(2, filter_replace),
    "by": Filter(1, filter_by),
    "pick": Filter(1, filter_pick),
    "where": Filter(2, filter_where),
    "group": Filter(1, filter_group),
    "default": Filter(1, filter_default),
}


# ---------------------------------------------------------------- expressions

# How strongly the parts of an expression are bound, from the weakest on.
LEVEL_FILTER = 0
LEVEL_OR = 1
LEVEL_AND = 2
LEVEL_NOT = 3
LEVEL_COMPARE = 4
LEVEL_JOIN = 5
LEVEL_ADD = 6
LEVEL_MULTIPLY = 7
LEVEL_NEGATE = 8
LEVEL_PRIMARY = 9

COMPARISONS = ("=", "!=", "<", "<=", ">", ">=", "in")

LEVELS = {
    "or": LEVEL_OR,
    "and": LEVEL_AND,
    "&": LEVEL_JOIN,
    "+": LEVEL_ADD,
    "-": LEVEL_ADD,
    "*": LEVEL_MULTIPLY,
    "/": LEVEL_MULTIPLY,
    "%": LEVEL_MULTIPLY,
}


class Scope:
    """The variables of a template at work, and the global values behind them."""

    def __init__(self, global_values: dict[str, Value]) -> None:
        self.global_values = global_values
        self.variables: dict[str, Value] = {}

    def find(self, name: str) -> Value:
        if name in self.variables:
            return self.variables[name]
        return self.global_values.get(name)


class Expression:
    level = LEVEL_PRIMARY

    def evaluate(self, scope: Scope) -> Value:
        raise NotImplementedError

    def show(self) -> str:
        raise NotImplementedError

    def show_at(self, level: int) -> str:
        """Write it for a place where only parts of at least this level can stand."""
        return self.show() if self.level >= level else f"({self.show()})"


class Constant(Expression):
    """A number or a text."""

    def __init__(self, value: Value) -> None:
        self.value = value

    def evaluate(self, scope: Scope) -> Value:
        return self.value

    def show(self) -> str:
        return show_value(self.value)


class Name(Expression):
    def __init__(self, name: str) -> None:
        self.name = name

    def evaluate(self, scope: Scope) -> Value:
        return scope.find(self.name)

    def show(self) -> str:
        return self.name


class Member(Expression):
    """The value under a key: BASE.NAME"""

    def __init__(self, base: Expression, name: str) -> None:
        self.base = base
        self.name = name

    def evaluate(self, scope: Scope) -> Value:
        base = self.base.evaluate(scope)
        if base is None:
            return None
        return need_record(".", base).get(self.name)

    def show(self) -> str:
        return f"{self.base.show_at(LEVEL_PRIMARY)}.{self.name}"


class Item(Expression):
    """The value under a key or at a position: BASE[INDEX]"""

    def __init__(self, base: Expression, index: Expression) -> None:
        self.base = base
        self.index = index

    def evaluate(self, scope: Scope) -> Value:
        base = self.base.evaluate(scope)
        index = self.index.evaluate(scope)
        if base is None:
            return None
        if isinstance(base, list):
            position = need_number("[]", index)
            return base[position - 1] if 1 <= position <= len(base) else None
        return need_record("[]", base).get(need_text("[]", index))

    def show(self) -> str:
        return f"{self.base.show_at(LEVEL_PRIMARY)}[{self.index.show()}]"


class Negation(Expression):
    level = LEVEL_NEGATE

    def __init__(self, operand: Expression) -> None:
        self.operand = operand

    def evaluate(self, scope: Scope) -> Value:
        return -need_number("-", self.operand.evaluate(scope))

    def show(self) -> str:
        return f"-{self.operand.show_at(LEVEL_NEGATE)}"


class Not(Expression):
    level = LEVEL_NOT

    def __init__(self, operand: Expression) -> None:
        self.operand = operand

    def evaluate(self, scope: Scope) -> Value:
        return 0 if is_true(self.operand.evaluate(scope)) else 1

    def show(self) -> str:
        return f"not {self.operand.show_at(LEVEL_NOT)}"


class Binary(Expression):
    """Two operands with an operator between them, calculated from left to right."""

    def __init__(self, operator: str, left: Expression, right: Expression) -> None:
        self.operator = operator
        self.left = left
        self.right = right
        self.level = LEVELS[operator]

    def evaluate(self, scope: Scope) -> Value:
        left = self.left.evaluate(scope)
        if self.operator == "or":
            return left if is_true(left) else self.right.evaluate(scope)
        if self.operator == "and":
            return self.right.evaluate(scope) if is_true(left) else left
        right = self.right.evaluate(scope)
        if self.operator == "&":
            return check_length(need_text("&", left) + need_text("&", right))
        x = need_number(self.operator, left)
        y = need_number(self.operator, right)
        return check_range(calculate(self.operator, x, y))

    def show(self) -> str:
        left = self.left.show_at(self.level)
        right = self.right.show_at(self.level + 1)
        return f"{left} {self.operator} {right}"


def calculate(operator: str, x: int, y: int) -> int:
    if operator == "+":
        return x + y
    if operator == "-":
        return x - y
    if operator == "*":
        return x * y
    if y == 0:
        raise ValueProblem("division by zero")
    return x // y if operator == "/" else x % y


class Comparison(Expression):
    level = LEVEL_COMPARE

    def __init__(self, operator: str, left: Expression, right: Expression) -> None:
        self.operator = operator
        self.left = left
        self.right = right

    def evaluate(self, scope: Scope) -> Value:
        left = self.left.evaluate(scope)
        right = self.right.evaluate(scope)
        if self.operator == "=":
            result = left == right
        elif self.operator == "!=":
            result = left != right
        elif self.operator == "in":
            result = contains(right, left)
        else:
            result = is_in_order(self.operator, left, right)
        return 1 if result else 0

    def show(self) -> str:
        left = self.left.show_at(LEVEL_JOIN)
        return f"{left} {self.operator} {self.right.show_at(LEVEL_JOIN)}"


def contains(whole: Value, part: Value) -> bool:
    if isinstance(whole, list):
        return part in whole
    if isinstance(whole, dict):
        return need_text("in", part) in whole
    text = need_text("in", whole)
    return need_text("in", part) in text


def is_in_order(operator: str, left: Value, right: Value) -> bool:
    """Compare two numbers or two texts."""
    if isinstance(left, int):
        number = need_number(operator, right)
        order = (left > number) - (left < number)
    elif isinstance(left, str):
        if not isinstance(right, str):
            raise cannot_take(operator, right)
        order = (left > right) - (left < right)
    else:
        raise cannot_take(operator, left)
    if operator == "<":
        return order < 0
    if operator == "<=":
        return order <= 0
    if operator == ">":
        return order > 0
    return order >= 0


class Filtered(Expression):
    """A value given to a filter: BASE | FILTER ARG ..."""

    level = LEVEL_FILTER

    def __init__(self, base: Expression, name: str, args: list[Expression]) -> None:
        self.base = base
        self.name = name
        self.args = args

    def evaluate(self, scope: Scope) -> Value:
        value = self.base.evaluate(scope)
        args = [arg.evaluate(scope) for arg in self.args]
        return FILTERS[self.name].apply(value, args)

    def show(self) -> str:
        parts = [f"{self.base.show()} | {self.name}"]
        parts.extend(arg.show_at(LEVEL_PRIMARY) for arg in self.args)
        return " ".join(parts)


# ---------------------------------------------------------------- reading expressions

WORD = "word"
NUMBER = "number"
TEXT = "text"
SYMBOL = "symbol"
END = "end"

LONG_SYMBOLS = ("!=", "<=", ">=")
SHORT_SYMBOLS = "|=<>&+-*/%()[],."


class Token:
    def __init__(self, sort: str, text: str, column: int) -> None:
        self.sort = sort
        self.text = text
        self.column = column

    def is_symbol(self, *texts: str) -> bool:
        return self.sort == SYMBOL and self.text in texts

    def is_word(self, text: str) -> bool:
        return self.sort == WORD and self.text == text


def column_error(place: int, message: str) -> CommandError:
    return CommandError(f"column {place + 1}: {message}")


def tokenize(raw: str, start: int, stop: int) -> list[Token]:
    """Cut the part of a line from start to stop into tokens, with an END token at last."""
    tokens: list[Token] = []
    stop = max(start, len(raw[:stop].rstrip(" ")))
    place = start
    while place < stop:
        c = raw[place]
        end = place + 1
        if c == " ":
            place = end
            continue
        if "a" <= c <= "z":
            while end < stop and is_word_character(raw[end]):
                end += 1
            sort = WORD
        elif "0" <= c <= "9":
            while end < stop and "0" <= raw[end] <= "9":
                end += 1
            if int(raw[place:end]) > MAX_NUMBER:
                raise column_error(place, "number too large")
            sort = NUMBER
        elif c == '"':
            end = raw.find('"', end, stop) + 1
            if end == 0:
                raise column_error(place, "text without end")
            sort = TEXT
        elif raw[place : min(place + 2, stop)] in LONG_SYMBOLS:
            end = place + 2
            sort = SYMBOL
        elif c in SHORT_SYMBOLS:
            sort = SYMBOL
        else:
            raise column_error(place, f"unexpected character {c}")
        tokens.append(Token(sort, raw[place:end], place + 1))
        place = end
    tokens.append(Token(END, "end", stop + 1))
    return tokens


class Parser:
    """Reads expressions, and the other parts of statements, from tokens."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.place = 0

    def peek(self) -> Token:
        return self.tokens[self.place]

    def advance(self) -> Token:
        token = self.tokens[self.place]
        self.place += 1
        return token

    def unexpected(self) -> CommandError:
        token = self.peek()
        return CommandError(f"column {token.column}: unexpected {token.text}")

    def expect_symbol(self, text: str) -> None:
        if not self.peek().is_symbol(text):
            raise self.unexpected()
        self.advance()

    def expect_word(self, text: str) -> None:
        if not self.peek().is_word(text):
            raise self.unexpected()
        self.advance()

    def expect_name(self) -> str:
        token = self.peek()
        if token.sort != WORD or token.text in RESERVED:
            raise self.unexpected()
        return self.advance().text

    def expect_end(self) -> None:
        if self.peek().sort != END:
            raise self.unexpected()

    def whole_expression(self) -> Expression:
        expression = self.expression()
        self.expect_end()
        return expression

    def whole_expression_list(self) -> list[Expression]:
        expressions = [self.expression()]
        while self.peek().is_symbol(","):
            self.advance()
            expressions.append(self.expression())
        self.expect_end()
        return expressions

    def expression(self) -> Expression:
        result = self.disjunction()
        while self.peek().is_symbol("|"):
            self.advance()
            token = self.peek()
            name = self.expect_name()
            if name not in FILTERS:
                raise CommandError(f"column {token.column}: unknown filter {name}")
            args = [self.primary() for _ in range(FILTERS[name].count)]
            result = Filtered(result, name, args)
        return result

    def disjunction(self) -> Expression:
        result = self.conjunction()
        while self.peek().is_word("or"):
            self.advance()
            result = Binary("or", result, self.conjunction())
        return result

    def conjunction(self) -> Expression:
        result = self.inversion()
        while self.peek().is_word("and"):
            self.advance()
            result = Binary("and", result, self.inversion())
        return result

    def inversion(self) -> Expression:
        if self.peek().is_word("not"):
            self.advance()
            return Not(self.inversion())
        return self.comparison()

    def comparison(self) -> Expression:
        left = self.joining()
        token = self.peek()
        if token.sort in (WORD, SYMBOL) and token.text in COMPARISONS:
            self.advance()
            return Comparison(token.text, left, self.joining())
        return left

    def joining(self) -> Expression:
        result = self.addition()
        while self.peek().is_symbol("&"):
            self.advance()
            result = Binary("&", result, self.addition())
        return result

    def addition(self) -> Expression:
        result = self.multiplication()
        while self.peek().is_symbol("+", "-"):
            operator = self.advance().text
            result = Binary(operator, result, self.multiplication())
        return result

    def multiplication(self) -> Expression:
        result = self.negation()
        while self.peek().is_symbol("*", "/", "%"):
            operator = self.advance().text
            result = Binary(operator, result, self.negation())
        return result

    def negation(self) -> Expression:
        if self.peek().is_symbol("-"):
            self.advance()
            return Negation(self.negation())
        return self.primary()

    def primary(self) -> Expression:
        result = self.atom()
        while True:
            if self.peek().is_symbol("."):
                self.advance()
                result = Member(result, self.expect_name())
            elif self.peek().is_symbol("["):
                self.advance()
                index = self.expression()
                self.expect_symbol("]")
                result = Item(result, index)
            else:
                return result

    def atom(self) -> Expression:
        token = self.peek()
        if token.sort == NUMBER:
            return Constant(int(self.advance().text))
        if token.sort == TEXT:
            return Constant(self.advance().text[1:-1])
        if token.is_symbol("("):
            self.advance()
            result = self.expression()
            self.expect_symbol(")")
            return result
        return Name(self.expect_name())


def parser_for(raw: str, start: int, stop: int) -> Parser:
    return Parser(tokenize(raw, start, stop))


# ---------------------------------------------------------------- templates


class LoopEnd(Exception):
    """A skip or leave on its way to its for, with the lines given up to then."""

    def __init__(self, leaves: bool) -> None:
        super().__init__(leaves)
        self.leaves = leaves
        self.lines: list[str] = []


class Statement:
    """One line of a template, with the lines inside if it has any."""

    word = ""

    def __init__(self, line: int) -> None:
        self.line = line

    def run(self, renderer: "Renderer", scope: Scope) -> list[str]:
        """Do the line and return the lines of output that it gives."""
        raise NotImplementedError

    def called_names(self) -> set[str]:
        """Return the names in the call statements here and inside."""
        return set()

    def show(self, indent: str) -> list[str]:
        raise NotImplementedError


class Block(Statement):
    """A statement that goes on to its end."""

    def __init__(self, line: int, word: str) -> None:
        super().__init__(line)
        self.word = word
        self.body: list[Statement] = []
        self.other: list[Statement] = []
        self.has_else = False

    def add(self, statement: Statement) -> None:
        if self.has_else:
            self.other.append(statement)
        else:
            self.body.append(statement)

    def show_head(self) -> str:
        raise NotImplementedError

    def called_names(self) -> set[str]:
        return called_names(self.body + self.other)

    def run_body(
        self, renderer: "Renderer", scope: Scope, finish: Callable[[list[str]], list[str]]
    ) -> list[str]:
        """Do the lines inside and finish their output, also if a skip or leave ends them."""
        try:
            lines = renderer.run_all(self.body, scope)
        except LoopEnd as loop_end:
            renderer.line = self.line
            loop_end.lines = finish(loop_end.lines)
            raise
        renderer.line = self.line
        return finish(lines)

    def show(self, indent: str) -> list[str]:
        lines = [f"{indent}% {self.word} {self.show_head()}"]
        for statement in self.body:
            lines.extend(statement.show(indent + "  "))
        if self.has_else:
            lines.append(f"{indent}% else")
        for statement in self.other:
            lines.extend(statement.show(indent + "  "))
        lines.append(f"{indent}% end")
        return lines


class TextLine(Statement):
    """A text line: literal pieces, each but the last one followed by an insertion."""

    def __init__(self, line: int, literals: list[str], insertions: list[Expression]) -> None:
        super().__init__(line)
        self.literals = literals
        self.insertions = insertions

    def run(self, renderer: "Renderer", scope: Scope) -> list[str]:
        parts: list[str] = []
        for literal, insertion in zip(self.literals, self.insertions):
            parts.append(unescape(literal))
            parts.append(need_text("insertion", insertion.evaluate(scope)))
        parts.append(unescape(self.literals[-1]))
        return [check_length("".join(parts))]

    def show(self, indent: str) -> list[str]:
        text = indent
        for literal, insertion in zip(self.literals, self.insertions):
            text += literal + "{" + insertion.show() + "}"
        return [text + self.literals[-1]]


def called_names(statements: list[Statement]) -> set[str]:
    return set().union(*(statement.called_names() for statement in statements))


def unescape(literal: str) -> str:
    return literal.replace("{{", "{").replace("}}", "}")


class Let(Statement):
    def __init__(self, line: int, name: str, expression: Expression) -> None:
        super().__init__(line)
        self.name = name
        self.expression = expression

    def run(self, renderer: "Renderer", scope: Scope) -> list[str]:
        scope.variables[self.name] = self.expression.evaluate(scope)
        return []

    def show(self, indent: str) -> list[str]:
        return [f"{indent}% let {self.name} = {self.expression.show()}"]


class Call(Statement):
    def __init__(self, line: int, template: str, args: list[Expression]) -> None:
        super().__init__(line)
        self.template = template
        self.args = args

    def run(self, renderer: "Renderer", scope: Scope) -> list[str]:
        values = [arg.evaluate(scope) for arg in self.args]
        return renderer.call(self.template, values)

    def called_names(self) -> set[str]:
        return {self.template}

    def show(self, indent: str) -> list[str]:
        text = f"{indent}% call {self.template}"
        if self.args:
            text += " with " + ", ".join(arg.show() for arg in self.args)
        return [text]


class LoopControl(Statement):
    """A skip or a leave."""

    def __init__(self, line: int, word: str) -> None:
        super().__init__(line)
        self.word = word

    def run(self, renderer: "Renderer", scope: Scope) -> list[str]:
        raise LoopEnd(self.word == "leave")

    def show(self, indent: str) -> list[str]:
        return [f"{indent}% {self.word}"]


class For(Block):
    def __init__(self, line: int, names: list[str], source: Expression) -> None:
        super().__init__(line, "for")
        self.names = names
        self.source = source

    def run(self, renderer: "Renderer", scope: Scope) -> list[str]:
        source = self.source.evaluate(scope)
        lines: list[str] = []
        if isinstance(source, dict):
            turns = ((value, key) for key, value in source.items())
        else:
            items = need_list("for", source)
            turns = ((value, position) for position, value in enumerate(items, 1))
        for value, place in turns:
            self.set_variables(scope, value, place)
            try:
                lines.extend(renderer.run_all(self.body, scope))
            except LoopEnd as loop_end:
                lines.extend(loop_end.lines)
                if loop_end.leaves:
                    break
        if not is_true(source):
            lines.extend(renderer.run_all(self.other, scope))
        return lines

    def set_variables(self, scope: Scope, value: Value, place: Value) -> None:
        scope.variables[self.names[0]] = value
        if len(self.names) > 1:
            scope.variables[self.names[1]] = place

    def show_head(self) -> str:
        return f"{', '.join(self.names)} in {self.source.show()}"


class If(Block):
    def __init__(self, line: int, condition: Expression) -> None:
        super().__init__(line, "if")
        self.condition = condition

    def run(self, renderer: "Renderer", scope: Scope) -> list[str]:
        chosen = self.body if is_true(self.condition.evaluate(scope)) else self.other
        return renderer.run_all(chosen, scope)

    def show_head(self) -> str:
        return self.condition.show()


class Prefix(Block):
    def __init__(self, line: int, text: Expression) -> None:
        super().__init__(line, "prefix")
        self.text = text

    def run(self, renderer: "Renderer", scope: Scope) -> list[str]:
        prefix = need_text("prefix", self.text.evaluate(scope))
        return self.run_body(
            renderer, scope, lambda lines: [check_length(prefix + line) for line in lines]
        )

    def show_head(self) -> str:
        return self.text.show()


class Join(Block):
    def __init__(self, line: int, text: Expression) -> None:
        super().__init__(line, "join")
        self.text = text

    def run(self, renderer: "Renderer", scope: Scope) -> list[str]:
        separator = need_text("join", self.text.evaluate(scope))
        return self.run_body(
            renderer,
            scope,
            lambda lines: [check_length(separator.join(lines))] if lines else [],
        )

    def show_head(self) -> str:
        return self.text.show()


class Param:
    def __init__(self, field: str) -> None:
        """Take a field NAME or NAME=TEXT."""
        self.field = field
        self.name, equals, text = field.partition("=")
        # A default is a number or a text, so None says that there is none.
        self.default: Value = text_to_value(text) if equals else None


class Template:
    def __init__(self, name: str, params: list[Param], body: list[Statement]) -> None:
        self.name = name
        self.params = params
        self.body = body

    def check_count(self, count: int) -> None:
        most = len(self.params)
        least = sum(param.default is None for param in self.params)
        if not least <= count <= most:
            takes = str(most) if least == most else f"{least} to {most}"
            raise ValueProblem(f"{self.name} takes {takes} values")

    def variables_for(self, values: list[Value]) -> dict[str, Value]:
        """Give the values to the PARAMs from the left, and defaults to the rest."""
        defaults = [param.default for param in self.params[len(values) :]]
        return {param.name: value for param, value in zip(self.params, values + defaults)}

    def print_text(self) -> None:
        print(" ".join(["template", self.name] + [param.field for param in self.params]))
        for statement in self.body:
            for line in statement.show("  "):
                print(line)
        print("end")


class Renderer:
    """Fills one template, with all those that it calls."""

    def __init__(self, templates: dict[str, Template], global_values: dict[str, Value]) -> None:
        self.templates = templates
        self.global_values = global_values
        self.line = 0
        self.steps = 0
        self.depth = 0

    def run_all(self, statements: list[Statement], scope: Scope) -> list[str]:
        lines: list[str] = []
        for statement in statements:
            self.line = statement.line
            self.steps += 1
            if self.steps > MAX_STEPS:
                raise ValueProblem("too many steps")
            try:
                lines.extend(statement.run(self, scope))
            except LoopEnd as loop_end:
                loop_end.lines = lines + loop_end.lines
                raise
        return lines

    def call(self, name: str, values: list[Value]) -> list[str]:
        if name not in self.templates:
            raise ValueProblem(f"no template {name}")
        template = self.templates[name]
        template.check_count(len(values))
        if self.depth == MAX_CALLS:
            raise ValueProblem("calls nested too deep")
        self.depth += 1
        scope = Scope(self.global_values)
        scope.variables = template.variables_for(values)
        lines = self.run_all(template.body, scope)
        self.depth -= 1
        return lines


# ---------------------------------------------------------------- reading templates


def read_text_line(line: Line) -> TextLine:
    raw = line.raw
    literals: list[str] = []
    insertions: list[Expression] = []
    begin = line.indent
    place = begin
    while place < len(raw):
        pair = raw[place : place + 2]
        if pair == "{{" or pair == "}}":
            place += 2
        elif raw[place] == "}":
            raise column_error(place, "} without {")
        elif raw[place] == "{":
            end = raw.find("}", place)
            if end < 0:
                raise column_error(place, "{ without }")
            literals.append(raw[begin:place])
            insertions.append(parser_for(raw, place + 1, end).whole_expression())
            place = end + 1
            begin = place
        else:
            place += 1
    literals.append(raw[begin:])
    return TextLine(line.number, literals, insertions)


def read_for(line: int, parser: Parser) -> Statement:
    names = [parser.expect_name()]
    if parser.peek().is_symbol(","):
        parser.advance()
        names.append(parser.expect_name())
    parser.expect_word("in")
    return For(line, names, parser.whole_expression())


def read_let(line: int, parser: Parser) -> Statement:
    name = parser.expect_name()
    parser.expect_symbol("=")
    return Let(line, name, parser.whole_expression())


def read_call(line: int, parser: Parser) -> Statement:
    name = parser.expect_name()
    args: list[Expression] = []
    if parser.peek().is_word("with"):
        parser.advance()
        args = parser.whole_expression_list()
    parser.expect_end()
    return Call(line, name, args)


BLOCK_WORDS = ("for", "if", "prefix", "join")
LOOP_WORDS = ("skip", "leave")
STATEMENT_WORDS = BLOCK_WORDS + LOOP_WORDS + ("else", "end", "let", "call")


class TemplateReader:
    """Reads the lines of a template and prints the errors in them."""

    def __init__(self) -> None:
        self.body: list[Statement] = []
        self.open_blocks: list[Block] = []
        self.correct = True

    def read(self, lines: list[Line]) -> None:
        for line in lines:
            try:
                if line.text.startswith("%"):
                    self.read_statement(line)
                else:
                    self.add(read_text_line(line))
            except CommandError as error:
                self.report(line.number, error.message)
        for block in self.open_blocks:
            self.report(block.line, f"{block.word} is not ended")

    def report(self, line: int, message: str) -> None:
        print(f"line {line}: {message}")
        self.correct = False

    def add(self, statement: Statement) -> None:
        if self.open_blocks:
            self.open_blocks[-1].add(statement)
        else:
            self.body.append(statement)

    def read_statement(self, line: Line) -> None:
        words = line.text[1:].split()
        if not words:
            raise CommandError("empty statement")
        word = words[0]
        if word not in STATEMENT_WORDS:
            raise CommandError(f"unknown statement {word}")
        start = line.raw.index(word, line.indent + 1) + len(word)
        if word == "else" or word == "end":
            self.close_part(word)
            parser_for(line.raw, start, len(line.raw)).expect_end()
        elif word in LOOP_WORDS:
            self.check_in_loop(word)
            parser_for(line.raw, start, len(line.raw)).expect_end()
            self.add(LoopControl(line.number, word))
        elif word in BLOCK_WORDS:
            self.read_block_start(line, word, start)
        else:
            parser = parser_for(line.raw, start, len(line.raw))
            if word == "let":
                self.add(read_let(line.number, parser))
            else:
                self.add(read_call(line.number, parser))

    def close_part(self, word: str) -> None:
        """Do what an else or an end means for the block that it is in."""
        fits = bool(self.open_blocks)
        if fits and word == "else":
            block = self.open_blocks[-1]
            fits = block.word in ("for", "if") and not block.has_else
        if not fits:
            raise CommandError(f"{word} does not fit here")
        if word == "else":
            self.open_blocks[-1].has_else = True
        else:
            self.open_blocks.pop()

    def check_in_loop(self, word: str) -> None:
        """A skip or leave needs a for around it, outside of whose else part it is."""
        if not any(b.word == "for" and not b.has_else for b in self.open_blocks):
            raise CommandError(f"{word} does not fit here")

    def read_block_start(self, line: Line, word: str, start: int) -> None:
        # A block with an error still begins, so that its else and end fit.
        block = Block(line.number, word)
        try:
            parser = parser_for(line.raw, start, len(line.raw))
            if word == "for":
                block = read_for(line.number, parser)
            elif word == "if":
                block = If(line.number, parser.whole_expression())
            elif word == "prefix":
                block = Prefix(line.number, parser.whole_expression())
            else:
                block = Join(line.number, parser.whole_expression())
        finally:
            self.add(block)
            self.open_blocks.append(block)


# ---------------------------------------------------------------- reading data


class OpenPart:
    """A list or a record of a data block that is not finished yet."""

    def __init__(self, items: Optional[list[Value]], record: dict[str, Value]) -> None:
        self.items = items
        self.record = record

    def add(self, key: str, value: Value) -> None:
        if self.items is not None:
            self.items.append(value)
        else:
            self.record[key] = value


class DataReader:
    """Reads the lines of a data block into a record."""

    def __init__(self) -> None:
        self.record: dict[str, Value] = {}
        self.parts = [OpenPart(None, self.record)]
        self.count = 0

    def read(self, lines: list[Line]) -> None:
        for line in lines:
            self.read_line(line)
        if len(self.parts) > 1:
            raise CommandError(f"{len(self.parts) - 1} parts are open")

    def read_line(self, line: Line) -> None:
        part = self.parts[-1]
        text = line.text
        key = ""
        if part.items is not None:
            if text == "]":
                self.parts.pop()
                return
            if not text.startswith("-"):
                raise CommandError("bad line", line.number)
            text = text[1:]
        else:
            if text == "}" and len(self.parts) > 1:
                self.parts.pop()
                return
            key, colon, text = text.partition(":")
            if colon == "" or not is_name(key):
                raise CommandError("bad line", line.number)
            if key in part.record:
                raise CommandError(f"{key} is there twice", line.number)
        self.add_value(part, key, text.strip(" "))

    def add_value(self, part: OpenPart, key: str, text: str) -> None:
        if text == "[":
            items: list[Value] = []
            part.add(key, items)
            self.parts.append(OpenPart(items, {}))
        elif text == "{":
            record: dict[str, Value] = {}
            part.add(key, record)
            self.parts.append(OpenPart(None, record))
        else:
            part.add(key, text_to_value(text))
            self.count += 1


# ---------------------------------------------------------------- paths


def parse_path(text: str) -> list[str]:
    """Return the parts of a path, numbers without leading zeros; [] if it is wrong."""
    parts = text.split(".")
    for i, part in enumerate(parts):
        if i > 0 and is_digits(part) and 1 <= int(part) <= MAX_POSITION:
            parts[i] = str(int(part))
        elif not is_name(part):
            return []
    return parts


def has_part(value: Value, part: str) -> bool:
    if isinstance(value, list):
        return is_digits(part) and int(part) <= len(value)
    return isinstance(value, dict) and part in value


def get_part(value: Value, part: str) -> Value:
    if isinstance(value, list):
        return value[int(part) - 1]
    if isinstance(value, dict):
        return value[part]
    return None


def no_part(value: Value, parts: list[str], index: int) -> CommandError:
    """Return the error for the part at this index, which the value does not have."""
    if index == 0:
        return CommandError(f"no value {parts[0]}")
    before = ".".join(parts[:index])
    if isinstance(value, list) or isinstance(value, dict):
        return CommandError(f"{before} has no part {parts[index]}")
    return CommandError(f"{before} has no parts")


# ---------------------------------------------------------------- commands

COMMANDS = ("data", "set", "drop", "print", "template", "render", "show", "calls")


def check_name(field: str) -> None:
    if not is_name(field):
        raise CommandError(f"bad field {field}")


def check_field_count(correct: bool) -> None:
    if not correct:
        raise CommandError("wrong number of fields")


def check_params(params: list[Param]) -> None:
    names = [param.name for param in params]
    for i, name in enumerate(names):
        if name in names[:i]:
            raise CommandError(f"{name} is there twice")
    has_defaults = False
    for param in params:
        if param.default is not None:
            has_defaults = True
        elif has_defaults:
            raise CommandError(f"{param.name} has no default")


class Workshop:
    """Keeps the global values and the templates and carries out the commands."""

    def __init__(self, lines: list[Line]) -> None:
        self.lines = lines
        self.next_line = 0
        self.global_values: dict[str, Value] = {}
        self.templates: dict[str, Template] = {}

    def run(self) -> None:
        while self.next_line < len(self.lines):
            line = self.lines[self.next_line]
            self.next_line += 1
            try:
                self.execute(line)
            except CommandError as error:
                print(f"line {error.line or line.number}: {error.message}")
            except ValueProblem as problem:
                print(f"line {line.number}: {problem.message}")

    def execute(self, line: Line) -> None:
        command = line.words[0]
        if command == "data":
            self.read_data(line)
        elif command == "template":
            self.read_template(line)
        elif command == "set":
            self.set_value(line)
        elif command == "drop":
            self.drop_value(line)
        elif command == "print":
            self.print_value(line)
        elif command == "render":
            self.render(line)
        elif command == "show":
            self.named_template(line).print_text()
        elif command == "calls":
            self.print_calls(self.named_template(line))
        else:
            raise CommandError(f"unknown command {command}")

    def read_block(self) -> tuple[list[Line], bool]:
        """Take the lines up to the next end; also tell if there is one."""
        block: list[Line] = []
        while self.next_line < len(self.lines):
            line = self.lines[self.next_line]
            self.next_line += 1
            if line.text == "end":
                return block, True
            block.append(line)
        return block, False

    def get_template(self, name: str) -> Template:
        if name not in self.templates:
            raise CommandError(f"no template {name}")
        return self.templates[name]

    def named_template(self, line: Line) -> Template:
        """Return the template of a command whose only field is its name."""
        check_field_count(len(line.words) == 2)
        check_name(line.words[1])
        return self.get_template(line.words[1])

    # Data

    def read_data(self, line: Line) -> None:
        block, finished = self.read_block()
        check_field_count(len(line.words) == 2)
        name = line.words[1]
        check_name(name)
        if not finished:
            raise CommandError("data without end")
        reader = DataReader()
        reader.read(block)
        self.global_values[name] = reader.record
        print(f"data {name}: {reader.count} values")

    def get_path(self, field: str) -> list[str]:
        parts = parse_path(field)
        if not parts:
            raise CommandError(f"bad field {field}")
        return parts

    def find_owner(self, parts: list[str]) -> Value:
        """Return the list or record that the last part of a path belongs to."""
        owner: Value = self.global_values
        for i, part in enumerate(parts[:-1]):
            if not has_part(owner, part):
                raise no_part(owner, parts, i)
            owner = get_part(owner, part)
        return owner

    def set_value(self, line: Line) -> None:
        check_field_count(len(line.words) >= 3)
        parts = self.get_path(line.words[1])
        value = text_to_value(line.raw[line.word_end(2) :].strip(" "))
        owner = self.find_owner(parts)
        last = parts[-1]
        if isinstance(owner, dict) and not is_digits(last):
            owner[last] = value
        elif isinstance(owner, list) and is_digits(last) and int(last) <= len(owner):
            owner[int(last) - 1] = value
        elif isinstance(owner, list) and is_digits(last) and int(last) == len(owner) + 1:
            owner.append(value)
        else:
            raise no_part(owner, parts, len(parts) - 1)

    def drop_value(self, line: Line) -> None:
        check_field_count(len(line.words) == 2)
        parts = self.get_path(line.words[1])
        owner = self.find_owner(parts)
        last = parts[-1]
        if not has_part(owner, last):
            raise no_part(owner, parts, len(parts) - 1)
        if isinstance(owner, list):
            del owner[int(last) - 1]
        elif isinstance(owner, dict):
            del owner[last]

    def print_value(self, line: Line) -> None:
        check_field_count(len(line.words) >= 2)
        parser = parser_for(line.raw, line.word_end(1), len(line.raw))
        expression = parser.whole_expression()
        print(show_value(expression.evaluate(Scope(self.global_values))))

    # Templates

    def read_template(self, line: Line) -> None:
        block, finished = self.read_block()
        check_field_count(len(line.words) >= 2)
        for i, field in enumerate(line.words[1:]):
            name_part = field if i == 0 else field.partition("=")[0]
            if not is_name(name_part):
                raise CommandError(f"bad field {field}")
        if not finished:
            raise CommandError("template without end")
        name = line.words[1]
        params = [Param(field) for field in line.words[2:]]
        check_params(params)
        reader = TemplateReader()
        reader.read(block)
        if reader.correct:
            self.templates[name] = Template(name, params, reader.body)
            print(f"template {name}: {len(block)} lines")

    def print_calls(self, template: Template) -> None:
        called = [
            name if name in self.templates else f"{name} (not there)"
            for name in sorted(called_names(template.body))
        ]
        callers = sorted(
            name
            for name, other in self.templates.items()
            if template.name in called_names(other.body)
        )
        print(f"{template.name} calls {', '.join(called) or 'nothing'}")
        print(f"{template.name} is called by {', '.join(callers) or 'nothing'}")

    def render(self, line: Line) -> None:
        count = len(line.words)
        check_field_count(count == 2 or count >= 4)
        name = line.words[1]
        check_name(name)
        args: list[Expression] = []
        if count > 2:
            if line.words[2] != "with":
                raise CommandError(f"bad field {line.words[2]}")
            parser = parser_for(line.raw, line.word_end(3), len(line.raw))
            args = parser.whole_expression_list()
        template = self.get_template(name)
        template.check_count(len(args))
        scope = Scope(self.global_values)
        values = [arg.evaluate(scope) for arg in args]
        self.print_filled(name, values)

    def print_filled(self, name: str, values: list[Value]) -> None:
        renderer = Renderer(self.templates, self.global_values)
        try:
            lines = renderer.call(name, values)
        except ValueProblem as problem:
            raise CommandError(f"stopped at line {renderer.line}: {problem.message}")
        lines = [line.rstrip(" ") for line in lines]
        lines = [line for line in lines if line != ""]
        for line in lines:
            print(line)
        if not lines:
            print("nothing to print")


def main() -> None:
    sys.setrecursionlimit(20000)
    lines = [Line(i, raw) for i, raw in enumerate(sys.stdin.read().split("\n"), 1)]
    Workshop([line for line in lines if not line.is_ignored()]).run()


if __name__ == "__main__":
    main()
