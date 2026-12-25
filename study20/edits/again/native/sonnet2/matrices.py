"""Calculate exactly with matrices of fractions.

Commands are read from standard input, one per line, and answered on
standard output.  An expression is first turned into operations in postfix
order, which are then carried out one after the other.  Inside the program a
matrix is a list of rows, each a list of fractions.
"""

import math
import sys
from fractions import Fraction

MAX_SIZE = 12
MAX_PLACES = 9  # digits after the point
FRACTIONS = -1  # instead of a number of digits: print fractions
MAX_DIGITS = 12
MAX_EXPONENT = 100
MAX_ORBIT = 100
TOO_LARGE = 10 ** 40
ROOT_RANGE = 999

# The number of values that each function takes.
FUNCTIONS = {"det": 1, "trace": 1, "inv": 1, "rank": 1, "sum": 1, "id": 1,
             "zero": 2, "row": 2, "col": 2, "minor": 3, "beside": 2,
             "below": 2, "part": 5}

# The smallest and the largest number of NAMEs of the commands that take only
# NAMEs.
NAME_COMMANDS = {"matrix": (1, 1), "drop": (1, 20), "list": (0, 0),
                 "undo": (0, 0),
                 "reduce": (1, 1), "solve": (2, 2), "kernel": (1, 1),
                 "factor": (1, 1), "eigen": (1, 1), "express": (2, 13),
                 "orbit": (2, 2), "traits": (1, 1), "chain": (2, 20)}


class CommandError(Exception):
    """An error in the input; line is 0 for the line of the command."""

    def __init__(self, message, line=0):
        super().__init__(message)
        self.message = message
        self.line = line


class Line:
    """A line of the input that is neither blank nor a comment."""

    def __init__(self, number, text):
        self.number = number
        self.text = text
        self.words = text.split()


# ---------------------------------------------------------------- words

def is_digits(text):
    return text != "" and all("0" <= c <= "9" for c in text)


def is_word_char(c):
    return "a" <= c <= "z" or "A" <= c <= "Z" or "0" <= c <= "9" or c == "_"


def is_name(text):
    return ("a" <= text[0] <= "z" and text not in FUNCTIONS
            and all("a" <= c <= "z" or "0" <= c <= "9" or c == "_"
                    for c in text))


# ---------------------------------------------------------------- matrices

def kind_of(rows):
    return f"{len(rows)}x{len(rows[0])}"


def copy(rows):
    return [list(row) for row in rows]


def filled(height, width):
    return [[Fraction(0)] * width for _ in range(height)]


def identity(size):
    rows = filled(size, size)
    for i in range(size):
        rows[i][i] = Fraction(1)
    return rows


def transpose(rows):
    return [[row[c] for row in rows] for c in range(len(rows[0]))]


def scale(rows, factor):
    return [[entry * factor for entry in row] for row in rows]


def add(a, b, sign):
    """Return a + sign * b."""
    return [[x + sign * y for x, y in zip(row, other)]
            for row, other in zip(a, b)]


def multiply(a, b):
    columns = transpose(b)
    return [[sum((x * y for x, y in zip(row, column)), Fraction(0))
             for column in columns] for row in a]


def power(rows, exponent):
    """Return a matrix to a power that is not below 0."""
    result = identity(len(rows))
    while exponent > 0:
        if exponent % 2 == 1:
            result = multiply(result, rows)
        exponent //= 2
        if exponent > 0:
            rows = multiply(rows, rows)
    return result


def trace(rows):
    return sum((rows[i][i] for i in range(len(rows))), Fraction(0))


def is_zero(rows):
    return all(entry == 0 for row in rows for entry in row)


def beside(a, b):
    return [row + other for row, other in zip(a, b)]


def find_pivot(rows, start, column):
    """Return the first row from start on without 0 in the column, or -1."""
    for i in range(start, len(rows)):
        if rows[i][column] != 0:
            return i
    return -1


def reduce_rows(rows, width):
    """Bring rows to reduced row form, looking at the first width columns.

    The rows are changed.  Returns the main columns and the steps as text.
    """
    main = []
    steps = []
    for column in range(width):
        r = len(main)
        if r == len(rows):
            break
        k = find_pivot(rows, r, column)
        if k < 0:
            continue
        if k != r:
            rows[r], rows[k] = rows[k], rows[r]
            steps.append(f"swap rows {r + 1} and {k + 1}")
        if rows[r][column] != 1:
            factor = 1 / rows[r][column]
            rows[r] = [entry * factor for entry in rows[r]]
            steps.append(f"row {r + 1} * {factor}")
        for i in range(len(rows)):
            factor = rows[i][column]
            if i == r or factor == 0:
                continue
            rows[i] = [x - factor * y for x, y in zip(rows[i], rows[r])]
            sign = "-" if factor > 0 else "+"
            times = "" if abs(factor) == 1 else f"{abs(factor)} * "
            steps.append(f"row {i + 1} {sign} {times}row {r + 1}")
        main.append(column)
    return main, steps


def rank(rows):
    main, _ = reduce_rows(copy(rows), len(rows[0]))
    return len(main)


def determinant(rows):
    rows = copy(rows)
    result = Fraction(1)
    for c in range(len(rows)):
        k = find_pivot(rows, c, c)
        if k < 0:
            return Fraction(0)
        if k != c:
            rows[c], rows[k] = rows[k], rows[c]
            result = -result
        result *= rows[c][c]
        for i in range(c + 1, len(rows)):
            factor = rows[i][c] / rows[c][c]
            rows[i] = [x - factor * y for x, y in zip(rows[i], rows[c])]
    return result


def inverse(rows):
    size = len(rows)
    both = beside(rows, identity(size))
    main, _ = reduce_rows(both, size)
    if len(main) < size:
        raise CommandError("matrix has no inverse")
    return [row[size:] for row in both]


def whole_vector(vector):
    """Multiply a vector so that it is whole, without a common divisor."""
    denominator = 1
    for entry in vector:
        denominator = math.lcm(denominator, entry.denominator)
    whole = [int(entry * denominator) for entry in vector]
    divisor = 0
    for number in whole:
        divisor = math.gcd(divisor, number)
    first = [number for number in whole if number != 0][0]
    if first < 0:
        divisor = -divisor
    return [Fraction(number // divisor) for number in whole]


def kernel(rows):
    """Return a whole vector for each column that is not a main column."""
    rows = copy(rows)
    width = len(rows[0])
    main, _ = reduce_rows(rows, width)
    vectors = []
    for free in range(width):
        if free in main:
            continue
        vector = [Fraction(0)] * width
        vector[free] = Fraction(1)
        for r, column in enumerate(main):
            vector[column] = -rows[r][free]
        vectors.append(whole_vector(vector))
    return vectors


def characteristic(rows):
    """Return the factors of det(x * id - A), for the highest power first."""
    size = len(rows)
    factors = [Fraction(1)]
    product = filled(size, size)
    for k in range(1, size + 1):
        step = add(product, identity(size), factors[-1])
        product = multiply(rows, step)
        factors.append(-trace(product) / k)
    return factors


def divide_out(factors, root):
    """Divide a polynomial by x - root; return the result and the rest."""
    values = []
    value = Fraction(0)
    for factor in factors:
        value = value * root + factor
        values.append(value)
    rest = values.pop()
    return values, rest


# ---------------------------------------------------------------- printing

def decimal_text(number, places):
    """Write a number with this many digits, rounding a half away from 0."""
    if places == FRACTIONS:
        return str(number)
    whole, rest = divmod(abs(number.numerator) * 10 ** places,
                         number.denominator)
    if 2 * rest >= number.denominator:
        whole += 1
    text = str(whole).rjust(places + 1, "0")
    if places > 0:
        text = text[:-places] + "." + text[-places:]
    return "-" + text if number < 0 and whole != 0 else text


def matrix_lines(rows, places):
    texts = [[decimal_text(entry, places) for entry in row] for row in rows]
    widths = [max(len(row[c]) for row in texts) for c in range(len(texts[0]))]
    return ["  ".join(text.rjust(width) for text, width in zip(row, widths))
            for row in texts]


def vector_text(vector):
    return "(" + ", ".join(str(entry) for entry in vector) + ")"


def sum_text(factors, words):
    """Print a sum of parts with a factor and a word, which may be empty."""
    text = ""
    for factor, word in zip(factors, words):
        if factor == 0:
            continue
        size = abs(factor)
        if word == "":
            part = str(size)
        elif size == 1:
            part = word
        else:
            part = f"{size} * {word}"
        if text == "":
            text = "-" + part if factor < 0 else part
        else:
            text += (" - " if factor < 0 else " + ") + part
    return text or "0"


def polynomial_text(factors):
    words = []
    for exponent in range(len(factors) - 1, -1, -1):
        if exponent > 1:
            words.append(f"x^{exponent}")
        else:
            words.append("x" if exponent == 1 else "")
    return sum_text(factors, words)


# ---------------------------------------------------------------- expressions

class Token:
    def __init__(self, text, column):
        self.text = text
        self.column = column


class Operation:
    """A step of a calculation, which works on a stack of values.

    The type is one of:
      number, name     put a value on the stack
      index            replace a matrix, a row and a column by the entry
      + - * / negate ' ^ call    replace operands by the result
      entry            check that the last value can be an entry of a matrix
      row              check the length of a finished row against the first
      matrix           make a matrix from all entries
    """

    def __init__(self, type_name, text="", number=0):
        self.type = type_name
        self.text = text  # name of a value or function
        self.number = number  # a number, exponent, or number of values
        self.row = 0  # row and matrix: the number of this row, or of all
        self.width = 0  # row and matrix: entries in the first row


def cut(line, start):
    """Cut the line from the index start on into tokens."""
    tokens = []
    i = start
    while i < len(line):
        c = line[i]
        if c == " ":
            i += 1
            continue
        end = i + 1
        if is_word_char(c):
            while end < len(line) and is_word_char(line[end]):
                end += 1
            word = line[i:end]
            if is_digits(word):
                if len(word) > MAX_DIGITS:
                    raise CommandError(f"column {i + 1}: number too long")
            elif word not in FUNCTIONS and not is_name(word):
                raise CommandError(f"column {i + 1}: bad word {word}")
        elif c not in "-+*/^'(),;[]":
            raise CommandError(f"column {i + 1}: unexpected character {c}")
        tokens.append(Token(line[i:end], i + 1))
        i = end
    return tokens


class Parser:
    """Turns an expression into operations."""

    def __init__(self, line, start):
        self.tokens = cut(line, start)
        self.next = 0
        self.end_column = len(line.rstrip()) + 1
        self.operations = []
        self.wrong_calls = []  # (column, message)

    def parse(self):
        self.sum()
        if self.next < len(self.tokens):
            self.fail()
        if self.wrong_calls:
            raise CommandError(min(self.wrong_calls)[1])
        return self.operations

    def peek(self):
        """Return the text of the next token, or "" at the end."""
        if self.next < len(self.tokens):
            return self.tokens[self.next].text
        return ""

    def fail(self):
        """Complain about the next token."""
        if self.next == len(self.tokens):
            raise CommandError(f"column {self.end_column}: unexpected end")
        token = self.tokens[self.next]
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def accept(self, text):
        """Go on behind the next token if it is this one."""
        if self.peek() != text:
            return False
        self.next += 1
        return True

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def add(self, operation):
        self.operations.append(operation)

    def sum(self):
        self.product()
        while self.peek() in ("+", "-"):
            operator = self.peek()
            self.next += 1
            self.product()
            self.add(Operation(operator))

    def product(self):
        self.factor()
        while self.peek() in ("*", "/"):
            operator = self.peek()
            self.next += 1
            self.factor()
            self.add(Operation(operator))

    def factor(self):
        """Read an operand with what is written directly around it."""
        signs = 0
        while self.accept("-"):
            signs += 1
        self.operand()
        while self.peek() in ("'", "["):
            if self.accept("'"):
                self.add(Operation("'"))
            else:
                self.index()
        if self.accept("^"):
            sign = -1 if self.accept("-") else 1
            self.add(Operation("^", "", sign * self.number()))
        for _ in range(signs):
            self.add(Operation("negate"))

    def index(self):
        """Read [R, C] behind a matrix."""
        self.expect("[")
        self.sum()
        self.expect(",")
        self.sum()
        self.expect("]")
        self.add(Operation("index"))

    def number(self):
        text = self.peek()
        if not is_digits(text):
            self.fail()
        self.next += 1
        return int(text)

    def operand(self):
        text = self.peek()
        if self.accept("("):
            self.sum()
            self.expect(")")
        elif self.accept("["):
            self.matrix()
        elif text in FUNCTIONS:
            self.call()
        elif text != "" and is_name(text):
            self.next += 1
            self.add(Operation("name", text))
        else:
            self.add(Operation("number", "", self.number()))

    def call(self):
        token = self.tokens[self.next]
        self.next += 1
        self.expect("(")
        self.sum()
        number = 1
        while self.accept(","):
            self.sum()
            number += 1
        self.expect(")")
        expected = FUNCTIONS[token.text]
        if number != expected:
            self.wrong_calls.append(
                (token.column, f"column {token.column}: "
                               f"{token.text} takes {expected} values"))
        self.add(Operation("call", token.text, number))

    def matrix(self):
        """Read a matrix behind its [."""
        row = 0
        first = 0
        while True:
            row += 1
            entries = self.matrix_row()
            if row == 1:
                first = entries
            check = Operation("row", "", entries)
            check.row = row
            check.width = first
            self.add(check)
            if not self.accept(";"):
                break
        self.expect("]")
        whole = Operation("matrix")
        whole.row = row
        whole.width = first
        self.add(whole)

    def matrix_row(self):
        """Read a row and return the number of its entries."""
        entries = 0
        while True:
            self.sum()
            self.add(Operation("entry"))
            entries += 1
            if not self.accept(","):
                return entries


# ---------------------------------------------------------------- values

class Value:
    """A matrix, or a number, which is kept as the only entry of rows."""

    def __init__(self, rows, is_number):
        self.rows = rows
        self.is_number = is_number

    def kind(self):
        return "number" if self.is_number else kind_of(self.rows)

    def number(self):
        return self.rows[0][0]

    def is_square(self):
        return len(self.rows) == len(self.rows[0])

    def text(self):
        """Print a number, or the kind of a matrix."""
        return str(self.number()) if self.is_number else self.kind()


def number_value(number):
    return Value([[Fraction(number)]], True)


def matrix_value(rows):
    return Value(rows, False)


def check_size(value):
    """Check that the result of an operation is not too large."""
    for row in value.rows:
        for entry in row:
            if abs(entry.numerator) >= TOO_LARGE:
                raise CommandError("number too large")
            if entry.denominator >= TOO_LARGE:
                raise CommandError("number too large")
    if len(value.rows) > MAX_SIZE or len(value.rows[0]) > MAX_SIZE:
        raise CommandError("matrix too large")


def combine(operator, a, b):
    """Return the result of an operator between two values."""
    if operator == "/":
        if b.is_number:
            if b.number() == 0:
                raise CommandError("division by zero")
            return Value(scale(a.rows, 1 / b.number()), a.is_number)
    elif operator == "*":
        if b.is_number:
            return Value(scale(a.rows, b.number()), a.is_number)
        if a.is_number:
            return matrix_value(scale(b.rows, a.number()))
        if len(a.rows[0]) == len(b.rows):
            return matrix_value(multiply(a.rows, b.rows))
    elif a.kind() == b.kind():
        sign = 1 if operator == "+" else -1
        return Value(add(a.rows, b.rows, sign), a.is_number)
    raise CommandError(f"{operator} cannot take {a.kind()} and {b.kind()}")


def raise_to(value, exponent):
    if not value.is_number and not value.is_square():
        raise CommandError(f"^ cannot take {value.kind()}")
    if abs(exponent) > MAX_EXPONENT:
        raise CommandError("exponent too large")
    rows = value.rows
    if exponent < 0:
        if value.is_number and value.number() == 0:
            raise CommandError("division by zero")
        rows = inverse(rows)
    return Value(power(rows, abs(exponent)), value.is_number)


def matrix_argument(function, value, square):
    """Check that a value is a matrix, and return its rows."""
    if value.is_number or (square and not value.is_square()):
        raise CommandError(f"{function} cannot take {value.kind()}")
    return value.rows


def number_argument(function, value, high):
    """Check that a value is a whole number from 1 to high, and return it."""
    if value.is_number:
        number = value.number()
        if number.denominator == 1 and 1 <= number <= high:
            return int(number)
    raise CommandError(f"{function} cannot take {value.text()}")


def call(function, values):
    """Return the result of a function."""
    if function == "id":
        size = number_argument(function, values[0], MAX_SIZE)
        return matrix_value(identity(size))
    if function == "zero":
        height = number_argument(function, values[0], MAX_SIZE)
        width = number_argument(function, values[1], MAX_SIZE)
        return matrix_value(filled(height, width))
    a = matrix_argument(function, values[0],
                        function in ("det", "trace", "inv"))
    if function == "det":
        return number_value(determinant(a))
    if function == "trace":
        return number_value(trace(a))
    if function == "inv":
        return matrix_value(inverse(a))
    if function == "rank":
        return number_value(rank(a))
    if function == "sum":
        return number_value(sum((sum(row, Fraction(0)) for row in a),
                                Fraction(0)))
    if function == "row":
        r = number_argument(function, values[1], len(a))
        return matrix_value([a[r - 1]])
    if function == "part":
        r = number_argument(function, values[1], len(a))
        c = number_argument(function, values[2], len(a[0]))
        height = number_argument(function, values[3], len(a) - r + 1)
        width = number_argument(function, values[4], len(a[0]) - c + 1)
        return matrix_value([row[c - 1:c - 1 + width]
                             for row in a[r - 1:r - 1 + height]])
    if function == "col":
        c = number_argument(function, values[1], len(a[0]))
        return matrix_value([[row[c - 1]] for row in a])
    if function == "minor":
        r = number_argument(function, values[1], len(a))
        c = number_argument(function, values[2], len(a[0]))
        if len(a) == 1 or len(a[0]) == 1:
            raise CommandError(f"minor cannot take {kind_of(a)}")
        return matrix_value([row[:c - 1] + row[c:]
                             for row in a[:r - 1] + a[r:]])
    b = matrix_argument(function, values[1], False)
    if function == "beside" and len(a) == len(b):
        return matrix_value(beside(a, b))
    if function == "below" and len(a[0]) == len(b[0]):
        return matrix_value(a + b)
    raise CommandError(
        f"{function} cannot take {kind_of(a)} and {kind_of(b)}")


def entry_of(value, row, column):
    """Return the entry of a matrix, after checking all three values."""
    rows = matrix_argument("entry", value, False)
    r = number_argument("entry", row, len(rows))
    c = number_argument("entry", column, len(rows[0]))
    return Value([[rows[r - 1][c - 1]]], True)


def calculate(operations, known):
    """Carry out operations; known has the values of the names."""
    stack = []
    for operation in operations:
        kind = operation.type
        if kind == "number":
            stack.append(number_value(operation.number))
            continue
        if kind == "name":
            if operation.text not in known:
                raise CommandError(f"{operation.text} is not known")
            stack.append(known[operation.text])
            continue
        if kind == "entry":
            if not stack[-1].is_number:
                raise CommandError(f"[] cannot take {stack[-1].kind()}")
            continue
        if kind == "row":
            if operation.number != operation.width:
                raise CommandError(
                    f"row {operation.row} has {operation.number} entries "
                    f"instead of {operation.width}")
            continue
        if kind == "negate":
            value = stack.pop()
            stack.append(Value(scale(value.rows, Fraction(-1)),
                               value.is_number))
            continue
        if kind == "'":
            value = stack.pop()
            if value.is_number:
                raise CommandError("' cannot take number")
            stack.append(matrix_value(transpose(value.rows)))
            continue
        if kind == "index":
            column = stack.pop()
            row = stack.pop()
            result = entry_of(stack.pop(), row, column)
        elif kind == "^":
            result = raise_to(stack.pop(), operation.number)
        elif kind == "matrix":
            width = operation.width
            first = len(stack) - operation.row * width
            entries = [value.number() for value in stack[first:]]
            del stack[first:]
            result = matrix_value([entries[i:i + width]
                                   for i in range(0, len(entries), width)])
        elif kind == "call":
            first = len(stack) - operation.number
            values = stack[first:]
            del stack[first:]
            result = call(operation.text, values)
        else:
            right = stack.pop()
            left = stack.pop()
            result = combine(kind, left, right)
        check_size(result)
        stack.append(result)
    return stack[0]


# ---------------------------------------------------------------- blocks

def is_entry(text):
    numerator, slash, denominator = text.partition("/")
    if numerator.startswith("-"):
        numerator = numerator[1:]
    if not is_digits(numerator) or len(numerator) > MAX_DIGITS:
        return False
    if slash == "":
        return True
    return (is_digits(denominator) and len(denominator) <= MAX_DIGITS
            and int(denominator) != 0)


def parse_entry(text):
    numerator, slash, denominator = text.partition("/")
    return Fraction(int(numerator), int(denominator) if slash else 1)


def read_matrix(block):
    """Return the rows of a matrix from the lines of its block."""
    rows = []
    for line in block:
        for word in line.words:
            if not is_entry(word):
                raise CommandError("bad entry " + word, line.number)
        width = len(line.words)
        if width > MAX_SIZE:
            raise CommandError(f"more than {MAX_SIZE} entries", line.number)
        if rows and width != len(rows[0]):
            raise CommandError(f"{width} entries instead of {len(rows[0])}",
                               line.number)
        if len(rows) == MAX_SIZE:
            raise CommandError(f"more than {MAX_SIZE} rows", line.number)
        rows.append([parse_entry(word) for word in line.words])
    if not rows:
        raise CommandError("no rows")
    return rows


# ---------------------------------------------------------------- commands

class Calculator:
    """Keeps the values, and carries out the commands."""

    def __init__(self, output):
        self.output = output
        self.values = {}
        self.places = FRACTIONS
        # For each command that can be undone, what its names had before;
        # None for a name that had no value.
        self.history = []

    def say(self, text):
        self.output.append(text)

    def say_matrix(self, rows):
        for text in matrix_lines(rows, self.places):
            self.say(text)

    def let(self, line):
        """Carry out let NAME = EXPR."""
        words = line.words
        if len(words) < 4:
            raise CommandError("wrong number of fields")
        if not is_name(words[1]):
            raise CommandError("bad field " + words[1])
        if words[2] != "=":
            raise CommandError("bad field " + words[2])
        operations = Parser(line.text, line.text.index("=") + 1).parse()
        self.store(words[1], calculate(operations, self.values))

    def store(self, name, value):
        self.history.append({name: self.values.get(name)})
        self.values[name] = value

    def drop(self, names):
        for i, name in enumerate(names):
            if name not in self.values:
                raise CommandError(f"{name} is not known")
            if name in names[:i]:
                raise CommandError(f"{name} is there twice")
        before = {}
        for name in names:
            before[name] = self.values.pop(name)
        self.history.append(before)

    def undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        before = self.history.pop()
        for name in sorted(before):
            value = before[name]
            if value is None:
                del self.values[name]
                self.say(f"{name} is gone")
            else:
                self.values[name] = value
                self.say(f"{name}: {value.text()}")

    def set_digits(self, fields):
        """Carry out digits N or digits off."""
        if len(fields) != 1:
            raise CommandError("wrong number of fields")
        field = fields[0]
        if field == "off":
            self.places = FRACTIONS
        elif is_digits(field) and int(field) <= MAX_PLACES:
            self.places = int(field)
        else:
            raise CommandError("bad field " + field)

    def print_value(self, line):
        """Carry out print EXPR."""
        if len(line.words) < 2:
            raise CommandError("wrong number of fields")
        start = line.text.index("print") + len("print")
        value = calculate(Parser(line.text, start).parse(), self.values)
        self.say_matrix(value.rows)

    def run(self, command, names):
        """Carry out a command that takes only names, except matrix."""
        if command == "drop":
            self.drop(names)
            return
        if command == "undo":
            self.undo()
            return
        for name in names:
            if name not in self.values:
                raise CommandError(f"{name} is not known")
            if self.values[name].is_number:
                raise CommandError(f"{name} is a number")
        if command == "list":
            self.list_values()
        elif command == "reduce":
            self.reduce(names[0])
        elif command == "solve":
            self.solve(names[0], names[1])
        elif command == "kernel":
            vectors = kernel(self.values[names[0]].rows)
            self.say(f"dimension {len(vectors)}")
            for vector in vectors:
                self.say(vector_text(vector))
        elif command == "factor":
            self.factor(names[0])
        elif command == "eigen":
            self.eigen(names[0])
        elif command == "express":
            self.express(names[0], names[1:])
        elif command == "orbit":
            self.orbit(names[0], names[1])
        elif command == "traits":
            self.traits(names[0])
        elif command == "chain":
            self.chain(names)

    def check_square(self, name):
        value = self.values[name]
        if not value.is_square():
            raise CommandError(f"{name} is {value.kind()}, not square")

    def check_kind(self, name, kind):
        """Check that a matrix is of this kind."""
        value = self.values[name]
        if value.kind() != kind:
            raise CommandError(f"{name} is {value.kind()}, not {kind}")

    def list_values(self):
        for name in sorted(self.values):
            self.say(f"{name}: {self.values[name].text()}")
        if not self.values:
            self.say("nothing known")

    def reduce(self, name):
        rows = copy(self.values[name].rows)
        _, steps = reduce_rows(rows, len(rows[0]))
        for step in steps:
            self.say(step)
        self.say(f"{len(steps)} steps")
        self.say_matrix(rows)

    def solve(self, name, right_name):
        a = self.values[name].rows
        self.check_kind(right_name, f"{len(a)}x1")
        rows = beside(a, self.values[right_name].rows)
        width = len(a[0])
        main, _ = reduce_rows(rows, width)
        if any(row[width] != 0 for row in rows[len(main):]):
            self.say("no solution")
            return
        free = [column for column in range(width) if column not in main]
        words = [""] + [f"x{column + 1}" for column in free]
        for column in range(width):
            if column in main:
                row = rows[main.index(column)]
                factors = [row[width]] + [-row[c] for c in free]
                self.say(f"x{column + 1} = {sum_text(factors, words)}")
            else:
                self.say(f"x{column + 1} is free")

    def factor(self, name):
        self.check_square(name)
        upper = copy(self.values[name].rows)
        size = len(upper)
        lower = identity(size)
        order = list(range(1, size + 1))
        for c in range(size):
            k = find_pivot(upper, c, c)
            if k < 0:
                raise CommandError(f"{name} has no inverse")
            if k != c:
                upper[c], upper[k] = upper[k], upper[c]
                order[c], order[k] = order[k], order[c]
                for j in range(c):
                    lower[c][j], lower[k][j] = lower[k][j], lower[c][j]
            for i in range(c + 1, size):
                multiple = upper[i][c] / upper[c][c]
                lower[i][c] = multiple
                upper[i] = [x - multiple * y
                            for x, y in zip(upper[i], upper[c])]
        self.say("rows " + " ".join(str(number) for number in order))
        self.say("lower")
        self.say_matrix(lower)
        self.say("upper")
        self.say_matrix(upper)

    def eigen(self, name):
        self.check_square(name)
        rows = self.values[name].rows
        left = characteristic(rows)
        self.say("polynomial " + polynomial_text(left))
        for root in range(-ROOT_RANGE, ROOT_RANGE + 1):
            times = 0
            while len(left) > 1:
                quotient, rest = divide_out(left, root)
                if rest != 0:
                    break
                left = quotient
                times += 1
            if times > 0:
                shifted = add(rows, identity(len(rows)), -root)
                vectors = " ".join(vector_text(v) for v in kernel(shifted))
                self.say(f"value {root}, {times} times: {vectors}")
        if len(left) > 1:
            self.say("rest " + polynomial_text(left))

    def express(self, name, others):
        target = self.values[name]
        for other in others:
            self.check_kind(other, target.kind())
        rows = []
        for r in range(len(target.rows)):
            for c in range(len(target.rows[0])):
                row = [self.values[other].rows[r][c] for other in others]
                rows.append(row + [target.rows[r][c]])
        width = len(others)
        main, _ = reduce_rows(rows, width)
        if any(row[width] != 0 for row in rows[len(main):]):
            self.say("not possible")
            return
        factors = [Fraction(0)] * width
        for r, column in enumerate(main):
            factors[column] = rows[r][width]
        self.say(f"{name} = {sum_text(factors, others)}")

    def orbit(self, name, vector_name):
        self.check_square(name)
        a = self.values[name].rows
        self.check_kind(vector_name, f"{len(a)}x1")
        vector = self.values[vector_name].rows
        seen = [vector]
        for step in range(1, MAX_ORBIT + 1):
            vector = multiply(a, vector)
            if vector in seen:
                text = vector_text([row[0] for row in vector])
                self.say(f"back after {step} steps to step "
                         f"{seen.index(vector)}: {text}")
                return
            seen.append(vector)
        self.say(f"never back in {MAX_ORBIT} steps")

    def traits(self, name):
        value = self.values[name]
        rows = value.rows
        words = [f"{name}: {value.kind()}", f"rank {rank(rows)}"]
        if value.is_square():
            words += square_traits(rows)
        if all(sum(row, Fraction(0)) == 1 and min(row) >= 0 for row in rows):
            words.append("stochastic")
        self.say(", ".join(words))

    def chain(self, names):
        matrices = [self.values[name] for name in names]
        for i in range(len(names) - 1):
            if len(matrices[i].rows[0]) != len(matrices[i + 1].rows):
                raise CommandError(
                    f"{names[i]} is {matrices[i].kind()} and "
                    f"{names[i + 1]} is {matrices[i + 1].kind()}")
        sizes = [len(matrix.rows) for matrix in matrices]
        sizes.append(len(matrices[-1].rows[0]))
        cost, text = cheapest_order(names, sizes)
        simple = sum(sizes[0] * sizes[i] * sizes[i + 1]
                     for i in range(1, len(names)))
        self.say(text)
        self.say(f"{cost} multiplications instead of {simple}")


def is_permutation(rows):
    """Tell whether every row has one 1 and otherwise only 0."""
    for row in rows:
        ones = sum(1 for entry in row if entry == 1)
        zeros = sum(1 for entry in row if entry == 0)
        if ones != 1 or zeros != len(row) - 1:
            return False
    return True


def square_traits(rows):
    """Return the words that are right for a square matrix, in order."""
    size = len(rows)
    turned = transpose(rows)
    upper = all(rows[r][c] == 0 for r in range(size) for c in range(r))
    lower = all(turned[r][c] == 0 for r in range(size) for c in range(r))
    traits = [
        ("square", True),
        ("symmetric", turned == rows),
        ("skew", turned == scale(rows, Fraction(-1))),
        ("diagonal", upper and lower),
        ("upper", upper),
        ("lower", lower),
        ("invertible", rank(rows) == size),
        ("orthogonal", multiply(rows, turned) == identity(size)),
        ("permutation", is_permutation(rows) and is_permutation(turned)),
        ("idempotent", multiply(rows, rows) == rows),
        ("nilpotent", is_zero(power(rows, size))),
    ]
    return [word for word, right in traits if right]


def cheapest_order(names, sizes):
    """Return the cost and the text of the cheapest order of a product.

    Matrix i has sizes[i] rows and sizes[i + 1] columns.
    """
    number = len(names)
    costs = [[0] * number for _ in range(number)]
    texts = [[""] * number for _ in range(number)]
    for i in range(number):
        texts[i][i] = names[i]
    for length in range(2, number + 1):
        for i in range(number - length + 1):
            j = i + length - 1
            best = -1
            split = i
            for k in range(i, j):
                cost = (costs[i][k] + costs[k + 1][j]
                        + sizes[i] * sizes[k + 1] * sizes[j + 1])
                if best < 0 or cost < best:
                    best = cost
                    split = k
            left = texts[i][split]
            right = texts[split + 1][j]
            if split > i:
                left = f"({left})"
            if split + 1 < j:
                right = f"({right})"
            costs[i][j] = best
            texts[i][j] = f"{left} * {right}"
    return costs[0][number - 1], texts[0][number - 1]


# ---------------------------------------------------------------- input

def read_lines(text):
    """Return the lines of the input without blank lines and comments."""
    lines = []
    for i, content in enumerate(text.split("\n")):
        line = Line(i + 1, content)
        if line.words and not line.words[0].startswith("#"):
            lines.append(line)
    return lines


def check_names(command, names):
    """Check the fields of a command that takes only names."""
    least, most = NAME_COMMANDS[command]
    if not least <= len(names) <= most:
        raise CommandError("wrong number of fields")
    for name in names:
        if not is_name(name):
            raise CommandError("bad field " + name)


def run_program(text):
    """Run all commands and return the lines of the output."""
    output = []
    calculator = Calculator(output)
    lines = read_lines(text)
    position = 0
    while position < len(lines):
        line = lines[position]
        position += 1
        command = line.words[0]
        names = line.words[1:]
        block = []
        ended = True
        if command == "matrix":
            ended = False
            while position < len(lines) and not ended:
                if lines[position].words == ["end"]:
                    ended = True
                else:
                    block.append(lines[position])
                position += 1
        try:
            if command == "let":
                calculator.let(line)
            elif command == "print":
                calculator.print_value(line)
            elif command == "digits":
                calculator.set_digits(names)
            elif command not in NAME_COMMANDS:
                raise CommandError("unknown command " + command)
            else:
                check_names(command, names)
                if not ended:
                    raise CommandError("matrix without end")
                if command == "matrix":
                    calculator.store(names[0],
                                     matrix_value(read_matrix(block)))
                else:
                    calculator.run(command, names)
        except CommandError as error:
            output.append(f"line {error.line or line.number}: {error.message}")
    return output


def main():
    sys.setrecursionlimit(10000)  # for deeply nested expressions
    output = run_program(sys.stdin.read())
    if output:
        print("\n".join(output))


if __name__ == "__main__":
    main()
