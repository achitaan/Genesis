"""Calculate exactly with matrices of fractions."""

import sys
from fractions import Fraction
from math import gcd

MAX_SIZE = 12
MAX_DIGITS = 12
MAX_EXPONENT = 100
MAX_ORBIT = 100
NUMBER_LIMIT = 10 ** 40
MAX_ROOT = 999
MOST_DIGITS = 9
# The number of digits while numbers are printed as fractions.
NO_DIGITS = -1

ZERO = Fraction(0)
ONE = Fraction(1)

# The values that each function takes: S a square matrix, A a matrix, N a number.
FUNCTIONS = {
    "det": "S", "trace": "S", "inv": "S", "rank": "A", "sum": "A", "id": "N", "zero": "NN",
    "row": "AN", "col": "AN", "minor": "ANN", "beside": "AA", "below": "AA", "part": "ANNNN",
}
# The values of A[R, C], which is checked like a function.
ENTRY_FORMS = "ANN"
RANKS = {"+": 1, "-": 1, "*": 2, "/": 2}

# Kinds of tokens.
NAME, NUMBER, FUNCTION, SYMBOL, END = "name", "number", "function", "symbol", "end"

# The least and the greatest number of fields of every command without an EXPR.
FIELD_COUNTS = {
    "matrix": (1, 1), "drop": (1, 20), "digits": (1, 1), "undo": (0, 0), "list": (0, 0), "reduce": (1, 1), "solve": (2, 2),
    "kernel": (1, 1), "factor": (1, 1), "eigen": (1, 1), "express": (2, 13), "orbit": (2, 2),
    "traits": (1, 1), "chain": (2, 20),
}


class CommandError(Exception):
    """An error message for the line of the current command."""


class LineError(Exception):
    """An error message for another line than that of the command."""

    def __init__(self, line_number, message):
        super().__init__(message)
        self.line_number = line_number
        self.message = message


# ---------------------------------------------------------------- values


class Value:
    """A matrix, or a number, which is kept as a matrix with one entry."""

    def __init__(self, rows, is_number):
        self.rows = rows
        self.is_number = is_number

    def height(self):
        return len(self.rows)

    def width(self):
        return len(self.rows[0])

    def number(self):
        return self.rows[0][0]

    def is_square(self):
        return self.height() == self.width()

    def kind(self):
        return "number" if self.is_number else f"{self.height()}x{self.width()}"

    def column(self, index):
        return [row[index] for row in self.rows]

    def lines(self, digits):
        """The printed form of the value."""
        if self.is_number:
            return [format_number(self.number(), digits)]
        texts = [[format_number(entry, digits) for entry in row] for row in self.rows]
        widths = [max([len(row[c]) for row in texts]) for c in range(self.width())]
        return ["  ".join([text.rjust(width) for text, width in zip(row, widths)])
                for row in texts]


def format_number(number, digits):
    """A fraction, or a decimal with so many digits after the point."""
    if digits == NO_DIGITS:
        return str(number)
    # Rounded to whole units of the last digit, a half away from 0.
    units = (2 * abs(number.numerator) * 10 ** digits + number.denominator) // (
        2 * number.denominator)
    text = str(units).rjust(digits + 1, "0")
    if digits > 0:
        text = text[:-digits] + "." + text[-digits:]
    return "-" + text if number < 0 and units != 0 else text


def make_number(number):
    return Value([[number]], True)


def make_matrix(rows):
    return Value(rows, False)


def identity(size):
    return [[ONE if r == c else ZERO for c in range(size)] for r in range(size)]


def transpose(rows):
    return [[row[c] for row in rows] for c in range(len(rows[0]))]


def scale(rows, factor):
    return [[entry * factor for entry in row] for row in rows]


def add_rows(left, right, factor):
    """left + factor * right"""
    return [[a + factor * b for a, b in zip(row, other)] for row, other in zip(left, right)]


def multiply(left, right):
    columns = transpose(right)
    return [[dot(row, column) for column in columns] for row in left]


def dot(left, right):
    total = ZERO
    for a, b in zip(left, right):
        if a != 0 and b != 0:
            total += a * b
    return total


def is_zero(rows):
    return all([entry == 0 for row in rows for entry in row])


class Reduction:
    """The reduced row form of a matrix, with the steps that lead there."""

    def __init__(self, rows):
        self.rows = [row[:] for row in rows]
        self.main_columns = []
        self.steps = []
        # What the determinant was divided by; it is that of a square matrix with full rank.
        self.determinant = ONE
        for column in range(len(rows[0])):
            if len(self.main_columns) < len(rows):
                self.clear_column(column)

    def clear_column(self, column):
        rows = self.rows
        top = len(self.main_columns)
        found = top
        while found < len(rows) and rows[found][column] == 0:
            found += 1
        if found == len(rows):
            return
        if found != top:
            rows[top], rows[found] = rows[found], rows[top]
            self.determinant = -self.determinant
            self.steps.append(f"swap rows {top + 1} and {found + 1}")
        entry = rows[top][column]
        if entry != 1:
            factor = 1 / entry
            rows[top] = [value * factor for value in rows[top]]
            self.determinant *= entry
            self.steps.append(f"row {top + 1} * {factor}")
        for i in range(len(rows)):
            entry = rows[i][column]
            if i != top and entry != 0:
                rows[i] = [a - entry * b for a, b in zip(rows[i], rows[top])]
                sign = "-" if entry > 0 else "+"
                factor_text = "" if abs(entry) == 1 else f"{abs(entry)} * "
                self.steps.append(f"row {i + 1} {sign} {factor_text}row {top + 1}")
        self.main_columns.append(column)

    def rank(self):
        return len(self.main_columns)


def determinant(rows):
    reduction = Reduction(rows)
    return reduction.determinant if reduction.rank() == len(rows) else ZERO


def inverse(rows):
    size = len(rows)
    unit = identity(size)
    reduction = Reduction([rows[r] + unit[r] for r in range(size)])
    if reduction.main_columns != list(range(size)):
        raise CommandError("matrix has no inverse")
    return [row[size:] for row in reduction.rows]


def matrix_power(rows, exponent):
    result = identity(len(rows))
    square = rows
    while exponent > 0:
        if exponent % 2 == 1:
            result = multiply(result, square)
        exponent //= 2
        if exponent > 0:
            square = multiply(square, square)
    return result


def whole_vector(vector):
    """The multiple with whole entries as small as possible, the first one positive."""
    factor = 1
    for entry in vector:
        factor = factor * entry.denominator // gcd(factor, entry.denominator)
    numbers = [int(entry * factor) for entry in vector]
    divisor = 0
    for number in numbers:
        divisor = gcd(divisor, number)
    first = [number for number in numbers if number != 0][0]
    if first < 0:
        divisor = -divisor
    return [Fraction(number // divisor) for number in numbers]


def kernel_vectors(rows):
    """The whole vectors that belong to the columns that are not main columns."""
    reduction = Reduction(rows)
    vectors = []
    width = len(rows[0])
    for free in range(width):
        if free in reduction.main_columns:
            continue
        vector = [ZERO] * width
        vector[free] = ONE
        for r, column in enumerate(reduction.main_columns):
            vector[column] = -reduction.rows[r][free]
        vectors.append(whole_vector(vector))
    return vectors


def characteristic_polynomial(rows):
    """The factors of det(x * id - rows), that of the highest power first."""
    size = len(rows)
    unit = identity(size)
    factors = [ONE]
    current = unit
    for k in range(1, size + 1):
        product = multiply(rows, current)
        trace = sum([product[i][i] for i in range(size)], ZERO)
        factors.append(-trace / k)
        current = add_rows(product, unit, factors[k])
    return factors


def is_root(factors, x):
    total = 0
    for factor in factors:
        total = total * x + factor
    return total == 0


def divide_by_root(factors, x):
    """Divide a polynomial by x - root."""
    result = [factors[0]]
    for factor in factors[1:-1]:
        result.append(result[-1] * x + factor)
    return result


# ---------------------------------------------------------------- printed forms


def format_vector(vector):
    return "(" + ", ".join([str(entry) for entry in vector]) + ")"


def format_sum(parts):
    """Write a sum of (factor, word); the word is empty for a constant part."""
    text = ""
    for factor, word in parts:
        if factor == 0:
            continue
        if text != "":
            text += " - " if factor < 0 else " + "
        elif factor < 0:
            text = "-"
        size = abs(factor)
        if word == "":
            text += str(size)
        elif size == 1:
            text += word
        else:
            text += f"{size} * {word}"
    return text if text != "" else "0"


def format_polynomial(factors):
    degree = len(factors) - 1
    parts = []
    for i, factor in enumerate(factors):
        power = degree - i
        word = "" if power == 0 else "x" if power == 1 else f"x^{power}"
        parts.append((factor, word))
    return format_sum(parts)


# ---------------------------------------------------------------- reading an EXPR


class Token:
    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


class Step:
    """One step of a calculation with a stack of values.

    The actions are: number, name (text is what is typed), call (text is the function, count
    the number of values), operator and power (count is the exponent), negate, transpose,
    index (A[R, C]), and
    for [...]: entry (a value was calculated), row (count is the number of entries, number that
    of the row) and matrix (count is the number of rows)."""

    def __init__(self, action, text, count, number):
        self.action = action
        self.text = text
        self.count = count
        self.number = number


def is_word_char(char):
    return "a" <= char <= "z" or "A" <= char <= "Z" or "0" <= char <= "9" or char == "_"


def is_name(word):
    if not "a" <= word[0] <= "z" or word in FUNCTIONS:
        return False
    return all([is_word_char(char) and not "A" <= char <= "Z" for char in word])


def is_digits(text):
    return text != "" and all(["0" <= char <= "9" for char in text])


def make_word_token(word, column):
    if word in FUNCTIONS:
        return Token(FUNCTION, word, column)
    if is_name(word):
        return Token(NAME, word, column)
    if not is_digits(word):
        raise CommandError(f"column {column}: bad word {word}")
    if len(word) > MAX_DIGITS:
        raise CommandError(f"column {column}: number too long")
    return Token(NUMBER, word, column)


def tokenize(line, start):
    """Cut the line, which has no spaces at its end, into tokens from the index start on."""
    tokens = []
    pos = start
    while pos < len(line):
        char = line[pos]
        if char == " ":
            pos += 1
        elif is_word_char(char):
            end = pos
            while end < len(line) and is_word_char(line[end]):
                end += 1
            tokens.append(make_word_token(line[pos:end], pos + 1))
            pos = end
        elif char in "-+*/^'(),;[]":
            tokens.append(Token(SYMBOL, char, pos + 1))
            pos += 1
        else:
            raise CommandError(f"column {pos + 1}: unexpected character {char}")
    tokens.append(Token(END, "end", len(line) + 1))
    return tokens


class Parser:
    """Turns an EXPR into steps in the order in which they have to be done."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        self.steps = []
        # The first function from the left with a wrong number of values, if there is one.
        self.wrong_call = None

    def peek(self):
        return self.tokens[self.pos]

    def fail(self):
        token = self.peek()
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def accept(self, symbol):
        token = self.peek()
        if token.kind == SYMBOL and token.text == symbol:
            self.pos += 1
            return True
        return False

    def expect(self, symbol):
        if not self.accept(symbol):
            self.fail()

    def add_step(self, action, text="", count=0, number=0):
        self.steps.append(Step(action, text, count, number))

    def parse(self):
        self.expression(1)
        if self.peek().kind != END:
            self.fail()
        if self.wrong_call is not None:
            token = self.wrong_call
            expected = len(FUNCTIONS[token.text])
            raise CommandError(f"column {token.column}: {token.text} takes {expected} values")
        return self.steps

    def expression(self, least_rank):
        """Read operands joined by operators that have at least this rank."""
        self.operand()
        while self.peek().kind == SYMBOL:
            operator = self.peek().text
            if RANKS.get(operator, 0) < least_rank:
                break
            self.pos += 1
            self.expression(RANKS[operator] + 1)
            self.add_step("operator", operator)

    def operand(self):
        """Read a part with everything that binds tighter than * and /."""
        signs = 0
        while self.accept("-"):
            signs += 1
        self.basic_part()
        while True:
            if self.accept("'"):
                self.add_step("transpose")
            elif self.accept("["):
                self.index()
            else:
                break
        if self.accept("^"):
            sign = -1 if self.accept("-") else 1
            if self.peek().kind != NUMBER:
                self.fail()
            self.add_step("power", "", sign * int(self.peek().text))
            self.pos += 1
        for _ in range(signs):
            self.add_step("negate")

    def basic_part(self):
        token = self.peek()
        if self.accept("("):
            self.expression(1)
            self.expect(")")
        elif self.accept("["):
            self.matrix()
        elif token.kind == NUMBER or token.kind == NAME:
            self.pos += 1
            self.add_step(token.kind, token.text)
        elif token.kind == FUNCTION:
            self.pos += 1
            self.call(token)
        else:
            self.fail()

    def index(self):
        """Read what follows the [ of A[R, C]."""
        self.expression(1)
        self.expect(",")
        self.expression(1)
        self.expect("]")
        self.add_step("index")

    def call(self, token):
        self.expect("(")
        self.expression(1)
        count = 1
        while self.accept(","):
            self.expression(1)
            count += 1
        self.expect(")")
        if count != len(FUNCTIONS[token.text]):
            if self.wrong_call is None or token.column < self.wrong_call.column:
                self.wrong_call = token
        self.add_step("call", token.text, count)

    def matrix(self):
        rows = 0
        while rows == 0 or self.accept(";"):
            rows += 1
            entries = 0
            while entries == 0 or self.accept(","):
                self.expression(1)
                self.add_step("entry")
                entries += 1
            self.add_step("row", "", entries, rows)
        self.expect("]")
        self.add_step("matrix", "", rows)


# ---------------------------------------------------------------- calculating


def check_size(value):
    """Return the value if it is not too large."""
    for row in value.rows:
        for entry in row:
            if abs(entry.numerator) >= NUMBER_LIMIT or entry.denominator >= NUMBER_LIMIT:
                raise CommandError("number too large")
    if value.height() > MAX_SIZE or value.width() > MAX_SIZE:
        raise CommandError("matrix too large")
    return value


def apply_operator(operator, left, right):
    both_numbers = left.is_number and right.is_number
    if operator in ("+", "-"):
        if left.kind() == right.kind():
            sign = ONE if operator == "+" else -ONE
            return Value(add_rows(left.rows, right.rows, sign), both_numbers)
    elif operator == "/":
        if right.is_number:
            if right.number() == 0:
                raise CommandError("division by zero")
            return Value(scale(left.rows, 1 / right.number()), left.is_number)
    elif right.is_number:
        return Value(scale(left.rows, right.number()), both_numbers)
    elif left.is_number:
        return make_matrix(scale(right.rows, left.number()))
    elif left.width() == right.height():
        return make_matrix(multiply(left.rows, right.rows))
    raise CommandError(f"{operator} cannot take {left.kind()} and {right.kind()}")


def apply_power(base, exponent):
    if not base.is_number and not base.is_square():
        raise CommandError(f"^ cannot take {base.kind()}")
    if abs(exponent) > MAX_EXPONENT:
        raise CommandError("exponent too large")
    rows = base.rows
    if exponent < 0:
        if base.is_number and base.number() == 0:
            raise CommandError("division by zero")
        rows = inverse(rows)
    return Value(matrix_power(rows, abs(exponent)), base.is_number)


def number_limit(function, index, values):
    """The greatest number that is allowed as the value with this index."""
    if function == "row":
        return values[0].height()
    if function == "col":
        return values[0].width()
    if function in ("minor", "entry"):
        return values[0].height() if index == 1 else values[0].width()
    if function != "part":
        return MAX_SIZE
    if index == 1:
        return values[0].height()
    if index == 2:
        return values[0].width()
    if index == 3:
        return values[0].height() - int(values[1].number()) + 1
    return values[0].width() - int(values[2].number()) + 1


def check_kinds(function, forms, values):
    """Check the values from the left; numbers must be whole and in their range."""
    for i, form in enumerate(forms):
        value = values[i]
        if value.is_number != (form == "N") or form == "S" and not value.is_square():
            raise CommandError(f"{function} cannot take {value.kind()}")
        if form == "N":
            limit = number_limit(function, i, values)
            number = value.number()
            if number.denominator != 1 or not 1 <= number <= limit:
                raise CommandError(f"{function} cannot take {number}")


def call_function(function, values):
    check_kinds(function, FUNCTIONS[function], values)
    if function == "id":
        return make_matrix(identity(int(values[0].number())))
    if function == "zero":
        width = int(values[1].number())
        return make_matrix([[ZERO] * width for _ in range(int(values[0].number()))])
    first = values[0]
    rows = first.rows
    if function == "det":
        return make_number(determinant(rows))
    if function == "trace":
        return make_number(sum([rows[i][i] for i in range(len(rows))], ZERO))
    if function == "inv":
        return make_matrix(inverse(rows))
    if function == "rank":
        return make_number(Fraction(Reduction(rows).rank()))
    if function == "sum":
        return make_number(sum([sum(row, ZERO) for row in rows], ZERO))
    if function == "row":
        return make_matrix([rows[int(values[1].number()) - 1]])
    if function == "col":
        column = int(values[1].number()) - 1
        return make_matrix([[row[column]] for row in rows])
    if function == "part":
        return part(first, [int(value.number()) for value in values[1:]])
    if function == "minor":
        return minor(first, int(values[1].number()) - 1, int(values[2].number()) - 1)
    second = values[1]
    if function == "beside" and first.height() == second.height():
        return make_matrix([left + right for left, right in zip(rows, second.rows)])
    if function == "below" and first.width() == second.width():
        return make_matrix(rows + second.rows)
    raise CommandError(f"{function} cannot take {first.kind()} and {second.kind()}")


def minor(value, r, c):
    if value.height() == 1 or value.width() == 1:
        raise CommandError(f"minor cannot take {value.kind()}")
    rows = value.rows[:r] + value.rows[r + 1:]
    return make_matrix([row[:c] + row[c + 1:] for row in rows])


def part(value, numbers):
    """The matrix that part cuts out; the numbers are R, C, H and W."""
    top = numbers[0] - 1
    left = numbers[1] - 1
    rows = value.rows[top:top + numbers[2]]
    return make_matrix([row[left:left + numbers[3]] for row in rows])


def entry(values):
    """Do A[R, C]; the values are A, R and C."""
    check_kinds("entry", ENTRY_FORMS, values)
    row = values[0].rows[int(values[1].number()) - 1]
    return make_number(row[int(values[2].number()) - 1])


def take_last(stack, count):
    """Take the last values from the stack, in the order in which they came."""
    values = stack[len(stack) - count:]
    del stack[len(stack) - count:]
    return values


def calculate(steps, known):
    """Do the steps one after the other; the first one that is not possible is the error."""
    stack = []
    for step in steps:
        action = step.action
        if action == "number":
            stack.append(make_number(Fraction(int(step.text))))
        elif action == "name":
            if step.text not in known:
                raise CommandError(f"{step.text} is not known")
            stack.append(known[step.text])
        elif action == "operator":
            left, right = take_last(stack, 2)
            stack.append(check_size(apply_operator(step.text, left, right)))
        elif action == "power":
            stack.append(check_size(apply_power(stack.pop(), step.count)))
        elif action == "negate":
            value = stack.pop()
            stack.append(Value(scale(value.rows, -ONE), value.is_number))
        elif action == "transpose":
            value = stack.pop()
            if value.is_number:
                raise CommandError("' cannot take number")
            stack.append(make_matrix(transpose(value.rows)))
        elif action == "index":
            stack.append(entry(take_last(stack, 3)))
        elif action == "call":
            stack.append(check_size(call_function(step.text, take_last(stack, step.count))))
        elif action == "entry":
            if not stack[-1].is_number:
                raise CommandError(f"[] cannot take {stack[-1].kind()}")
        elif action == "row":
            # The rows of a matrix that is not finished lie on the stack as matrices.
            row = make_matrix([[value.number() for value in take_last(stack, step.count)]])
            if step.number > 1 and row.width() != stack[-1].width():
                raise CommandError(f"row {step.number} has {row.width()} entries "
                                   f"instead of {stack[-1].width()}")
            stack.append(row)
        else:
            rows = [value.rows[0] for value in take_last(stack, step.count)]
            stack.append(check_size(make_matrix(rows)))
    return stack[0]


# ---------------------------------------------------------------- commands


class SourceLine:
    def __init__(self, number, text):
        self.number = number
        self.text = text
        self.words = text.split()


def parse_entry(text):
    """Read an entry of a matrix block like -7/3."""
    parts = text.removeprefix("-").split("/")
    good = len(parts) <= 2 and all([is_digits(p) and len(p) <= MAX_DIGITS for p in parts])
    if not good or len(parts) == 2 and int(parts[1]) == 0:
        raise CommandError(f"bad entry {text}")
    value = Fraction(int(parts[0]), int(parts[1]) if len(parts) == 2 else 1)
    return -value if text.startswith("-") else value


def end_of_word(text, count):
    """The index behind the word with this number, counted from 1."""
    pos = 0
    for _ in range(count):
        while text[pos] == " ":
            pos += 1
        while pos < len(text) and text[pos] != " ":
            pos += 1
    return pos


class Calculator:
    def __init__(self):
        self.output = []
        self.values = {}
        self.digits = NO_DIGITS
        # For every command that can be taken back, the values that its names had before;
        # None stands for no value.
        self.history = []

    def print_lines(self, value):
        for line in value.lines(self.digits):
            self.output.append(line)

    def change(self, changes):
        """Set or, with None, drop the values of the names, so that undo can take it back."""
        self.history.append({name: self.values.get(name) for name in changes})
        self.put(changes)

    def put(self, changes):
        for name, value in changes.items():
            if value is not None:
                self.values[name] = value
            elif name in self.values:
                del self.values[name]

    def get_known(self, name):
        if name not in self.values:
            raise CommandError(f"{name} is not known")
        return self.values[name]

    def get_matrix(self, name):
        value = self.get_known(name)
        if value.is_number:
            raise CommandError(f"{name} is a number")
        return value

    def get_square(self, name):
        value = self.get_matrix(name)
        if not value.is_square():
            raise CommandError(f"{name} is {value.kind()}, not square")
        return value

    # Commands that change the values

    def read_matrix(self, name, block):
        rows = []
        for line in block:
            try:
                row = [parse_entry(word) for word in line.words]
                if len(row) > MAX_SIZE:
                    raise CommandError("more than 12 entries")
                if rows and len(row) != len(rows[0]):
                    raise CommandError(f"{len(row)} entries instead of {len(rows[0])}")
                if len(rows) == MAX_SIZE:
                    raise CommandError("more than 12 rows")
            except CommandError as error:
                raise LineError(line.number, str(error))
            rows.append(row)
        if not rows:
            raise CommandError("no rows")
        self.change({name: make_matrix(rows)})

    def calculate_text(self, line, start):
        steps = Parser(tokenize(line.text, start)).parse()
        return calculate(steps, self.values)

    def let(self, line):
        fields = line.words[1:]
        if len(fields) < 3:
            raise CommandError("wrong number of fields")
        if not is_name(fields[0]):
            raise CommandError(f"bad field {fields[0]}")
        if fields[1] != "=":
            raise CommandError(f"bad field {fields[1]}")
        value = self.calculate_text(line, end_of_word(line.text, 3))
        self.change({fields[0]: value})

    def drop(self, names):
        for i in range(len(names)):
            self.get_known(names[i])
            if names[i] in names[:i]:
                raise CommandError(f"{names[i]} is there twice")
        self.change({name: None for name in names})

    def undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        changes = self.history.pop()
        self.put(changes)
        for name in sorted(changes):
            if name in self.values:
                self.output.append(self.list_line(name))
            else:
                self.output.append(f"{name} is gone")

    def set_digits(self, fields):
        if len(fields) != 1:
            raise CommandError("wrong number of fields")
        field = fields[0]
        if field == "off":
            self.digits = NO_DIGITS
        elif is_digits(field) and int(field) <= MOST_DIGITS:
            self.digits = int(field)
        else:
            raise CommandError(f"bad field {field}")

    # Commands that only print

    def print_value(self, line):
        if len(line.words) < 2:
            raise CommandError("wrong number of fields")
        self.print_lines(self.calculate_text(line, end_of_word(line.text, 1)))

    def list_values(self):
        for name in sorted(self.values):
            self.output.append(self.list_line(name))
        if not self.values:
            self.output.append("nothing known")

    def list_line(self, name):
        value = self.values[name]
        text = str(value.number()) if value.is_number else value.kind()
        return f"{name}: {text}"

    def reduce(self, name):
        reduction = Reduction(self.get_matrix(name).rows)
        for step in reduction.steps:
            self.output.append(step)
        self.output.append(f"{len(reduction.steps)} steps")
        self.print_lines(make_matrix(reduction.rows))

    def solve(self, left_name, right_name):
        left = self.get_matrix(left_name)
        right = self.get_matrix(right_name)
        if right.width() != 1 or right.height() != left.height():
            raise CommandError(f"{right_name} is {right.kind()}, not {left.height()}x1")
        reduction = Reduction([a + b for a, b in zip(left.rows, right.rows)])
        width = left.width()
        if width in reduction.main_columns:
            self.output.append("no solution")
            return
        for column in range(width):
            if column not in reduction.main_columns:
                self.output.append(f"x{column + 1} is free")
                continue
            row = reduction.rows[reduction.main_columns.index(column)]
            parts = [(row[width], "")]
            for other in range(column + 1, width):
                parts.append((-row[other], f"x{other + 1}"))
            self.output.append(f"x{column + 1} = {format_sum(parts)}")

    def kernel(self, name):
        vectors = kernel_vectors(self.get_matrix(name).rows)
        self.output.append(f"dimension {len(vectors)}")
        for vector in vectors:
            self.output.append(format_vector(vector))

    def factor(self, name):
        upper = [row[:] for row in self.get_square(name).rows]
        size = len(upper)
        lower = identity(size)
        order = list(range(size))
        for c in range(size):
            found = c
            while found < size and upper[found][c] == 0:
                found += 1
            if found == size:
                raise CommandError(f"{name} has no inverse")
            if found != c:
                upper[c], upper[found] = upper[found], upper[c]
                order[c], order[found] = order[found], order[c]
                for i in range(c):
                    lower[c][i], lower[found][i] = lower[found][i], lower[c][i]
            for r in range(c + 1, size):
                multiple = upper[r][c] / upper[c][c]
                lower[r][c] = multiple
                upper[r] = [a - multiple * b for a, b in zip(upper[r], upper[c])]
        self.output.append("rows " + " ".join([str(row + 1) for row in order]))
        self.output.append("lower")
        self.print_lines(make_matrix(lower))
        self.output.append("upper")
        self.print_lines(make_matrix(upper))

    def eigen(self, name):
        rows = self.get_square(name).rows
        rest = characteristic_polynomial(rows)
        self.output.append(f"polynomial {format_polynomial(rest)}")
        for x in range(-MAX_ROOT, MAX_ROOT + 1):
            times = 0
            while len(rest) > 1 and is_root(rest, x):
                rest = divide_by_root(rest, x)
                times += 1
            if times > 0:
                shifted = add_rows(rows, identity(len(rows)), Fraction(-x))
                vectors = " ".join([format_vector(v) for v in kernel_vectors(shifted)])
                self.output.append(f"value {x}, {times} times: {vectors}")
        if len(rest) > 1:
            self.output.append(f"rest {format_polynomial(rest)}")

    def express(self, names):
        values = [self.get_matrix(name) for name in names]
        target = values[0]
        for name, value in zip(names[1:], values[1:]):
            if value.kind() != target.kind():
                raise CommandError(f"{name} is {value.kind()}, not {target.kind()}")
        # One equation for every entry, with the target on the right side.
        equations = []
        for r in range(target.height()):
            for c in range(target.width()):
                equations.append([v.rows[r][c] for v in values[1:]] + [target.rows[r][c]])
        reduction = Reduction(equations)
        if len(names) - 1 in reduction.main_columns:
            self.output.append("not possible")
            return
        parts = []
        for r, column in enumerate(reduction.main_columns):
            parts.append((reduction.rows[r][-1], names[column + 1]))
        self.output.append(f"{names[0]} = {format_sum(parts)}")

    def orbit(self, matrix_name, vector_name):
        matrix = self.get_matrix(matrix_name)
        vector = self.get_matrix(vector_name)
        self.get_square(matrix_name)
        if vector.width() != 1 or vector.height() != matrix.height():
            raise CommandError(f"{vector_name} is {vector.kind()}, not {matrix.height()}x1")
        seen = [vector.column(0)]
        for step in range(1, MAX_ORBIT + 1):
            current = [dot(row, seen[-1]) for row in matrix.rows]
            if current in seen:
                back = seen.index(current)
                text = format_vector(current)
                self.output.append(f"back after {step} steps to step {back}: {text}")
                return
            seen.append(current)
        self.output.append(f"never back in {MAX_ORBIT} steps")

    def traits(self, name):
        value = self.get_matrix(name)
        rows = value.rows
        rank = Reduction(rows).rank()
        words = [f"{name}: {value.kind()}", f"rank {rank}"]
        if value.is_square():
            words += square_traits(rows, rank)
        if all([sum(row, ZERO) == 1 and min(row) >= 0 for row in rows]):
            words.append("stochastic")
        self.output.append(", ".join(words))

    def chain(self, names):
        values = [self.get_matrix(name) for name in names]
        for i in range(len(names) - 1):
            if values[i].width() != values[i + 1].height():
                raise CommandError(f"{names[i]} is {values[i].kind()} and "
                                   f"{names[i + 1]} is {values[i + 1].kind()}")
        sizes = [value.height() for value in values] + [values[-1].width()]
        plan = ChainPlan(names, sizes)
        last = len(names) - 1
        plain = sum([sizes[0] * sizes[i] * sizes[i + 1] for i in range(1, len(names))])
        self.output.append(plan.format(0, last))
        self.output.append(f"{plan.costs[(0, last)]} multiplications instead of {plain}")

    def run_matrix_block(self, line, block, has_end):
        self.check_names("matrix", line.words[1:])
        if not has_end:
            raise CommandError("matrix without end")
        self.read_matrix(line.words[1], block)

    def check_names(self, command, names):
        least, most = FIELD_COUNTS[command]
        if not least <= len(names) <= most:
            raise CommandError("wrong number of fields")
        for name in names:
            if not is_name(name):
                raise CommandError(f"bad field {name}")

    def run_command(self, line):
        command = line.words[0]
        if command == "let":
            self.let(line)
            return
        if command == "print":
            self.print_value(line)
            return
        if command not in FIELD_COUNTS:
            raise CommandError(f"unknown command {command}")
        names = line.words[1:]
        if command == "digits":
            self.set_digits(names)
            return
        self.check_names(command, names)
        if command == "drop":
            self.drop(names)
        elif command == "undo":
            self.undo()
        elif command == "list":
            self.list_values()
        elif command == "reduce":
            self.reduce(names[0])
        elif command == "solve":
            self.solve(names[0], names[1])
        elif command == "kernel":
            self.kernel(names[0])
        elif command == "factor":
            self.factor(names[0])
        elif command == "eigen":
            self.eigen(names[0])
        elif command == "express":
            self.express(names)
        elif command == "orbit":
            self.orbit(names[0], names[1])
        elif command == "traits":
            self.traits(names[0])
        else:
            self.chain(names)


def square_traits(rows, rank):
    size = len(rows)
    flipped = transpose(rows)
    below = [rows[r][c] for r in range(size) for c in range(r)]
    above = [rows[r][c] for r in range(size) for c in range(r + 1, size)]
    is_upper = all([entry == 0 for entry in below])
    is_lower = all([entry == 0 for entry in above])
    checks = [
        ("square", True),
        ("symmetric", flipped == rows),
        ("skew", flipped == scale(rows, -ONE)),
        ("diagonal", is_upper and is_lower),
        ("upper", is_upper),
        ("lower", is_lower),
        ("invertible", rank == size),
        ("orthogonal", multiply(rows, flipped) == identity(size)),
        ("permutation", is_permutation(rows + flipped, size)),
        ("idempotent", multiply(rows, rows) == rows),
        ("nilpotent", is_zero(matrix_power(rows, size))),
    ]
    return [word for word, is_right in checks if is_right]


def is_permutation(lines, size):
    """Tell if each of the rows and columns has one 1 and otherwise only 0."""
    for line in lines:
        ones = len([entry for entry in line if entry == 1])
        zeros = len([entry for entry in line if entry == 0])
        if ones != 1 or zeros != size - 1:
            return False
    return True


class ChainPlan:
    """The cheapest order of multiplying matrices; matrix i is sizes[i] x sizes[i + 1]."""

    def __init__(self, names, sizes):
        self.names = names
        self.costs = {}
        self.splits = {}
        for i in range(len(names)):
            self.costs[(i, i)] = 0
        for length in range(1, len(names)):
            for first in range(len(names) - length):
                self.find_split(sizes, first, first + length)

    def find_split(self, sizes, first, last):
        best = -1
        for split in range(first, last):
            cost = (self.costs[(first, split)] + self.costs[(split + 1, last)]
                    + sizes[first] * sizes[split + 1] * sizes[last + 1])
            if best < 0 or cost < best:
                best = cost
                self.splits[(first, last)] = split
        self.costs[(first, last)] = best

    def format(self, first, last):
        split = self.splits[(first, last)]
        return self.format_part(first, split) + " * " + self.format_part(split + 1, last)

    def format_part(self, first, last):
        if first == last:
            return self.names[first]
        return "(" + self.format(first, last) + ")"


def read_lines(text):
    """The lines that are not ignored."""
    lines = []
    for number, content in enumerate(text.split("\n"), 1):
        line = SourceLine(number, content.rstrip())
        if line.words and not line.words[0].startswith("#"):
            lines.append(line)
    return lines


def main():
    sys.set_int_max_str_digits(0)
    calculator = Calculator()
    lines = read_lines(sys.stdin.read())
    pos = 0
    while pos < len(lines):
        line = lines[pos]
        pos += 1
        try:
            if line.words[0] == "matrix":
                start = pos
                while pos < len(lines) and lines[pos].words != ["end"]:
                    pos += 1
                block = lines[start:pos]
                has_end = pos < len(lines)
                pos += 1
                calculator.run_matrix_block(line, block, has_end)
            else:
                calculator.run_command(line)
        except LineError as error:
            calculator.output.append(f"line {error.line_number}: {error.message}")
        except CommandError as error:
            calculator.output.append(f"line {line.number}: {error}")
    for text in calculator.output:
        print(text)


main()
