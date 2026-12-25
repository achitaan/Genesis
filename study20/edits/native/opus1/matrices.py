"""A calculator for matrices of fractions, with exact results."""
import sys
from fractions import Fraction
from math import gcd

FUNCTIONS = {
    "det": 1, "trace": 1, "inv": 1, "rank": 1, "sum": 1, "id": 1,
    "zero": 2, "row": 2, "col": 2, "minor": 3, "beside": 2, "below": 2, "part": 5,
}
NAME_COUNTS = {
    "drop": (1, 20), "undo": (0, 0), "list": (0, 0), "reduce": (1, 1), "solve": (2, 2),
    "kernel": (1, 1), "factor": (1, 1), "eigen": (1, 1), "express": (2, 13),
    "orbit": (2, 2), "traits": (1, 1), "chain": (2, 20),
}
SYMBOLS = "-+*/^'(),;[]"
MAX_DIGITS = 12
MAX_SIZE = 12
MAX_DECIMALS = 9
FRACTIONS = -1          # instead of a number of decimals: print fractions
TOO_LARGE = 10 ** 40


class CommandError(Exception):
    pass


class Value:
    """A number or a matrix. A number is kept as the only entry of its rows."""

    def __init__(self, rows, is_number=False):
        self.rows = rows
        self.is_number = is_number

    @property
    def height(self):
        return len(self.rows)

    @property
    def width(self):
        return len(self.rows[0])

    @property
    def number(self):
        return self.rows[0][0]

    def kind(self):
        if self.is_number:
            return "number"
        return f"{self.height}x{self.width}"

    def is_square(self):
        return not self.is_number and self.height == self.width


def scalar(number):
    return Value([[Fraction(number)]], True)


# ---------------------------------------------------------------- arithmetic

def identity(size):
    return [[Fraction(int(i == j)) for j in range(size)] for i in range(size)]


def zeros(height, width):
    return [[Fraction(0)] * width for _ in range(height)]


def transpose(rows):
    return [[row[j] for row in rows] for j in range(len(rows[0]))]


def multiply(a, b):
    columns = transpose(b)
    return [[sum((x * y for x, y in zip(row, column)), Fraction(0)) for column in columns]
            for row in a]


def scale(rows, factor):
    return [[entry * factor for entry in row] for row in rows]


def reduce_rows(matrix, limit):
    """Bring a copy to reduced row form, looking for main columns below limit.

    Returns the rows, the steps taken and the main columns.
    """
    rows = [list(row) for row in matrix]
    steps = []
    main = []
    r = 0
    for column in range(limit):
        if r == len(rows):
            break
        k = r
        while k < len(rows) and rows[k][column] == 0:
            k += 1
        if k == len(rows):
            continue
        if k != r:
            rows[r], rows[k] = rows[k], rows[r]
            steps.append(f"swap rows {r + 1} and {k + 1}")
        if rows[r][column] != 1:
            factor = 1 / rows[r][column]
            rows[r] = [entry * factor for entry in rows[r]]
            steps.append(f"row {r + 1} * {factor}")
        for i in range(len(rows)):
            e = rows[i][column]
            if i == r or e == 0:
                continue
            rows[i] = [x - e * y for x, y in zip(rows[i], rows[r])]
            sign = "+" if e < 0 else "-"
            size = "" if abs(e) == 1 else f"{abs(e)} * "
            steps.append(f"row {i + 1} {sign} {size}row {r + 1}")
        main.append(column)
        r += 1
    return rows, steps, main


def rank_of(rows):
    return len(reduce_rows(rows, len(rows[0]))[2])


def determinant(matrix):
    rows = [list(row) for row in matrix]
    size = len(rows)
    result = Fraction(1)
    for c in range(size):
        k = c
        while k < size and rows[k][c] == 0:
            k += 1
        if k == size:
            return Fraction(0)
        if k != c:
            rows[c], rows[k] = rows[k], rows[c]
            result = -result
        result *= rows[c][c]
        for i in range(c + 1, size):
            factor = rows[i][c] / rows[c][c]
            rows[i] = [x - factor * y for x, y in zip(rows[i], rows[c])]
    return result


def inverse(matrix):
    size = len(matrix)
    augmented = [list(row) + extra for row, extra in zip(matrix, identity(size))]
    rows, _, main = reduce_rows(augmented, size)
    if len(main) < size:
        raise CommandError("matrix has no inverse")
    return [row[size:] for row in rows]


def power(matrix, exponent):
    result = identity(len(matrix))
    base = matrix
    while exponent > 0:
        if exponent % 2 == 1:
            result = multiply(result, base)
        exponent //= 2
        if exponent > 0:
            base = multiply(base, base)
    return result


def checked(value):
    """The result of an operation, if it is not too large."""
    for row in value.rows:
        for entry in row:
            if abs(entry.numerator) >= TOO_LARGE or entry.denominator >= TOO_LARGE:
                raise CommandError("number too large")
    if value.height > MAX_SIZE or value.width > MAX_SIZE:
        raise CommandError("matrix too large")
    return value


def whole_vector(vector):
    """The multiple with whole entries without a common divisor, first one positive."""
    common = 1
    for entry in vector:
        common = common * entry.denominator // gcd(common, entry.denominator)
    numbers = [int(entry * common) for entry in vector]
    divisor = 0
    for number in numbers:
        divisor = gcd(divisor, number)
    if divisor == 0:
        return numbers
    for number in numbers:
        if number != 0:
            if number < 0:
                divisor = -divisor
            break
    return [number // divisor for number in numbers]


def show_vector(vector):
    inner = ", ".join([str(entry) for entry in vector])
    return f"({inner})"


def show_number(number, decimals):
    """A fraction, or a decimal with so many digits after the point."""
    if decimals == FRACTIONS:
        return str(number)
    scaled = abs(number) * 10 ** decimals
    rounded = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    sign = "-" if number < 0 and rounded > 0 else ""
    if decimals == 0:
        return f"{sign}{rounded}"
    digits = str(rounded).rjust(decimals + 1, "0")
    return f"{sign}{digits[:-decimals]}.{digits[-decimals:]}"


def kernel_vectors(matrix):
    width = len(matrix[0])
    rows, _, main = reduce_rows(matrix, width)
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


def show_sum(parts):
    """A sum of (factor, word) parts."""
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
    return text or "0"


def characteristic(matrix):
    """The coefficients of det(x * id - A), from the highest power down."""
    size = len(matrix)
    coefficients = [Fraction(1)]
    current = identity(size)
    for k in range(1, size + 1):
        product = multiply(matrix, current)
        c = -sum((product[i][i] for i in range(size)), Fraction(0)) / k
        coefficients.append(c)
        for i in range(size):
            product[i][i] += c
        current = product
    return coefficients


def show_polynomial(coefficients):
    degree = len(coefficients) - 1
    parts = []
    for index, factor in enumerate(coefficients):
        exponent = degree - index
        if exponent > 1:
            word = f"x^{exponent}"
        elif exponent == 1:
            word = "x"
        else:
            word = ""
        parts.append((factor, word))
    return show_sum(parts)


def divide_by_root(coefficients, root):
    """Divide a polynomial by x - root; returns the quotient and the remainder."""
    quotient = []
    carry = Fraction(0)
    for coefficient in coefficients:
        carry = carry * root + coefficient
        quotient.append(carry)
    remainder = quotient.pop()
    return quotient, remainder


# ---------------------------------------------------------------- expressions

class Token:
    def __init__(self, text, kind, column):
        self.text = text
        self.kind = kind      # "number", "name", "function", "symbol" or "end"
        self.column = column


class Node:
    def __init__(self, op, args, text="", column=0):
        self.op = op
        self.args = args
        self.text = text
        self.column = column


def is_word_char(char):
    return char.isalnum() or char == "_"


def is_number_text(text):
    return text.isdigit()


def is_name_shape(text):
    if not text or not "a" <= text[0] <= "z":
        return False
    for char in text:
        if not ("a" <= char <= "z" or "0" <= char <= "9" or char == "_"):
            return False
    return True


def is_name(text):
    return is_name_shape(text) and text not in FUNCTIONS


def tokenize(line, start):
    tokens = []
    position = start
    while position < len(line):
        char = line[position]
        column = position + 1
        if char == " ":
            position += 1
        elif is_word_char(char):
            end = position
            while end < len(line) and is_word_char(line[end]):
                end += 1
            word = line[position:end]
            if is_number_text(word):
                if len(word) > MAX_DIGITS:
                    raise CommandError(f"column {column}: number too long")
                kind = "number"
            elif word in FUNCTIONS:
                kind = "function"
            elif is_name_shape(word):
                kind = "name"
            else:
                raise CommandError(f"column {column}: bad word {word}")
            tokens.append(Token(word, kind, column))
            position = end
        elif char in SYMBOLS:
            tokens.append(Token(char, "symbol", column))
            position += 1
        else:
            raise CommandError(f"column {column}: unexpected character {char}")
    tokens.append(Token("", "end", len(line.rstrip(" ")) + 1))
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0
        self.calls = []

    def peek(self):
        return self.tokens[self.index]

    def take(self):
        token = self.peek()
        self.index += 1
        return token

    def accept(self, text):
        if self.peek().text == text:
            self.index += 1
            return True
        return False

    def fail(self):
        token = self.peek()
        if token.kind == "end":
            raise CommandError(f"column {token.column}: unexpected end")
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def parse(self):
        node = self.expression()
        if self.peek().kind != "end":
            self.fail()
        wrong = [call for call in self.calls if len(call.args) != FUNCTIONS[call.text]]
        if wrong:
            first = min(wrong, key=lambda call: call.column)
            raise CommandError(f"column {first.column}: {first.text} takes "
                               f"{FUNCTIONS[first.text]} values")
        return node

    def expression(self):
        node = self.product()
        while self.peek().text in ("+", "-"):
            op = self.take().text
            node = Node(op, [node, self.product()])
        return node

    def product(self):
        node = self.signed()
        while self.peek().text in ("*", "/"):
            op = self.take().text
            node = Node(op, [node, self.signed()])
        return node

    def signed(self):
        if self.accept("-"):
            return Node("negate", [self.signed()])
        return self.powered()

    def powered(self):
        node = self.primary()
        while self.peek().text in ("'", "["):
            if self.take().text == "'":
                node = Node("'", [node])
            else:
                row = self.expression()
                self.expect(",")
                node = Node("entry", [node, row, self.expression()])
                self.expect("]")
        if self.accept("^"):
            sign = "-" if self.accept("-") else ""
            if self.peek().kind != "number":
                self.fail()
            node = Node("^", [node], sign + self.take().text)
        return node

    def values(self):
        result = [self.expression()]
        while self.accept(","):
            result.append(self.expression())
        return result

    def primary(self):
        token = self.peek()
        if token.kind == "number":
            self.take()
            return Node("number", [], token.text)
        if token.kind == "name":
            self.take()
            return Node("name", [], token.text)
        if token.kind == "function":
            self.take()
            self.expect("(")
            node = Node("call", self.values(), token.text, token.column)
            self.expect(")")
            self.calls.append(node)
            return node
        if self.accept("("):
            node = self.expression()
            self.expect(")")
            return node
        if self.accept("["):
            rows = [Node("entries", self.values())]
            while self.accept(";"):
                rows.append(Node("entries", self.values()))
            self.expect("]")
            return Node("matrix", rows)
        self.fail()
        return Node("number", [], "0")


# ---------------------------------------------------------------- evaluation

def add_or_subtract(op, a, b):
    if a.kind() != b.kind():
        raise CommandError(f"{op} cannot take {a.kind()} and {b.kind()}")
    sign = 1 if op == "+" else -1
    rows = [[x + sign * y for x, y in zip(p, q)] for p, q in zip(a.rows, b.rows)]
    return Value(rows, a.is_number)


def times(a, b):
    if a.is_number:
        return Value(scale(b.rows, a.number), b.is_number)
    if b.is_number:
        return Value(scale(a.rows, b.number))
    if a.width != b.height:
        raise CommandError(f"* cannot take {a.kind()} and {b.kind()}")
    return Value(multiply(a.rows, b.rows))


def over(a, b):
    if not b.is_number:
        raise CommandError(f"/ cannot take {a.kind()} and {b.kind()}")
    if b.number == 0:
        raise CommandError("division by zero")
    return Value(scale(a.rows, 1 / b.number), a.is_number)


def raise_to(a, exponent):
    if not a.is_number and not a.is_square():
        raise CommandError(f"^ cannot take {a.kind()}")
    if exponent > 100 or exponent < -100:
        raise CommandError("exponent too large")
    if a.is_number:
        if a.number == 0 and exponent < 0:
            raise CommandError("division by zero")
        return scalar(a.number ** exponent)
    rows = a.rows
    if exponent < 0:
        rows = inverse(rows)
    return Value(power(rows, abs(exponent)))


def need_matrix(function, value, square=False):
    if value.is_number or (square and not value.is_square()):
        raise CommandError(f"{function} cannot take {value.kind()}")


def need_whole(function, value, high):
    """The number of a value that must be a whole number from 1 to high."""
    if not value.is_number:
        raise CommandError(f"{function} cannot take {value.kind()}")
    number = value.number
    if number.denominator != 1 or not 1 <= number <= high:
        raise CommandError(f"{function} cannot take {number}")
    return int(number)


def entry_of(a, row, column):
    need_matrix("entry", a)
    r = need_whole("entry", row, a.height)
    c = need_whole("entry", column, a.width)
    return scalar(a.rows[r - 1][c - 1])


def part_of(a, args):
    """The part of a matrix; args are its first row and column and its size."""
    top = need_whole("part", args[0], a.height) - 1
    left = need_whole("part", args[1], a.width) - 1
    height = need_whole("part", args[2], a.height - top)
    width = need_whole("part", args[3], a.width - left)
    return Value([row[left:left + width] for row in a.rows[top:top + height]])


def call(function, args):
    first = args[0]
    if function == "id":
        return Value(identity(need_whole(function, first, MAX_SIZE)))
    if function == "zero":
        height = need_whole(function, first, MAX_SIZE)
        return Value(zeros(height, need_whole(function, args[1], MAX_SIZE)))
    need_matrix(function, first, function in ("det", "trace", "inv"))
    if function == "det":
        return scalar(determinant(first.rows))
    if function == "trace":
        return scalar(sum((first.rows[i][i] for i in range(first.height)), Fraction(0)))
    if function == "inv":
        return Value(inverse(first.rows))
    if function == "rank":
        return scalar(rank_of(first.rows))
    if function == "sum":
        return scalar(sum((entry for row in first.rows for entry in row), Fraction(0)))
    if function == "row":
        r = need_whole(function, args[1], first.height)
        return Value([list(first.rows[r - 1])])
    if function == "col":
        c = need_whole(function, args[1], first.width)
        return Value([[row[c - 1]] for row in first.rows])
    if function == "minor":
        r = need_whole(function, args[1], first.height)
        c = need_whole(function, args[2], first.width)
        if first.height == 1 or first.width == 1:
            raise CommandError(f"minor cannot take {first.kind()}")
        return Value([row[:c - 1] + row[c:]
                      for index, row in enumerate(first.rows) if index != r - 1])
    if function == "part":
        return part_of(first, args[1:])
    second = args[1]
    need_matrix(function, second)
    if function == "beside":
        if first.height == second.height:
            return Value([p + q for p, q in zip(first.rows, second.rows)])
    elif first.width == second.width:
        return Value(first.rows + second.rows)
    raise CommandError(f"{function} cannot take {first.kind()} and {second.kind()}")


def build_matrix(node, known):
    rows = []
    for number, entries in enumerate(node.args, 1):
        row = []
        for entry in entries.args:
            value = evaluate(entry, known)
            if not value.is_number:
                raise CommandError(f"[] cannot take {value.kind()}")
            row.append(value.number)
        if rows and len(row) != len(rows[0]):
            raise CommandError(f"row {number} has {len(row)} entries instead of {len(rows[0])}")
        rows.append(row)
    return checked(Value(rows))


def evaluate(node, known):
    op = node.op
    if op == "number":
        return scalar(int(node.text))
    if op == "name":
        if node.text not in known:
            raise CommandError(f"{node.text} is not known")
        return known[node.text]
    if op == "matrix":
        return build_matrix(node, known)
    args = [evaluate(arg, known) for arg in node.args]
    a = args[0]
    if op == "negate":
        return Value(scale(a.rows, -1), a.is_number)
    if op == "'":
        if a.is_number:
            raise CommandError("' cannot take number")
        return Value(transpose(a.rows))
    if op == "entry":
        return checked(entry_of(a, args[1], args[2]))
    if op == "^":
        return checked(raise_to(a, int(node.text)))
    if op == "call":
        return checked(call(node.text, args))
    if op in ("+", "-"):
        return checked(add_or_subtract(op, a, args[1]))
    if op == "*":
        return checked(times(a, args[1]))
    return checked(over(a, args[1]))


# ---------------------------------------------------------------- commands

def parse_entry(text):
    """The fraction written as an entry of a matrix block, or None."""
    body = text[1:] if text.startswith("-") else text
    pieces = body.split("/")
    if len(pieces) > 2:
        return None
    for piece in pieces:
        if not is_number_text(piece) or len(piece) > MAX_DIGITS:
            return None
    denominator = int(pieces[1]) if len(pieces) == 2 else 1
    if denominator == 0:
        return None
    number = Fraction(int(pieces[0]), denominator)
    return -number if text.startswith("-") else number


def split_fields(line):
    return [field for field in line.split(" ") if field]


def is_permutation(rows):
    """Whether every row and every column has one 1 and otherwise only 0."""
    for line in rows + transpose(rows):
        if line.count(1) != 1 or line.count(0) != len(line) - 1:
            return False
    return True


def is_ignored(fields):
    return not fields or fields[0].startswith("#")


def column_after(line, words):
    """The position behind the first words of a line."""
    position = 0
    for word in words:
        position = line.index(word, position) + len(word)
    return position


class Calculator:
    def __init__(self, lines):
        self.lines = lines
        self.index = 0
        self.known = {}
        self.changes = []         # for undo: the old values of each command
        self.decimals = FRACTIONS
        self.output = []

    def emit(self, text):
        self.output.append(text)

    def error(self, number, message):
        self.emit(f"line {number}: {message}")

    def set_value(self, name, value):
        self.changes.append({name: self.known.get(name)})
        self.known[name] = value

    def emit_matrix(self, rows):
        cells = [[show_number(entry, self.decimals) for entry in row] for row in rows]
        widths = [max([len(row[j]) for row in cells]) for j in range(len(cells[0]))]
        for row in cells:
            self.emit("  ".join([cell.rjust(width) for cell, width in zip(row, widths)]))

    def run(self):
        while self.index < len(self.lines):
            line = self.lines[self.index]
            self.index += 1
            number = self.index
            fields = split_fields(line)
            if is_ignored(fields):
                continue
            try:
                if fields[0] == "matrix":
                    self.matrix_block(number, fields[1:])
                else:
                    self.command(line, fields)
            except CommandError as error:
                self.error(number, str(error))

    def take_block(self):
        """The numbered fields of the lines of a block, and whether it has an end."""
        block = []
        while self.index < len(self.lines):
            fields = split_fields(self.lines[self.index])
            self.index += 1
            if fields == ["end"]:
                return block, True
            if not is_ignored(fields):
                block.append((self.index, fields))
        return block, False

    def matrix_block(self, number, fields):
        block, ended = self.take_block()
        if len(fields) != 1:
            raise CommandError("wrong number of fields")
        name = fields[0]
        if not is_name(name):
            raise CommandError(f"bad field {name}")
        if not ended:
            raise CommandError("matrix without end")
        if not block:
            raise CommandError("no rows")
        rows = []
        for line_number, entries in block:
            row = []
            for text in entries:
                entry = parse_entry(text)
                if entry is None:
                    self.error(line_number, f"bad entry {text}")
                    return
                row.append(entry)
            if len(row) > MAX_SIZE:
                self.error(line_number, f"more than {MAX_SIZE} entries")
                return
            if rows and len(row) != len(rows[0]):
                self.error(line_number, f"{len(row)} entries instead of {len(rows[0])}")
                return
            if len(rows) == MAX_SIZE:
                self.error(line_number, f"more than {MAX_SIZE} rows")
                return
            rows.append(row)
        self.set_value(name, Value(rows))

    def command(self, line, fields):
        word = fields[0]
        args = fields[1:]
        if word == "let":
            if len(args) < 3:
                raise CommandError("wrong number of fields")
            if not is_name(args[0]):
                raise CommandError(f"bad field {args[0]}")
            if args[1] != "=":
                raise CommandError(f"bad field {args[1]}")
            start = column_after(line, fields[:3])
            self.set_value(args[0], self.calculate(line, start))
        elif word == "print":
            if not args:
                raise CommandError("wrong number of fields")
            value = self.calculate(line, column_after(line, fields[:1]))
            self.emit_matrix(value.rows)
        elif word == "digits":
            if len(args) != 1:
                raise CommandError("wrong number of fields")
            self.set_digits(args[0])
        elif word in NAME_COUNTS:
            low, high = NAME_COUNTS[word]
            if not low <= len(args) <= high:
                raise CommandError("wrong number of fields")
            for name in args:
                if not is_name(name):
                    raise CommandError(f"bad field {name}")
            self.named_command(word, args)
        else:
            raise CommandError(f"unknown command {word}")

    def calculate(self, line, start):
        node = Parser(tokenize(line, start)).parse()
        return evaluate(node, self.known)

    def set_digits(self, field):
        if field == "off":
            self.decimals = FRACTIONS
        elif is_number_text(field) and int(field) <= MAX_DECIMALS:
            self.decimals = int(field)
        else:
            raise CommandError(f"bad field {field}")

    def named_command(self, word, names):
        if word == "list":
            self.list_values()
            return
        if word == "drop":
            self.drop(names)
            return
        if word == "undo":
            self.undo()
            return
        for name in names:
            if name not in self.known:
                raise CommandError(f"{name} is not known")
        for name in names:
            if self.known[name].is_number:
                raise CommandError(f"{name} is a number")
        values = [self.known[name] for name in names]
        if word == "reduce":
            self.reduce(values[0])
        elif word == "solve":
            self.solve(names, values)
        elif word == "kernel":
            vectors = kernel_vectors(values[0].rows)
            self.emit(f"dimension {len(vectors)}")
            for vector in vectors:
                self.emit(show_vector(vector))
        elif word == "factor":
            self.factor(names[0], values[0])
        elif word == "eigen":
            self.eigen(names[0], values[0])
        elif word == "express":
            self.express(names, values)
        elif word == "orbit":
            self.orbit(names, values)
        elif word == "traits":
            self.traits(names[0], values[0])
        else:
            self.chain(names, values)

    def drop(self, names):
        for index, name in enumerate(names):
            if name not in self.known:
                raise CommandError(f"{name} is not known")
            if name in names[:index]:
                raise CommandError(f"{name} is there twice")
        self.changes.append({name: self.known[name] for name in names})
        for name in names:
            del self.known[name]

    def undo(self):
        if not self.changes:
            raise CommandError("nothing to undo")
        old = self.changes.pop()
        for name in sorted(old):
            value = old[name]
            if value is None:
                del self.known[name]
                self.emit(f"{name} is gone")
            else:
                self.known[name] = value
                self.list_value(name)

    def list_values(self):
        if not self.known:
            self.emit("nothing known")
        for name in sorted(self.known):
            self.list_value(name)

    def list_value(self, name):
        value = self.known[name]
        if value.is_number:
            self.emit(f"{name}: {value.number}")
        else:
            self.emit(f"{name}: {value.kind()}")

    def reduce(self, value):
        rows, steps, _ = reduce_rows(value.rows, value.width)
        for step in steps:
            self.emit(step)
        self.emit(f"{len(steps)} steps")
        self.emit_matrix(rows)

    def solve(self, names, values):
        a, b = values
        if b.width != 1 or b.height != a.height:
            raise CommandError(f"{names[1]} is {b.kind()}, not {a.height}x1")
        augmented = [p + q for p, q in zip(a.rows, b.rows)]
        rows, _, main = reduce_rows(augmented, a.width)
        for row in rows[len(main):]:
            if row[a.width] != 0:
                self.emit("no solution")
                return
        free = [column for column in range(a.width) if column not in main]
        for column in range(a.width):
            if column in free:
                self.emit(f"x{column + 1} is free")
                continue
            row = rows[main.index(column)]
            parts = [(row[a.width], "")]
            for other in free:
                parts.append((-row[other], f"x{other + 1}"))
            self.emit(f"x{column + 1} = {show_sum(parts)}")

    def need_square(self, name, value):
        if not value.is_square():
            raise CommandError(f"{name} is {value.kind()}, not square")

    def factor(self, name, value):
        self.need_square(name, value)
        size = value.height
        upper = [list(row) for row in value.rows]
        lower = zeros(size, size)
        order = list(range(1, size + 1))
        for c in range(size):
            k = c
            while k < size and upper[k][c] == 0:
                k += 1
            if k == size:
                raise CommandError(f"{name} has no inverse")
            if k != c:
                upper[c], upper[k] = upper[k], upper[c]
                lower[c], lower[k] = lower[k], lower[c]
                order[c], order[k] = order[k], order[c]
            for i in range(c + 1, size):
                multiple = upper[i][c] / upper[c][c]
                lower[i][c] = multiple
                upper[i] = [x - multiple * y for x, y in zip(upper[i], upper[c])]
        for i in range(size):
            lower[i][i] = Fraction(1)
        self.emit("rows " + " ".join([str(number) for number in order]))
        self.emit("lower")
        self.emit_matrix(lower)
        self.emit("upper")
        self.emit_matrix(upper)

    def eigen(self, name, value):
        self.need_square(name, value)
        rest = characteristic(value.rows)
        self.emit(f"polynomial {show_polynomial(rest)}")
        common = 1
        for coefficient in rest:
            common = common * coefficient.denominator // gcd(common, coefficient.denominator)
        whole = [int(coefficient * common) for coefficient in rest]
        for root in range(-999, 1000):
            total = 0
            for coefficient in whole:
                total = total * root + coefficient
            if total != 0:
                continue
            count = 0
            while len(rest) > 1:
                quotient, remainder = divide_by_root(rest, root)
                if remainder != 0:
                    break
                rest = quotient
                count += 1
            shifted = [list(row) for row in value.rows]
            for i in range(value.height):
                shifted[i][i] -= root
            vectors = " ".join([show_vector(vector) for vector in kernel_vectors(shifted)])
            self.emit(f"value {root}, {count} times: {vectors}")
        if len(rest) > 1:
            self.emit(f"rest {show_polynomial(rest)}")

    def express(self, names, values):
        target = values[0]
        for name, value in zip(names[1:], values[1:]):
            if value.kind() != target.kind():
                raise CommandError(f"{name} is {value.kind()}, not {target.kind()}")
        columns = [[entry for row in value.rows for entry in row]
                   for value in values[1:] + [target]]
        width = len(columns) - 1
        rows, _, main = reduce_rows(transpose(columns), width)
        for row in rows[len(main):]:
            if row[width] != 0:
                self.emit("not possible")
                return
        factors = [Fraction(0)] * width
        for r, column in enumerate(main):
            factors[column] = rows[r][width]
        self.emit(f"{names[0]} = {show_sum(list(zip(factors, names[1:])))}")

    def orbit(self, names, values):
        a, v = values
        self.need_square(names[0], a)
        if v.width != 1 or v.height != a.height:
            raise CommandError(f"{names[1]} is {v.kind()}, not {a.height}x1")
        current = v.rows
        seen = {}
        for step in range(101):
            key = tuple([row[0] for row in current])
            if key in seen:
                self.emit(f"back after {step} steps to step {seen[key]}: {show_vector(key)}")
                return
            seen[key] = step
            if step < 100:
                current = multiply(a.rows, current)
        self.emit("never back in 100 steps")

    def traits(self, name, value):
        rows = value.rows
        words = []
        if value.is_square():
            size = value.height
            flipped = transpose(rows)
            below = all([rows[i][j] == 0 for i in range(size) for j in range(i)])
            above = all([rows[i][j] == 0 for i in range(size) for j in range(i + 1, size)])
            words.append("square")
            if flipped == rows:
                words.append("symmetric")
            if flipped == scale(rows, -1):
                words.append("skew")
            if below and above:
                words.append("diagonal")
            if below:
                words.append("upper")
            if above:
                words.append("lower")
            if rank_of(rows) == size:
                words.append("invertible")
            if multiply(rows, flipped) == identity(size):
                words.append("orthogonal")
            if is_permutation(rows):
                words.append("permutation")
            if multiply(rows, rows) == rows:
                words.append("idempotent")
            if power(rows, size) == zeros(size, size):
                words.append("nilpotent")
        if all([min(row) >= 0 and sum(row, Fraction(0)) == 1 for row in rows]):
            words.append("stochastic")
        text = f"{name}: {value.kind()}, rank {rank_of(rows)}"
        for word in words:
            text += ", " + word
        self.emit(text)

    def chain(self, names, values):
        count = len(values)
        for i in range(count - 1):
            a = values[i]
            b = values[i + 1]
            if a.width != b.height:
                raise CommandError(f"{names[i]} is {a.kind()} and {names[i + 1]} is {b.kind()}")
        sizes = [values[0].height] + [value.width for value in values]
        cost = {(i, i): 0 for i in range(count)}
        split = {}
        for length in range(2, count + 1):
            for i in range(count - length + 1):
                j = i + length - 1
                for k in range(i, j):
                    total = cost[(i, k)] + cost[(k + 1, j)] + sizes[i] * sizes[k + 1] * sizes[j + 1]
                    if (i, j) not in cost or total < cost[(i, j)]:
                        cost[(i, j)] = total
                        split[(i, j)] = k
        straight = sum([sizes[0] * sizes[i] * sizes[i + 1] for i in range(1, count)])

        def product(i, j):
            if i == j:
                return names[i]
            k = split[(i, j)]
            left = product(i, k)
            right = product(k + 1, j)
            if k > i:
                left = f"({left})"
            if j > k + 1:
                right = f"({right})"
            return f"{left} * {right}"

        self.emit(product(0, count - 1))
        self.emit(f"{cost[(0, count - 1)]} multiplications instead of {straight}")


def main():
    sys.setrecursionlimit(10000)
    lines = [line.rstrip("\r") for line in sys.stdin.read().split("\n")]
    if lines and lines[-1] == "":
        lines.pop()
    calculator = Calculator(lines)
    calculator.run()
    for text in calculator.output:
        print(text)


if __name__ == "__main__":
    main()
