#!/usr/bin/env python3
"""Translate and run programs for a small decimal computer.

Reads commands from standard input and prints plain text.

Layout:
    instruction set   the encoding shared by assembler and processor
    assembler         source lines -> Program (three stages)
    processor         Machine: store, registers and execution of one instruction
    commands          parsing of command lines and the output they produce
"""
import re
import sys
from collections import deque

STORE_SIZE = 1000
LIMIT_VALUE = 9999999
MAX_NESTING = 20

# ---------------------------------------------------------------------------
# Instruction set
# ---------------------------------------------------------------------------

MNEMONICS = (
    "halt load store add sub mul div rem cmp jump jeq jne jlt jgt jle jge "
    "call ret push pop read print"
).split()
OPCODES = {name: code for code, name in enumerate(MNEMONICS)}

# Operand modes.
IMMEDIATE, DIRECT, REGISTER, INDIRECT = range(4)

# Operand kinds and the modes each of them allows.
VALUE, PLACE, TARGET = "V", "P", "T"
ALLOWED_MODES = {
    VALUE: (IMMEDIATE, DIRECT, REGISTER, INDIRECT),
    PLACE: (DIRECT, REGISTER, INDIRECT),
    TARGET: (DIRECT, INDIRECT),
}


def _shape(name):
    """Return (takes a register, operand kind or None) for a mnemonic."""
    if name in ("halt", "ret"):
        return False, None
    if name in ("load", "add", "sub", "mul", "div", "rem", "cmp"):
        return True, VALUE
    if name == "store":
        return True, PLACE
    if name in ("push", "print"):
        return False, VALUE
    if name in ("pop", "read"):
        return False, PLACE
    return False, TARGET


SHAPES = {name: _shape(name) for name in MNEMONICS}
REGISTERS = {"r%d" % i: i for i in range(8)}
DIRECTIVES = ("const", "data", "space")
RESERVED = set(MNEMONICS) | set(DIRECTIVES) | set(REGISTERS)


def encode(code, mode, register, operand):
    return code * 100000 + mode * 10000 + register * 1000 + operand


def _decode_uncached(word):
    if word < 0:
        return None
    code, rest = divmod(word, 100000)
    if code >= len(MNEMONICS):
        return None
    mode, rest = divmod(rest, 10000)
    register, operand = divmod(rest, 1000)
    name = MNEMONICS[code]
    takes_register, kind = SHAPES[name]
    if register > (7 if takes_register else 0):
        return None
    if kind is None:
        if mode or operand:
            return None
    else:
        if mode not in ALLOWED_MODES[kind]:
            return None
        if mode in (REGISTER, INDIRECT) and operand > 7:
            return None
    return name, mode, register, operand


_DECODED = {}


def decode(word):
    """Return (mnemonic, mode, register, operand), or None if not one."""
    try:
        return _DECODED[word]
    except KeyError:
        result = _DECODED[word] = _decode_uncached(word)
        return result


def instruction_text(decoded):
    name, mode, register, operand = decoded
    takes_register, kind = SHAPES[name]
    if kind is None:
        return name
    forms = {
        IMMEDIATE: "#%d",
        DIRECT: "%d",
        REGISTER: "r%d",
        INDIRECT: "[r%d]",
    }
    text = forms[mode] % operand
    if takes_register:
        text = "r%d, %s" % (register, text)
    return "%s %s" % (name, text)


def cell_text(word):
    decoded = decode(word)
    return "data %d" % word if decoded is None else instruction_text(decoded)


# ---------------------------------------------------------------------------
# Assembler
# ---------------------------------------------------------------------------

NAME_PATTERN = r"[A-Za-z_][A-Za-z0-9_]*"
NAME_RE = re.compile(NAME_PATTERN + r"\Z")
TOKEN_RE = re.compile(
    r"(?P<space> +)|(?P<name>%s)|(?P<number>[0-9]+)|(?P<sign>[:,#\[\]()+\-*=])"
    % NAME_PATTERN
)


class LineError(Exception):
    """An error in one source line."""


class Token:
    def __init__(self, kind, text, column):
        self.kind, self.text, self.column = kind, text, column


def tokenize(code):
    tokens, position = [], 0
    while position < len(code):
        match = TOKEN_RE.match(code, position)
        if not match:
            raise LineError("column %d: unexpected character %s"
                            % (position + 1, code[position]))
        if match.lastgroup != "space":
            tokens.append(Token(match.lastgroup, match.group(), position + 1))
        position = match.end()
    return tokens


class Statement:
    """The parsed form of one source line."""

    def __init__(self, number):
        self.number = number
        self.label = None
        self.op = None          # mnemonic or directive
        self.register = 0
        self.mode = 0
        self.operand = None     # expression tree, or register number
        self.const_name = None
        self.expressions = []   # for const, data and space


class Parser:
    """Recursive descent parser for one source line.

    Expression trees are tuples: ("num", n), ("name", s), ("neg", x)
    and (sign, left, right).
    """

    def __init__(self, code):
        code = code.rstrip(" ")
        self.end_column = len(code) + 1
        self.tokens = tokenize(code)
        self.index = 0
        self.depth = 0

    def peek(self, ahead=0):
        index = self.index + ahead
        return self.tokens[index] if index < len(self.tokens) else None

    def fail(self):
        token = self.peek()
        if token is None:
            raise LineError("column %d: unexpected end of line" % self.end_column)
        raise LineError("column %d: unexpected %s" % (token.column, token.text))

    def accept(self, text):
        token = self.peek()
        if token is not None and token.text == text:
            self.index += 1
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def take_name(self):
        token = self.peek()
        if token is None or token.kind != "name":
            self.fail()
        self.index += 1
        return token.text

    def take_register(self):
        token = self.peek()
        if token is None or token.text not in REGISTERS:
            self.fail()
        self.index += 1
        return REGISTERS[token.text]

    def parse_line(self, number):
        statement = Statement(number)
        first, second = self.peek(), self.peek(1)
        if (first is not None and first.kind == "name"
                and second is not None and second.text == ":"):
            statement.label = first.text
            self.index = 2
        if self.peek() is not None:
            self.parse_statement(statement)
        elif statement.label is None:
            self.fail()
        if self.peek() is not None:
            self.fail()
        return statement

    def parse_statement(self, statement):
        token = self.peek()
        name = self.take_name()
        statement.op = name
        if name == "const":
            statement.const_name = self.take_name()
            self.expect("=")
            statement.expressions = [self.expression()]
        elif name == "data":
            statement.expressions = [self.expression()]
            while self.accept(","):
                statement.expressions.append(self.expression())
        elif name == "space":
            statement.expressions = [self.expression()]
        elif name in OPCODES:
            takes_register, kind = SHAPES[name]
            if takes_register:
                statement.register = self.take_register()
                self.expect(",")
            if kind is not None:
                self.parse_operand(statement, kind)
        else:
            raise LineError("column %d: unknown instruction %s"
                            % (token.column, name))

    def parse_operand(self, statement, kind):
        token = self.peek()
        if kind == VALUE and self.accept("#"):
            statement.mode, statement.operand = IMMEDIATE, self.expression()
        elif self.accept("["):
            statement.mode, statement.operand = INDIRECT, self.take_register()
            self.expect("]")
        elif kind != TARGET and token is not None and token.text in REGISTERS:
            statement.mode, statement.operand = REGISTER, self.take_register()
        else:
            statement.mode, statement.operand = DIRECT, self.expression()

    def expression(self):
        tree = self.term()
        while self.peek() is not None and self.peek().text in ("+", "-"):
            sign = self.tokens[self.index].text
            self.index += 1
            tree = (sign, tree, self.term())
        return tree

    def term(self):
        tree = self.factor()
        while self.accept("*"):
            tree = ("*", tree, self.factor())
        return tree

    def factor(self):
        token = self.peek()
        if token is None:
            self.fail()
        if token.kind == "number":
            self.index += 1
            return ("num", int(token.text))
        if token.kind == "name" and token.text not in RESERVED:
            self.index += 1
            return ("name", token.text)
        if token.text not in ("-", "(") or self.depth >= MAX_NESTING:
            self.fail()
        self.index += 1
        self.depth += 1
        if token.text == "-":
            tree = ("neg", self.factor())
        else:
            tree = self.expression()
            self.expect(")")
        self.depth -= 1
        return tree


def check_range(value, low=-LIMIT_VALUE, high=LIMIT_VALUE):
    if not low <= value <= high:
        raise LineError("number %d is out of range" % value)
    return value


def evaluate(tree, names):
    kind = tree[0]
    if kind == "num":
        return check_range(tree[1])
    if kind == "name":
        if tree[1] not in names:
            raise LineError("unknown name %s" % tree[1])
        return names[tree[1]]
    if kind == "neg":
        return check_range(-evaluate(tree[1], names))
    left = evaluate(tree[1], names)
    right = evaluate(tree[2], names)
    if kind == "+":
        return check_range(left + right)
    if kind == "-":
        return check_range(left - right)
    return check_range(left * right)


class Program:
    def __init__(self, cells, is_instruction, labels, names):
        self.cells = cells                    # values from cell 0 on
        self.is_instruction = is_instruction  # parallel to cells
        self.labels = labels                  # [(name, cell)] in line order
        self.names = names                    # name -> value


class AssemblyFailed(Exception):
    def __init__(self, errors):
        super().__init__(errors)
        self.errors = errors    # [(line number, message)]


def assemble(lines):
    """Translate [(line number, text without comment)] into a Program."""
    statements = parse_source(lines)
    sizes, names, labels = allocate(statements)
    return generate(statements, sizes, names, labels)


def parse_source(lines):
    """Stage 1: check every line by itself."""
    statements, errors, defined = [], [], set()
    for number, code in lines:
        try:
            statement = Parser(code).parse_line(number)
            own = [n for n in (statement.label, statement.const_name)
                   if n is not None]
            for name in own:
                if name in RESERVED:
                    raise LineError("%s is reserved" % name)
            twice = None
            for name in own:
                if name in defined and twice is None:
                    twice = name
                defined.add(name)
            if twice is not None:
                raise LineError("%s is defined twice" % twice)
            statements.append(statement)
        except LineError as error:
            errors.append((number, str(error)))
    if errors:
        raise AssemblyFailed(errors)
    return statements


def allocate(statements):
    """Stage 2: give out cells and calculate const and space."""
    names, labels, sizes, used = {}, [], [], 0
    for statement in statements:
        try:
            if statement.label is not None:
                names[statement.label] = used
                labels.append((statement.label, used))
            size = 0
            if statement.op == "const":
                value = evaluate(statement.expressions[0], names)
                names[statement.const_name] = value
            elif statement.op == "space":
                size = evaluate(statement.expressions[0], names)
                check_range(size, 1, STORE_SIZE)
            elif statement.op == "data":
                size = len(statement.expressions)
            elif statement.op is not None:
                size = 1
            if used + size > STORE_SIZE:
                raise LineError("program is longer than 1000 cells")
        except LineError as error:
            raise AssemblyFailed([(statement.number, str(error))])
        sizes.append(size)
        used += size
    return sizes, names, labels


def generate(statements, sizes, names, labels):
    """Stage 3: calculate all other expressions and fill the cells."""
    cells, is_instruction, errors = [], [], []
    for statement, size in zip(statements, sizes):
        op = statement.op
        try:
            if op == "data":
                words = [evaluate(e, names) for e in statement.expressions]
            elif op in OPCODES:
                operand = statement.operand
                if isinstance(operand, tuple):
                    operand = check_range(evaluate(operand, names), 0, 999)
                words = [encode(OPCODES[op], statement.mode,
                                statement.register, operand or 0)]
            else:
                words = [0] * size
        except LineError as error:
            errors.append((statement.number, str(error)))
            continue
        cells.extend(words)
        is_instruction.extend([op in OPCODES] * len(words))
    if errors:
        raise AssemblyFailed(errors)
    return Program(cells, is_instruction, labels, names)


# ---------------------------------------------------------------------------
# Processor
# ---------------------------------------------------------------------------

class CannotExecute(Exception):
    """The instruction at the present place cannot be done."""


def divide(a, b):
    """Quotient rounded towards zero and the matching remainder."""
    quotient = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        quotient = -quotient
    return quotient, a - b * quotient


JUMP_CONDITIONS = {
    "jump": (-1, 0, 1),
    "jeq": (0,),
    "jne": (-1, 1),
    "jlt": (-1,),
    "jgt": (1,),
    "jle": (-1, 0),
    "jge": (0, 1),
}


class Machine:
    def __init__(self, program):
        self.store = [0] * STORE_SIZE
        self.store[:len(program.cells)] = program.cells
        self.registers = [0] * 8
        self.registers[7] = STORE_SIZE
        start = dict(program.labels).get("start")
        self.place = 0 if start is None else start
        self.flag = 0
        self.inputs = deque()
        self.breaks = set()
        self.watches = set()
        self.total_steps = 0
        self.counts = [0] * STORE_SIZE

    @staticmethod
    def _check_cell(number):
        if not 0 <= number < STORE_SIZE:
            raise CannotExecute("no cell %d" % number)
        return number

    def execute(self):
        """Do one instruction.

        Returns (halted, written cell or None, its old content, output or
        None). Raises CannotExecute without changing anything.
        """
        place = self.place
        store, registers = self.store, self.registers
        self._check_cell(place)
        decoded = decode(store[place])
        if decoded is None:
            raise CannotExecute("bad instruction %d" % store[place])
        name, mode, register, operand = decoded

        # Find V, P or T before anything changes. `address` is a cell
        # number for DIRECT and INDIRECT, `value` is what a V stands for.
        address = value = None
        if name != "halt" and name != "ret":
            if mode == IMMEDIATE:
                value = operand
            elif mode == DIRECT:
                address = operand
                value = store[address]
            elif mode == REGISTER:
                value = registers[operand]
            else:
                address = self._check_cell(registers[operand])
                value = store[address]

        next_place = place + 1
        written = old = output = None

        def write_cell(number, content):
            nonlocal written, old
            written, old = number, store[number]
            store[number] = content

        def write_operand(content):
            if mode == REGISTER:
                registers[operand] = content
            else:
                write_cell(address, content)

        if name == "halt":
            next_place = place
        elif name == "load":
            registers[register] = value
        elif name == "store":
            write_operand(registers[register])
        elif name in ("add", "sub", "mul", "div", "rem"):
            left = registers[register]
            if name == "add":
                result = left + value
            elif name == "sub":
                result = left - value
            elif name == "mul":
                result = left * value
            else:
                if value == 0:
                    raise CannotExecute("division by zero")
                result = divide(left, value)[name == "rem"]
            if not -LIMIT_VALUE <= result <= LIMIT_VALUE:
                raise CannotExecute("number too large")
            registers[register] = result
        elif name == "cmp":
            left = registers[register]
            self.flag = (left > value) - (left < value)
        elif name in JUMP_CONDITIONS:
            if self.flag in JUMP_CONDITIONS[name]:
                next_place = address
        elif name in ("push", "call"):
            top = self._check_cell(registers[7] - 1)
            registers[7] = top
            write_cell(top, value if name == "push" else next_place)
            if name == "call":
                next_place = address
        elif name in ("pop", "ret"):
            top = self._check_cell(registers[7])
            content = store[top]
            registers[7] = top + 1
            if name == "ret":
                next_place = content
            else:
                write_operand(content)
        elif name == "read":
            if not self.inputs:
                raise CannotExecute("no input left")
            write_operand(self.inputs.popleft())
        else:  # print
            output = value

        self.counts[place] += 1
        self.total_steps += 1
        self.place = next_place
        return name == "halt", written, old, output

    def run(self, limit):
        """Return the lines that `run LIMIT` prints."""
        outputs, steps = [], 0
        while True:
            at = self.place
            try:
                halted, written, old, output = self.execute()
            except CannotExecute as reason:
                last = "stopped at %d: %s, %d steps" % (at, reason, steps)
                break
            steps += 1
            if output is not None:
                outputs.append(output)
            if halted:
                last = "halted at %d, %d steps" % (at, steps)
                break
            if written in self.watches and self.store[written] != old:
                last = ("watch %d changed from %d to %d at %d, %d steps"
                        % (written, old, self.store[written], at, steps))
                break
            if self.place in self.breaks:
                last = "break at %d, %d steps" % (self.place, steps)
                break
            if steps >= limit:
                last = "limit at %d, %d steps" % (self.place, steps)
                break
        lines = []
        if outputs:
            lines.append("output " + " ".join(map(str, outputs)))
        lines.append(last)
        return lines

    def step(self, count):
        """Return the lines that `step N` prints."""
        lines = []
        for done in range(count):
            at = self.place
            registers, flag = list(self.registers), self.flag
            word = self.store[at] if 0 <= at < STORE_SIZE else None
            try:
                halted, written, old, output = self.execute()
            except CannotExecute as reason:
                lines.append("stopped at %d: %s, %d steps" % (at, reason, done))
                break
            effects = ["r%d = %d" % (i, new)
                       for i, (before, new)
                       in enumerate(zip(registers, self.registers))
                       if before != new]
            if written is not None and self.store[written] != old:
                effects.append("cell %d = %d" % (written, self.store[written]))
            if self.flag != flag:
                effects.append("flag = %d" % self.flag)
            if output is not None:
                effects.append("out %d" % output)
            if not halted and self.place != at + 1:
                effects.append("to %d" % self.place)
            line = "%03d %s" % (at, cell_text(word))
            if effects:
                line += " -> " + ", ".join(effects)
            lines.append(line)
            if halted:
                lines.append("halted at %d, %d steps" % (at, done + 1))
                break
        return lines


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

class CommandError(Exception):
    pass


def number_field(low, high):
    def parse(text):
        if re.match(r"[0-9]+\Z", text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def value_field(text):
    if re.match(r"-?[0-9]+\Z", text) and abs(int(text)) <= LIMIT_VALUE:
        return int(text)
    return None


def name_field(text):
    return text if NAME_RE.match(text) else None


CELL = number_field(0, STORE_SIZE - 1)


def where_field(text):
    """A register, a cell or `at`, as a (kind, number) pair."""
    if text in REGISTERS:
        return "register", REGISTERS[text]
    if text == "at":
        return "at", None
    cell = CELL(text)
    return None if cell is None else ("cell", cell)


def parse_fields(fields, parsers):
    if len(fields) != len(parsers):
        raise CommandError("wrong number of fields")
    values = []
    for text, parser in zip(fields, parsers):
        value = parser(text)
        if value is None:
            raise CommandError("bad field %s" % text)
        values.append(value)
    return values


def ordered_cells(fields):
    first, second = parse_fields(fields, (CELL, CELL))
    if second < first:
        raise CommandError("bad field %s" % fields[1])
    return first, second


class Session:
    """Holds the kept programs and the machine, and executes commands."""

    def __init__(self, output):
        self.output = output
        self.programs = {}
        self.machine = None

    def emit(self, line):
        self.output.append(line)

    def error(self, number, message):
        self.emit("line %d: %s" % (number, message))

    def loaded(self):
        if self.machine is None:
            raise CommandError("nothing loaded")
        return self.machine

    def program(self, fields):
        name, = parse_fields(fields, (name_field,))
        if name not in self.programs:
            raise CommandError("unknown program %s" % name)
        return self.programs[name]

    # -- the program block ------------------------------------------------

    def define(self, number, fields, body, ended):
        try:
            name, = parse_fields(fields, (name_field,))
            if not ended:
                raise CommandError("program without end")
        except CommandError as error:
            self.error(number, error)
            return
        try:
            program = assemble(body)
        except AssemblyFailed as failure:
            for line, message in failure.errors:
                self.error(line, message)
            return
        self.programs[name] = program
        self.emit("%s: %d cells" % (name, len(program.cells)))

    # -- single line commands ---------------------------------------------

    def cmd_list(self, fields):
        program = self.program(fields)
        labels = {}
        for name, cell in program.labels:
            labels.setdefault(cell, []).append(name + ":")
        if not program.cells and not labels:
            self.emit("empty program")
            return
        for cell, word in enumerate(program.cells):
            self.output.extend(labels.get(cell, ()))
            line = "%03d %d" % (cell, word)
            if program.is_instruction[cell]:
                line += " " + cell_text(word)
            self.emit(line)
        self.output.extend(labels.get(len(program.cells), ()))

    def cmd_names(self, fields):
        program = self.program(fields)
        if not program.names:
            self.emit("no names")
        for name in sorted(program.names):
            self.emit("%s = %d" % (name, program.names[name]))

    def cmd_load(self, fields):
        self.machine = Machine(self.program(fields))

    def cmd_input(self, fields):
        if not fields:
            raise CommandError("wrong number of fields")
        values = parse_fields(fields, [value_field] * len(fields))
        self.loaded().inputs.extend(values)

    def cmd_run(self, fields):
        limit, = parse_fields(fields, (number_field(1, LIMIT_VALUE),))
        self.output.extend(self.loaded().run(limit))

    def cmd_step(self, fields):
        count, = parse_fields(fields, (number_field(1, 99),))
        self.output.extend(self.loaded().step(count))

    def cmd_break(self, fields):
        cell, = parse_fields(fields, (CELL,))
        self.loaded().breaks.add(cell)

    def cmd_watch(self, fields):
        cell, = parse_fields(fields, (CELL,))
        self.loaded().watches.add(cell)

    def cmd_clear(self, fields):
        cell, = parse_fields(fields, (CELL,))
        machine = self.loaded()
        if cell not in machine.breaks and cell not in machine.watches:
            raise CommandError("nothing set at %d" % cell)
        machine.breaks.discard(cell)
        machine.watches.discard(cell)

    def cmd_regs(self, fields):
        parse_fields(fields, ())
        machine = self.loaded()
        self.emit(", ".join("r%d = %d" % item
                            for item in enumerate(machine.registers)))
        self.emit("at %d, flag %d, %d steps, %d inputs left"
                  % (machine.place, machine.flag, machine.total_steps,
                     len(machine.inputs)))

    def cmd_set(self, fields):
        (kind, index), value = parse_fields(fields, (where_field, value_field))
        machine = self.loaded()
        if kind == "register":
            machine.registers[index] = value
        elif kind == "cell":
            machine.store[index] = value
        else:
            if not 0 <= value < STORE_SIZE:
                raise CommandError("no cell %d" % value)
            machine.place = value

    def cmd_show(self, fields):
        first, last = ordered_cells(fields)
        store = self.loaded().store
        for cell in range(first, last + 1):
            self.emit("%03d %s" % (cell, cell_text(store[cell])))

    def cmd_dump(self, fields):
        first, last = ordered_cells(fields)
        store = self.loaded().store
        printed = False
        for start in range(first, last + 1, 10):
            words = store[start:min(start + 10, last + 1)]
            if any(words):
                printed = True
                self.emit("%03d: %s" % (start, " ".join(map(str, words))))
        if not printed:
            self.emit("all 0")

    def cmd_profile(self, fields):
        count, = parse_fields(fields, (number_field(1, 99),))
        machine = self.loaded()
        if not machine.total_steps:
            self.emit("nothing has run")
            return
        used = [c for c in range(STORE_SIZE) if machine.counts[c]]
        used.sort(key=lambda c: (-machine.counts[c], c))
        for cell in used[:count]:
            times = machine.counts[cell]
            self.emit("%03d %d times, %d%%: %s"
                      % (cell, times, times * 100 // machine.total_steps,
                         cell_text(machine.store[cell])))


COMMANDS = {
    name: getattr(Session, "cmd_" + name)
    for name in ("list names load input run step break watch clear regs set "
                 "show dump profile").split()
}


def strip_comment(text):
    return text.split(";", 1)[0]


def is_ignored(text):
    stripped = text.strip(" ")
    return not stripped or stripped.startswith("#")


def run(source):
    """Execute all commands of the input and return the output lines."""
    output = []
    session = Session(output)
    lines = source.split("\n")
    index = 0
    while index < len(lines):
        text = lines[index]
        number = index + 1
        index += 1
        if is_ignored(text):
            continue
        words = text.split()
        if words[0] == "program":
            fields = strip_comment(text).split()[1:]
            body, ended = [], False
            while index < len(lines) and not ended:
                code = strip_comment(lines[index])
                if not is_ignored(lines[index]) and code.strip(" "):
                    if code.strip(" ") == "end":
                        ended = True
                    else:
                        body.append((index + 1, code))
                index += 1
            session.define(number, fields, body, ended)
            continue
        command = COMMANDS.get(words[0])
        if command is None:
            session.error(number, "unknown command %s" % words[0])
            continue
        try:
            command(session, words[1:])
        except CommandError as error:
            session.error(number, error)
    return output


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
