"""Calculate exactly with matrices of fractions."""
import sys
from fractions import Fraction
from math import gcd

ARGUMENT_COUNTS = {"det": 1, "trace": 1, "inv": 1, "rank": 1, "sum": 1, "id": 1,
                   "zero": 2, "row": 2, "col": 2, "minor": 3, "beside": 2, "below": 2,
                   "part": 5}
# The kind of value each argument needs: matrix, square matrix or number.
# "entry" is not a function, but A[R, C] is checked like one.
ARGUMENT_KINDS = {"det": "s", "trace": "s", "inv": "s", "rank": "m", "sum": "m", "id": "n",
                  "zero": "nn", "row": "mn", "col": "mn", "minor": "mnn", "beside": "mm",
                  "below": "mm", "part": "mnnnn", "entry": "mnn"}
MAX_SIZE = 12
MAX_DIGITS = 9
NO_DIGITS = -1  # numbers are printed as fractions
LIMIT = 10 ** 40
SYMBOLS = "-+*/^'(),;[]"
ZERO = Fraction(0)
ONE = Fraction(1)


class CommandError(Exception):
    pass


class Value:
    """A number, or a matrix given by its rows."""

    def __init__(self, is_number, rows):
        self.is_number = is_number
        self.rows = rows  # a number is kept as one row with one entry

    def number(self):
        return self.rows[0][0]

    def height(self):
        return len(self.rows)

    def width(self):
        return len(self.rows[0])

    def kind(self):
        if self.is_number:
            return "number"
        return f"{self.height()}x{self.width()}"

    def is_square(self):
        return not self.is_number and self.height() == self.width()

    def same_kind(self, other):
        return self.kind() == other.kind()


def number(x):
    return Value(True, [[Fraction(x)]])


def matrix(rows):
    return Value(False, rows)


# ---------------------------------------------------------------- linear algebra

def zeros(height, width):
    return [[ZERO] * width for _ in range(height)]


def identity(size):
    rows = zeros(size, size)
    for i in range(size):
        rows[i][i] = ONE
    return rows


def transpose(rows):
    return [list(column) for column in zip(*rows)]


def multiply(a, b):
    columns = transpose(b)
    return [[sum([x * y for x, y in zip(row, column)], ZERO) for column in columns] for row in a]


def scale(rows, factor):
    return [[x * factor for x in row] for row in rows]


def reduce_rows(rows, columns):
    """Reduced row form over the first columns: (rows, main columns, steps)."""
    rows = [list(row) for row in rows]
    main = []
    steps = []
    top = 0
    for column in range(columns):
        if top == len(rows):
            break
        found = -1
        for i in range(top, len(rows)):
            if rows[i][column] != 0:
                found = i
                break
        if found < 0:
            continue
        if found != top:
            rows[top], rows[found] = rows[found], rows[top]
            steps.append(f"swap rows {top + 1} and {found + 1}")
        if rows[top][column] != 1:
            factor = 1 / rows[top][column]
            rows[top] = [x * factor for x in rows[top]]
            steps.append(f"row {top + 1} * {factor}")
        for i in range(len(rows)):
            entry = rows[i][column]
            if i == top or entry == 0:
                continue
            rows[i] = [x - entry * y for x, y in zip(rows[i], rows[top])]
            sign = "+" if entry < 0 else "-"
            times = "" if abs(entry) == 1 else f"{abs(entry)} * "
            steps.append(f"row {i + 1} {sign} {times}row {top + 1}")
        main.append(column)
        top += 1
    return rows, main, steps


def rank(rows):
    return len(reduce_rows(rows, len(rows[0]))[1])


def determinant(rows):
    rows = [list(row) for row in rows]
    result = ONE
    size = len(rows)
    for c in range(size):
        pivot = next((i for i in range(c, size) if rows[i][c] != 0), -1)
        if pivot < 0:
            return ZERO
        if pivot != c:
            rows[c], rows[pivot] = rows[pivot], rows[c]
            result = -result
        result *= rows[c][c]
        for i in range(c + 1, size):
            factor = rows[i][c] / rows[c][c]
            rows[i] = [x - factor * y for x, y in zip(rows[i], rows[c])]
    return result


def inverse(rows):
    size = len(rows)
    joined = [row + unit for row, unit in zip(rows, identity(size))]
    reduced, main, _ = reduce_rows(joined, size)
    if len(main) < size:
        raise CommandError("matrix has no inverse")
    return [row[size:] for row in reduced]


def kernel_vectors(rows):
    width = len(rows[0])
    reduced, main, _ = reduce_rows(rows, width)
    vectors = []
    for free in range(width):
        if free in main:
            continue
        vector = [ZERO] * width
        vector[free] = ONE
        for i, column in enumerate(main):
            vector[column] = -reduced[i][free]
        vectors.append(whole(vector))
    return vectors


def whole(vector):
    """The multiple with coprime whole entries, the first of them positive."""
    multiple = 1
    for x in vector:
        multiple = multiple * x.denominator // gcd(multiple, x.denominator)
    entries = [int(x * multiple) for x in vector]
    divisor = 0
    for x in entries:
        divisor = gcd(divisor, x)
    if divisor == 0:
        return vector
    first = next(x for x in entries if x != 0)
    if first < 0:
        divisor = -divisor
    return [Fraction(x // divisor) for x in entries]


def characteristic_polynomial(rows):
    """Coefficients of det(x * id - A), highest power first."""
    size = len(rows)
    coefficients = [ONE]
    product = zeros(size, size)
    for k in range(1, size + 1):
        for i in range(size):
            product[i][i] += coefficients[-1]
        product = multiply(rows, product)
        trace = sum([product[i][i] for i in range(size)], ZERO)
        coefficients.append(-trace / k)
    return coefficients


def divide_by_root(coefficients, root):
    """Synthetic division by x - root: (quotient, remainder)."""
    values = [coefficients[0]]
    for c in coefficients[1:]:
        values.append(c + values[-1] * root)
    return values[:-1], values[-1]


# ---------------------------------------------------------------- output forms

def format_sum(parts):
    """parts is a list of (factor, word); the word "" marks a constant."""
    text = ""
    for factor, word in parts:
        if factor == 0:
            continue
        size = abs(factor)
        if not word:
            part = str(size)
        elif size == 1:
            part = word
        else:
            part = f"{size} * {word}"
        if not text:
            text = "-" + part if factor < 0 else part
        else:
            text += (" - " if factor < 0 else " + ") + part
    return text if text else "0"


def format_vector(vector):
    return "(" + ", ".join([str(x) for x in vector]) + ")"


def format_polynomial(coefficients):
    degree = len(coefficients) - 1
    parts = []
    for i, c in enumerate(coefficients):
        power = degree - i
        if power == 0:
            word = ""
        elif power == 1:
            word = "x"
        else:
            word = f"x^{power}"
        parts.append((c, word))
    return format_sum(parts)


def format_number(x, digits):
    """A fraction, or a decimal with so many digits after the point."""
    if digits == NO_DIGITS:
        return str(x)
    # Rounded in units of the last digit, a half away from 0.
    units = (2 * abs(x.numerator) * 10 ** digits + x.denominator) // (2 * x.denominator)
    text = str(units).rjust(digits + 1, "0")
    if digits > 0:
        text = text[:-digits] + "." + text[-digits:]
    return "-" + text if x < 0 and units > 0 else text


def format_matrix(rows, digits):
    cells = [[format_number(x, digits) for x in row] for row in rows]
    widths = [max([len(row[i]) for row in cells]) for i in range(len(cells[0]))]
    return ["  ".join([cell.rjust(width) for cell, width in zip(row, widths)]) for row in cells]


# ---------------------------------------------------------------- expressions

class Token:
    def __init__(self, kind, text, column):
        self.kind = kind  # "number", "name", "function", "symbol" or "end"
        self.text = text
        self.column = column


def is_word_char(c):
    return c.isalnum() or c == "_"


def classify(word):
    if word.isdigit():
        return "number"
    if word in ARGUMENT_COUNTS:
        return "function"
    if "a" <= word[0] <= "z" and word == word.lower():
        return "name"
    return ""


def is_name(text):
    return all([is_word_char(c) for c in text]) and classify(text) == "name"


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
            if kind == "number" and len(word) > 12:
                raise CommandError(f"column {column}: number too long")
            tokens.append(Token(kind, word, column))
            i = j
        elif c in SYMBOLS:
            tokens.append(Token("symbol", c, column))
            i += 1
        else:
            raise CommandError(f"column {column}: unexpected character {c}")
    tokens.append(Token("end", "", len(line.rstrip(" ")) + 1))
    return tokens


class Node:
    def __init__(self, op, text, column, children):
        # "number", "name", "call", "matrix", "neg", "'", "entry", "^" or an operator
        self.op = op
        self.text = text
        self.column = column
        self.children = children  # for a matrix, one "row" node for each row


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.calls = []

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

    def parse(self):
        result = self.expression()
        if self.peek().kind != "end":
            self.fail()
        wrong = [c for c in self.calls if len(c.children) != ARGUMENT_COUNTS[c.text]]
        if wrong:
            first = min(wrong, key=lambda c: c.column)
            raise CommandError(f"column {first.column}: {first.text} takes "
                               f"{ARGUMENT_COUNTS[first.text]} values")
        return result

    def expression(self):
        result = self.term()
        while self.peek().text in ("+", "-"):
            op = self.take().text
            result = Node(op, op, 0, [result, self.term()])
        return result

    def term(self):
        result = self.unary()
        while self.peek().text in ("*", "/"):
            op = self.take().text
            result = Node(op, op, 0, [result, self.unary()])
        return result

    def unary(self):
        if self.accept("-"):
            return Node("neg", "", 0, [self.unary()])
        return self.power()

    def postfix(self):
        result = self.primary()
        while True:
            if self.accept("'"):
                result = Node("'", "", 0, [result])
            elif self.accept("["):
                row = self.expression()
                self.expect(",")
                column = self.expression()
                self.expect("]")
                result = Node("entry", "", 0, [result, row, column])
            else:
                return result

    def power(self):
        result = self.postfix()
        if self.accept("^"):
            sign = "-" if self.accept("-") else ""
            if self.peek().kind != "number":
                self.fail()
            result = Node("^", sign + self.take().text, 0, [result])
        return result

    def list_of_expressions(self):
        result = [self.expression()]
        while self.accept(","):
            result.append(self.expression())
        return result

    def primary(self):
        token = self.peek()
        if token.kind == "number":
            self.take()
            return Node("number", token.text, token.column, [])
        if token.kind == "name":
            self.take()
            return Node("name", token.text, token.column, [])
        if token.kind == "function":
            self.take()
            self.expect("(")
            call = Node("call", token.text, token.column, self.list_of_expressions())
            self.expect(")")
            self.calls.append(call)
            return call
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        if self.accept("["):
            rows = [Node("row", "", 0, self.list_of_expressions())]
            while self.accept(";"):
                rows.append(Node("row", "", 0, self.list_of_expressions()))
            self.expect("]")
            return Node("matrix", "", token.column, rows)
        self.fail()


# ---------------------------------------------------------------- evaluation

def checked(value):
    """The result of an operation, if it is within the limits."""
    for row in value.rows:
        for x in row:
            if abs(x.numerator) >= LIMIT or x.denominator >= LIMIT:
                raise CommandError("number too large")
    if not value.is_number and (value.height() > MAX_SIZE or value.width() > MAX_SIZE):
        raise CommandError("matrix too large")
    return value


def add_values(op, a, b):
    if not a.same_kind(b):
        raise CommandError(f"{op} cannot take {a.kind()} and {b.kind()}")
    sign = 1 if op == "+" else -1
    rows = [[x + sign * y for x, y in zip(p, q)] for p, q in zip(a.rows, b.rows)]
    return Value(a.is_number, rows)


def multiply_values(a, b):
    if a.is_number:
        return Value(b.is_number, scale(b.rows, a.number()))
    if b.is_number:
        return matrix(scale(a.rows, b.number()))
    if a.width() != b.height():
        raise CommandError(f"* cannot take {a.kind()} and {b.kind()}")
    return matrix(multiply(a.rows, b.rows))


def divide_values(a, b):
    if not b.is_number:
        raise CommandError(f"/ cannot take {a.kind()} and {b.kind()}")
    if b.number() == 0:
        raise CommandError("division by zero")
    return Value(a.is_number, scale(a.rows, 1 / b.number()))


def power_value(a, exponent):
    if not a.is_number and not a.is_square():
        raise CommandError(f"^ cannot take {a.kind()}")
    if exponent > 100 or exponent < -100:
        raise CommandError("exponent too large")
    if a.is_number:
        if a.number() == 0 and exponent < 0:
            raise CommandError("division by zero")
        return number(a.number() ** exponent)
    base = a.rows
    if exponent < 0:
        base = inverse(base)
    result = identity(a.height())
    for _ in range(abs(exponent)):
        result = multiply(result, base)
    return matrix(result)


def highest_argument(function, values, i):
    """The highest number that is right for the argument at position i."""
    if function in ("id", "zero"):
        return MAX_SIZE
    a = values[0]
    if function == "part" and i == 3:
        return a.height() - int(values[1].number()) + 1
    if function == "part" and i == 4:
        return a.width() - int(values[2].number()) + 1
    if function == "col" or i == 2:
        return a.width()
    return a.height()


def check_arguments(function, values):
    for i, (need, value) in enumerate(zip(ARGUMENT_KINDS[function], values)):
        if need == "n":
            if not value.is_number:
                raise CommandError(f"{function} cannot take {value.kind()}")
            x = value.number()
            if x.denominator != 1 or x < 1 or x > highest_argument(function, values, i):
                raise CommandError(f"{function} cannot take {x}")
        elif value.is_number or (need == "s" and not value.is_square()):
            raise CommandError(f"{function} cannot take {value.kind()}")


def call_function(function, values):
    check_arguments(function, values)
    first = values[0]
    a = first.rows
    numbers = [int(v.number()) if v.is_number else 0 for v in values]
    if function == "det":
        return number(determinant(a))
    if function == "trace":
        return number(sum([a[i][i] for i in range(len(a))], ZERO))
    if function == "inv":
        return matrix(inverse(a))
    if function == "rank":
        return number(rank(a))
    if function == "sum":
        return number(sum([sum(row, ZERO) for row in a], ZERO))
    if function == "id":
        return matrix(identity(numbers[0]))
    if function == "zero":
        return matrix(zeros(numbers[0], numbers[1]))
    if function == "row":
        return matrix([list(a[numbers[1] - 1])])
    if function == "col":
        return matrix([[row[numbers[1] - 1]] for row in a])
    if function == "minor":
        if first.height() == 1 or first.width() == 1:
            raise CommandError(f"minor cannot take {first.kind()}")
        r = numbers[1] - 1
        c = numbers[2] - 1
        return matrix([row[:c] + row[c + 1:] for i, row in enumerate(a) if i != r])
    if function == "part":
        top = numbers[1] - 1
        left = numbers[2] - 1
        return matrix([row[left:left + numbers[4]] for row in a[top:top + numbers[3]]])
    second = values[1]
    if function == "beside":
        if first.height() != second.height():
            raise CommandError(f"beside cannot take {first.kind()} and {second.kind()}")
        return matrix([p + q for p, q in zip(a, second.rows)])
    if first.width() != second.width():
        raise CommandError(f"below cannot take {first.kind()} and {second.kind()}")
    return matrix([list(row) for row in a + second.rows])


def entry_value(values):
    """The number A[R, C] for the values of A, R and C."""
    check_arguments("entry", values)
    row = values[0].rows[int(values[1].number()) - 1]
    return number(row[int(values[2].number()) - 1])


def evaluate(node, names):
    if node.op == "number":
        return number(int(node.text))
    if node.op == "name":
        if node.text not in names:
            raise CommandError(f"{node.text} is not known")
        return names[node.text]
    if node.op == "matrix":
        return build_matrix(node, names)
    values = [evaluate(child, names) for child in node.children]
    if node.op == "neg":
        return Value(values[0].is_number, scale(values[0].rows, -1))
    if node.op == "'":
        if values[0].is_number:
            raise CommandError("' cannot take number")
        return matrix(transpose(values[0].rows))
    if node.op == "entry":
        return checked(entry_value(values))
    if node.op == "^":
        return checked(power_value(values[0], int(node.text)))
    if node.op == "call":
        return checked(call_function(node.text, values))
    if node.op == "*":
        return checked(multiply_values(values[0], values[1]))
    if node.op == "/":
        return checked(divide_values(values[0], values[1]))
    return checked(add_values(node.op, values[0], values[1]))


def build_matrix(node, names):
    rows = []
    for r, row_node in enumerate(node.children):
        row = []
        for child in row_node.children:
            value = evaluate(child, names)
            if not value.is_number:
                raise CommandError(f"[] cannot take {value.kind()}")
            row.append(value.number())
        if rows and len(row) != len(rows[0]):
            raise CommandError(f"row {r + 1} has {len(row)} entries instead of {len(rows[0])}")
        rows.append(row)
    return checked(matrix(rows))


# ---------------------------------------------------------------- matrix blocks

def parse_number(text):
    if text.isdigit() and len(text) <= 12:
        return int(text)
    return None


def parse_entry(text):
    body = text[1:] if text.startswith("-") else text
    parts = body.split("/")
    if len(parts) > 2:
        return None
    numerator = parse_number(parts[0])
    denominator = parse_number(parts[1]) if len(parts) == 2 else 1
    if numerator is None or denominator is None or denominator == 0:
        return None
    if text.startswith("-"):
        numerator = -numerator
    return Fraction(numerator, denominator)


def read_row(fields, rows):
    entries = []
    for field in fields:
        entry = parse_entry(field)
        if entry is None:
            raise CommandError(f"bad entry {field}")
        entries.append(entry)
    if len(entries) > MAX_SIZE:
        raise CommandError(f"more than {MAX_SIZE} entries")
    if rows and len(entries) != len(rows[0]):
        raise CommandError(f"{len(entries)} entries instead of {len(rows[0])}")
    if len(rows) == MAX_SIZE:
        raise CommandError(f"more than {MAX_SIZE} rows")
    return entries


# ---------------------------------------------------------------- the commands

def is_permutation(rows):
    """Has every row and every column of a square matrix one 1 and else only 0?"""
    for line in rows + transpose(rows):
        if any([x != 0 and x != 1 for x in line]) or sum(line, ZERO) != 1:
            return False
    return True


# The fewest and the most fields of each command.
FIELD_COUNTS = {"matrix": (1, 1), "let": (3, 500), "print": (1, 500), "drop": (1, 20),
                "list": (0, 0), "reduce": (1, 1), "solve": (2, 2), "kernel": (1, 1),
                "factor": (1, 1), "eigen": (1, 1), "express": (2, 13), "orbit": (2, 2),
                "traits": (1, 1), "chain": (2, 20), "digits": (1, 1), "undo": (0, 0)}


def read_digits(field):
    """How many digits after the point the field of digits asks for."""
    if field == "off":
        return NO_DIGITS
    if not field.isdigit() or len(field.lstrip("0")) > 1:
        raise CommandError(f"bad field {field}")
    return int(field)


def check_header(fields):
    command = fields[0]
    args = fields[1:]
    if command not in FIELD_COUNTS:
        raise CommandError(f"unknown command {command}")
    low, high = FIELD_COUNTS[command]
    if len(args) < low or len(args) > high:
        raise CommandError("wrong number of fields")
    if command == "print":
        return
    if command == "let":
        if not is_name(args[0]):
            raise CommandError(f"bad field {args[0]}")
        if args[1] != "=":
            raise CommandError(f"bad field {args[1]}")
        return
    if command == "digits":
        read_digits(args[0])
        return
    for field in args:
        if not is_name(field):
            raise CommandError(f"bad field {field}")


class Calculator:
    def __init__(self):
        self.names = {}
        self.digits = NO_DIGITS
        # For every command that undo can take back: the values that its names
        # had before, None for a name that was not known.
        self.past = []
        self.output = []

    def emit(self, line):
        self.output.append(line)

    def emit_matrix(self, rows):
        for line in format_matrix(rows, self.digits):
            self.emit(line)

    def remember(self, names):
        """Keep the values of names that are changed now, for undo."""
        self.past.append({name: self.names.get(name) for name in names})

    def set_value(self, name, value):
        self.remember([name])
        self.names[name] = value

    def lookup(self, name):
        if name not in self.names:
            raise CommandError(f"{name} is not known")
        return self.names[name]

    def matrices(self, names):
        values = []
        for name in names:
            value = self.lookup(name)
            if value.is_number:
                raise CommandError(f"{name} is a number")
            values.append(value)
        return values

    def square(self, name, value):
        if not value.is_square():
            raise CommandError(f"{name} is {value.kind()}, not square")

    def matrix_block(self, name, start, block):
        rows = []
        for number_of_line, fields in block:
            try:
                rows.append(read_row(fields, rows))
            except CommandError as error:
                self.emit(f"line {number_of_line}: {error}")
                return
        if not rows:
            self.emit(f"line {start}: no rows")
            return
        self.set_value(name, matrix(rows))

    def run_line(self, line, fields):
        command = fields[0]
        args = fields[1:]
        if command == "let":
            start = line.index("=") + 1
            node = Parser(tokenize(line, start)).parse()
            self.set_value(args[0], evaluate(node, self.names))
        elif command == "print":
            start = line.index("print") + len("print")
            value = evaluate(Parser(tokenize(line, start)).parse(), self.names)
            if value.is_number:
                self.emit(format_number(value.number(), self.digits))
            else:
                self.emit_matrix(value.rows)
        elif command == "drop":
            self.drop(args)
        elif command == "undo":
            self.undo()
        elif command == "digits":
            self.digits = read_digits(args[0])
        elif command == "list":
            self.list_names()
        elif command == "reduce":
            self.reduce(args[0])
        elif command == "solve":
            self.solve(args[0], args[1])
        elif command == "kernel":
            self.kernel(args[0])
        elif command == "factor":
            self.factor(args[0])
        elif command == "eigen":
            self.eigen(args[0])
        elif command == "express":
            self.express(args)
        elif command == "orbit":
            self.orbit(args[0], args[1])
        elif command == "traits":
            self.traits(args[0])
        else:
            self.chain(args)

    def drop(self, names):
        for i, name in enumerate(names):
            self.lookup(name)
            if name in names[:i]:
                raise CommandError(f"{name} is there twice")
        self.remember(names)
        for name in names:
            del self.names[name]

    def undo(self):
        if not self.past:
            raise CommandError("nothing to undo")
        before = self.past.pop()
        for name in sorted(before):
            value = before[name]
            if value is None:
                del self.names[name]
                self.emit(f"{name} is gone")
            else:
                self.names[name] = value
                self.list_name(name)

    def list_name(self, name):
        value = self.names[name]
        shown = str(value.number()) if value.is_number else value.kind()
        self.emit(f"{name}: {shown}")

    def list_names(self):
        for name in sorted(self.names):
            self.list_name(name)
        if not self.names:
            self.emit("nothing known")

    def reduce(self, name):
        a = self.matrices([name])[0]
        rows, _, steps = reduce_rows(a.rows, a.width())
        for step in steps:
            self.emit(step)
        self.emit(f"{len(steps)} steps")
        self.emit_matrix(rows)

    def solve(self, name_a, name_b):
        a, b = self.matrices([name_a, name_b])
        if b.width() != 1 or b.height() != a.height():
            raise CommandError(f"{name_b} is {b.kind()}, not {a.height()}x1")
        joined = [row + other for row, other in zip(a.rows, b.rows)]
        width = a.width()
        rows, main, _ = reduce_rows(joined, width)
        if any([rows[i][width] != 0 for i in range(len(main), len(rows))]):
            self.emit("no solution")
            return
        free = [j for j in range(width) if j not in main]
        row_of = {column: i for i, column in enumerate(main)}
        for j in range(width):
            if j not in row_of:
                self.emit(f"x{j + 1} is free")
                continue
            row = rows[row_of[j]]
            parts = [(row[width], "")]
            parts.extend([(-row[k], f"x{k + 1}") for k in free])
            self.emit(f"x{j + 1} = {format_sum(parts)}")

    def kernel(self, name):
        a = self.matrices([name])[0]
        vectors = kernel_vectors(a.rows)
        self.emit(f"dimension {len(vectors)}")
        for vector in vectors:
            self.emit(format_vector(vector))

    def factor(self, name):
        a = self.matrices([name])[0]
        self.square(name, a)
        size = a.height()
        upper = [list(row) for row in a.rows]
        lower = zeros(size, size)
        order = list(range(1, size + 1))
        for c in range(size):
            pivot = next((i for i in range(c, size) if upper[i][c] != 0), -1)
            if pivot < 0:
                raise CommandError(f"{name} has no inverse")
            if pivot != c:
                upper[c], upper[pivot] = upper[pivot], upper[c]
                lower[c], lower[pivot] = lower[pivot], lower[c]
                order[c], order[pivot] = order[pivot], order[c]
            for i in range(c + 1, size):
                multiple = upper[i][c] / upper[c][c]
                lower[i][c] = multiple
                upper[i] = [x - multiple * y for x, y in zip(upper[i], upper[c])]
        for i in range(size):
            lower[i][i] = ONE
        self.emit("rows " + " ".join([str(i) for i in order]))
        self.emit("lower")
        self.emit_matrix(lower)
        self.emit("upper")
        self.emit_matrix(upper)

    def eigen(self, name):
        a = self.matrices([name])[0]
        self.square(name, a)
        polynomial = characteristic_polynomial(a.rows)
        self.emit("polynomial " + format_polynomial(polynomial))
        rest = polynomial
        for root in range(-999, 1000):
            if len(rest) == 1:
                break
            times = 0
            while len(rest) > 1:
                quotient, remainder = divide_by_root(rest, root)
                if remainder != 0:
                    break
                rest = quotient
                times += 1
            if times == 0:
                continue
            shifted = [list(row) for row in a.rows]
            for i in range(len(shifted)):
                shifted[i][i] -= root
            vectors = " ".join([format_vector(v) for v in kernel_vectors(shifted)])
            self.emit(f"value {root}, {times} times: {vectors}")
        if len(rest) > 1:
            self.emit("rest " + format_polynomial(rest))

    def express(self, names):
        values = self.matrices(names)
        target = values[0]
        for name, value in zip(names[1:], values[1:]):
            if not value.same_kind(target):
                raise CommandError(f"{name} is {value.kind()}, not {target.kind()}")
        columns = [[x for row in value.rows for x in row] for value in values[1:] + [target]]
        count = len(columns) - 1
        rows, main, _ = reduce_rows(transpose(columns), count)
        if any([rows[i][count] != 0 for i in range(len(main), len(rows))]):
            self.emit("not possible")
            return
        factors = [ZERO] * count
        for i, column in enumerate(main):
            factors[column] = rows[i][count]
        parts = list(zip(factors, names[1:]))
        self.emit(f"{names[0]} = {format_sum(parts)}")

    def orbit(self, name_a, name_v):
        a, v = self.matrices([name_a, name_v])
        self.square(name_a, a)
        if v.width() != 1 or v.height() != a.height():
            raise CommandError(f"{name_v} is {v.kind()}, not {a.height()}x1")
        current = v.rows
        history = [current]
        for step in range(1, 101):
            current = multiply(a.rows, current)
            for earlier, old in enumerate(history):
                if old == current:
                    vector = format_vector([row[0] for row in current])
                    self.emit(f"back after {step} steps to step {earlier}: {vector}")
                    return
            history.append(current)
        self.emit("never back in 100 steps")

    def traits(self, name):
        a = self.matrices([name])[0]
        rows = a.rows
        found = []
        size = a.height()
        matrix_rank = rank(rows)
        if a.is_square():
            flipped = transpose(rows)
            below = all([rows[i][j] == 0 for i in range(size) for j in range(i)])
            above = all([rows[i][j] == 0 for i in range(size) for j in range(i + 1, size)])
            power = rows
            for _ in range(size - 1):
                power = multiply(power, rows)
            checks = [
                ("square", True),
                ("symmetric", flipped == rows),
                ("skew", flipped == scale(rows, -1)),
                ("diagonal", below and above),
                ("upper", below),
                ("lower", above),
                ("invertible", matrix_rank == size),
                ("orthogonal", multiply(rows, flipped) == identity(size)),
                ("permutation", is_permutation(rows)),
                ("idempotent", multiply(rows, rows) == rows),
                ("nilpotent", power == zeros(size, size)),
            ]
            found = [word for word, holds in checks if holds]
        if all([min(row) >= 0 and sum(row, ZERO) == 1 for row in rows]):
            found.append("stochastic")
        words = "".join([", " + word for word in found])
        self.emit(f"{name}: {a.kind()}, rank {matrix_rank}{words}")

    def chain(self, names):
        values = self.matrices(names)
        for i in range(len(names) - 1):
            if values[i].width() != values[i + 1].height():
                raise CommandError(f"{names[i]} is {values[i].kind()} and "
                                   f"{names[i + 1]} is {values[i + 1].kind()}")
        count = len(names)
        sizes = [values[0].height()] + [v.width() for v in values]
        cost = [[0] * count for _ in range(count)]
        split = [[0] * count for _ in range(count)]
        for length in range(2, count + 1):
            for i in range(count - length + 1):
                j = i + length - 1
                best = -1
                for k in range(i, j):
                    total = cost[i][k] + cost[k + 1][j] + sizes[i] * sizes[k + 1] * sizes[j + 1]
                    if best < 0 or total < best:
                        best = total
                        split[i][j] = k
                cost[i][j] = best

        def show(i, j):
            if i == j:
                return names[i]
            k = split[i][j]
            left = show(i, k)
            right = show(k + 1, j)
            if k > i:
                left = f"({left})"
            if j > k + 1:
                right = f"({right})"
            return f"{left} * {right}"

        plain = sum([sizes[0] * sizes[i] * sizes[i + 1] for i in range(1, count)])
        self.emit(show(0, count - 1))
        self.emit(f"{cost[0][count - 1]} multiplications instead of {plain}")


def read_block(lines, start):
    """The lines up to "end" as (number, fields), and the index behind them.

    The index is None if there is no "end".
    """
    block = []
    for i in range(start, len(lines)):
        fields = [f for f in lines[i].split(" ") if f]
        if not fields or fields[0].startswith("#"):
            continue
        if fields == ["end"]:
            return block, i + 1
        block.append((i + 1, fields))
    return block, None


def main():
    sys.setrecursionlimit(20000)
    lines = sys.stdin.read().split("\n")
    calculator = Calculator()
    i = 0
    while i < len(lines):
        line = lines[i]
        number_of_line = i + 1
        i += 1
        fields = [f for f in line.split(" ") if f]
        if not fields or fields[0].startswith("#"):
            continue
        block = []
        end = i
        if fields[0] == "matrix":
            block, end = read_block(lines, i)
        try:
            check_header(fields)
            if fields[0] != "matrix":
                calculator.run_line(line, fields)
            elif end is None:
                raise CommandError("matrix without end")
            else:
                calculator.matrix_block(fields[1], number_of_line, block)
        except CommandError as error:
            calculator.emit(f"line {number_of_line}: {error}")
        i = len(lines) if end is None else end
    if calculator.output:
        print("\n".join(calculator.output))


if __name__ == "__main__":
    main()
