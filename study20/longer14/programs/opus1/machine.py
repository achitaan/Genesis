"""Translate and run programs for a small decimal computer.

Commands are read from standard input, results are printed as plain text.
The file has four parts: the instruction set, the translator (tokens,
parser, three stages), the machine itself, and the command interpreter.
"""

import re
import sys
from collections import deque
from dataclasses import dataclass, field

CELLS = 1000
LARGEST = 9999999
STACK = 7  # the register used by push, pop, call and ret


class CommandError(Exception):
    """An error that is reported for a line of the input."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line


# ---------------------------------------------------------------------------
# Instruction set

NONE, VALUE, PLACE, TARGET = range(4)  # what the operand of an instruction is
IMMEDIATE, DIRECT, REGISTER, INDIRECT = range(4)  # modes

MODES = {
    NONE: (IMMEDIATE,),
    VALUE: (IMMEDIATE, DIRECT, REGISTER, INDIRECT),
    PLACE: (DIRECT, REGISTER, INDIRECT),
    TARGET: (DIRECT, INDIRECT),
}

(HALT, LOAD, STORE, ADD, SUB, MUL, DIV, REM, CMP, JUMP, JEQ, JNE, JLT, JGT,
 JLE, JGE, CALL, RET, PUSH, POP, READ, PRINT) = range(22)

# For every code: name, whether it has a register, kind of the operand
INSTRUCTIONS = (
    ("halt", False, NONE),
    ("load", True, VALUE),
    ("store", True, PLACE),
    ("add", True, VALUE),
    ("sub", True, VALUE),
    ("mul", True, VALUE),
    ("div", True, VALUE),
    ("rem", True, VALUE),
    ("cmp", True, VALUE),
    ("jump", False, TARGET),
    ("jeq", False, TARGET),
    ("jne", False, TARGET),
    ("jlt", False, TARGET),
    ("jgt", False, TARGET),
    ("jle", False, TARGET),
    ("jge", False, TARGET),
    ("call", False, TARGET),
    ("ret", False, NONE),
    ("push", False, VALUE),
    ("pop", False, PLACE),
    ("read", False, PLACE),
    ("print", False, VALUE),
)
CODES = {name: code for code, (name, _, _) in enumerate(INSTRUCTIONS)}

# The flags with which a jump is done
JUMP_FLAGS = {
    JUMP: (-1, 0, 1), JEQ: (0,), JNE: (-1, 1), JLT: (-1,), JGT: (1,),
    JLE: (-1, 0), JGE: (0, 1),
}

REGISTERS = {f"r{number}": number for number in range(8)}
RESERVED = {*CODES, "const", "data", "space", *REGISTERS}


def encode(code, mode, register, operand):
    return code * 100000 + mode * 10000 + register * 1000 + operand


def decode(content):
    """Return (code, kind, mode, register, operand), or None if CONTENT is
    not an instruction."""
    if content < 0:
        return None
    rest, operand = divmod(content, 1000)
    rest, register = divmod(rest, 10)
    code, mode = divmod(rest, 10)
    if code >= len(INSTRUCTIONS):
        return None
    _, has_register, kind = INSTRUCTIONS[code]
    if mode not in MODES[kind]:
        return None
    if register > (7 if has_register else 0):
        return None
    if kind == NONE and operand != 0:
        return None
    if mode in (REGISTER, INDIRECT) and operand > 7:
        return None
    return code, kind, mode, register, operand


OPERAND_FORMS = {IMMEDIATE: "#{}", DIRECT: "{}", REGISTER: "r{}", INDIRECT: "[r{}]"}


def content_text(content):
    """The content of a cell as an instruction, or as "data V"."""
    decoded = decode(content)
    if decoded is None:
        return f"data {content}"
    code, kind, mode, register, operand = decoded
    name, has_register, _ = INSTRUCTIONS[code]
    parts = []
    if has_register:
        parts.append(f"r{register}")
    if kind != NONE:
        parts.append(OPERAND_FORMS[mode].format(operand))
    return f"{name} {', '.join(parts)}".rstrip()


# ---------------------------------------------------------------------------
# Translator: tokens and expressions

TOKEN = re.compile(r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)|(?P<number>[0-9]+)|(?P<sign>[:,#\[\]()+\-*=])")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class Token:
    kind: str  # "name", "number", "sign" or "end"
    text: str
    column: int


def tokenize(code):
    """Cut the text of a line, without its comment, into tokens."""
    code = code.rstrip(" ")
    tokens = []
    position = 0
    while position < len(code):
        if code[position] == " ":
            position += 1
            continue
        match = TOKEN.match(code, position)
        if match is None:
            raise CommandError(f"column {position + 1}: unexpected character {code[position]}")
        tokens.append(Token(match.lastgroup, match.group(), position + 1))
        position = match.end()
    tokens.append(Token("end", "", len(code) + 1))
    return tokens


def check_range(value, low=-LARGEST, high=LARGEST):
    if not low <= value <= high:
        raise CommandError(f"number {value} is out of range")
    return value


class Number:
    def __init__(self, value):
        self.value = value

    def evaluate(self, names):
        return check_range(self.value)


class Name:
    def __init__(self, name):
        self.name = name

    def evaluate(self, names):
        if self.name not in names:
            raise CommandError(f"unknown name {self.name}")
        return names[self.name]


class Negation:
    def __init__(self, inner):
        self.inner = inner

    def evaluate(self, names):
        return -self.inner.evaluate(names)


class Operation:
    def __init__(self, sign, left, right):
        self.sign = sign
        self.left = left
        self.right = right

    def evaluate(self, names):
        left = self.left.evaluate(names)
        right = self.right.evaluate(names)
        if self.sign == "+":
            return check_range(left + right)
        if self.sign == "-":
            return check_range(left - right)
        return check_range(left * right)


# ---------------------------------------------------------------------------
# Translator: statements and the parser

@dataclass
class Const:
    name: str
    value: object


@dataclass
class Data:
    values: list


@dataclass
class Space:
    size: object


@dataclass
class Instruction:
    code: int
    mode: int
    register: int
    operand: object

    def content(self, names):
        operand = check_range(self.operand.evaluate(names), 0, CELLS - 1)
        return encode(self.code, self.mode, self.register, operand)


@dataclass
class SourceLine:
    number: int
    label: str | None
    statement: object | None


class LineParser:
    """Recursive descent parser for one line of a program."""

    def __init__(self, code):
        self.tokens = tokenize(code)
        self.index = 0

    @property
    def token(self):
        return self.tokens[self.index]

    def advance(self):
        token = self.token
        self.index += 1
        return token

    def fail(self):
        what = "end of line" if self.token.kind == "end" else self.token.text
        raise CommandError(f"column {self.token.column}: unexpected {what}")

    def at_sign(self, signs):
        return self.token.kind == "sign" and self.token.text in signs

    def expect(self, sign):
        if not self.at_sign(sign):
            self.fail()
        self.advance()

    def parse(self):
        """Return the label and the statement; either can be None."""
        label = statement = None
        following = self.tokens[min(1, len(self.tokens) - 1)]
        if self.token.kind == "name" and following.text == ":":
            label = self.advance().text
            self.advance()
        if label is None or self.token.kind != "end":
            statement = self.statement()
        if self.token.kind != "end":
            self.fail()
        return label, statement

    def statement(self):
        if self.token.kind != "name":
            self.fail()
        first = self.advance()
        if first.text in CODES:
            return self.instruction(CODES[first.text])
        if first.text == "const":
            if self.token.kind != "name":
                self.fail()
            name = self.advance().text
            self.expect("=")
            return Const(name, self.expression())
        if first.text == "data":
            values = [self.expression()]
            while self.at_sign(","):
                self.advance()
                values.append(self.expression())
            return Data(values)
        if first.text == "space":
            return Space(self.expression())
        raise CommandError(f"column {first.column}: unknown instruction {first.text}")

    def instruction(self, code):
        _, has_register, kind = INSTRUCTIONS[code]
        register = 0
        if has_register:
            register = self.register()
            self.expect(",")
        if kind == NONE:
            return Instruction(code, IMMEDIATE, register, Number(0))
        mode, operand = self.operand(MODES[kind])
        return Instruction(code, mode, register, operand)

    def register(self):
        if self.token.text not in REGISTERS:
            self.fail()
        return REGISTERS[self.advance().text]

    def operand(self, modes):
        if IMMEDIATE in modes and self.at_sign("#"):
            self.advance()
            return IMMEDIATE, self.expression()
        if REGISTER in modes and self.token.text in REGISTERS:
            return REGISTER, Number(self.register())
        if self.at_sign("["):
            self.advance()
            register = self.register()
            self.expect("]")
            return INDIRECT, Number(register)
        return DIRECT, self.expression()

    def expression(self):
        left = self.term()
        while self.at_sign("+-"):
            sign = self.advance().text
            left = Operation(sign, left, self.term())
        return left

    def term(self):
        left = self.factor()
        while self.at_sign("*"):
            sign = self.advance().text
            left = Operation(sign, left, self.factor())
        return left

    def factor(self):
        if self.at_sign("-"):
            self.advance()
            return Negation(self.factor())
        if self.at_sign("("):
            self.advance()
            inner = self.expression()
            self.expect(")")
            return inner
        if self.token.kind == "number":
            return Number(int(self.advance().text))
        if self.token.kind == "name" and self.token.text not in RESERVED:
            return Name(self.advance().text)
        self.fail()


# ---------------------------------------------------------------------------
# Translator: the three stages

@dataclass
class Program:
    name: str
    cells: list = field(default_factory=list)
    code_cells: set = field(default_factory=set)  # cells made by instructions
    names: dict = field(default_factory=dict)
    labels: list = field(default_factory=list)  # in the order of the lines

    @property
    def start(self):
        return self.names["start"] if "start" in self.labels else 0


class TranslationError(Exception):
    """Holds the errors (CommandErrors with their lines) of a program."""

    def __init__(self, errors):
        super().__init__(f"{len(errors)} errors")
        self.errors = errors


class Translator:
    def __init__(self, name, block):
        self.program = Program(name)
        self.block = block
        self.contents = []  # for every cell (line number, function of the names)

    def translate(self):
        lines = self.parse_lines()
        self.place_lines(lines)
        self.fill_cells()
        return self.program

    def parse_lines(self):
        """Stage 1: look at every line by itself."""
        lines = []
        errors = []
        defined = set()
        for number, text in self.block:
            try:
                label, statement = LineParser(text).parse()
                self.check_definitions(label, statement, defined)
                lines.append(SourceLine(number, label, statement))
            except CommandError as error:
                errors.append(CommandError(error.message, number))
        if errors:
            raise TranslationError(errors)
        return lines

    @staticmethod
    def check_definitions(label, statement, defined):
        names = [] if label is None else [label]
        if isinstance(statement, Const):
            names.append(statement.name)
        for name in names:
            if name in RESERVED:
                raise CommandError(f"{name} is reserved")
        twice = None
        for name in names:
            if name in defined and twice is None:
                twice = name
            defined.add(name)
        if twice is not None:
            raise CommandError(f"{twice} is defined twice")

    def place_lines(self, lines):
        """Stage 2: give out the cells, calculate const and space."""
        for line in lines:
            try:
                self.place_line(line)
            except CommandError as error:
                raise TranslationError([CommandError(error.message, line.number)]) from None

    def place_line(self, line):
        names = self.program.names
        statement = line.statement
        if line.label is not None:
            names[line.label] = len(self.contents)
            self.program.labels.append(line.label)
        if isinstance(statement, Const):
            names[statement.name] = statement.value.evaluate(names)
            return
        if isinstance(statement, Space):
            size = check_range(statement.size.evaluate(names), 1, CELLS)
            new = [Number(0).evaluate] * size
        elif isinstance(statement, Data):
            new = [value.evaluate for value in statement.values]
        elif isinstance(statement, Instruction):
            new = [statement.content]
            self.program.code_cells.add(len(self.contents))
        else:
            return
        if len(self.contents) + len(new) > CELLS:
            raise CommandError(f"program is longer than {CELLS} cells")
        self.contents.extend((line.number, content) for content in new)

    def fill_cells(self):
        """Stage 3: calculate the contents of all cells."""
        errors = {}
        for number, content in self.contents:
            if number in errors:
                continue
            try:
                self.program.cells.append(content(self.program.names))
            except CommandError as error:
                errors[number] = CommandError(error.message, number)
        if errors:
            raise TranslationError(list(errors.values()))


def list_program(program):
    """The lines printed by the command list."""
    labels = {}
    for label in program.labels:
        labels.setdefault(program.names[label], []).append(f"{label}:")
    lines = []
    for cell, content in enumerate(program.cells):
        lines += labels.get(cell, [])
        text = f" {content_text(content)}" if cell in program.code_cells else ""
        lines.append(f"{cell:03} {content}{text}")
    lines += labels.get(len(program.cells), [])
    return lines or ["empty program"]


# ---------------------------------------------------------------------------
# The machine

class Blocked(Exception):
    """The next instruction cannot be done."""


@dataclass
class Outcome:
    """Why the machine came to a stop, and after how many instructions."""

    message: str
    steps: int
    at_limit: bool = False

    def __str__(self):
        return f"{self.message}, {self.steps} steps"


class Machine:
    def __init__(self, program):
        self.store = program.cells + [0] * (CELLS - len(program.cells))
        self.registers = [0] * 8
        self.registers[STACK] = CELLS
        self.place = program.start
        self.flag = 0
        self.inputs = deque()
        self.breaks = set()
        self.watches = set()
        self.counts = [0] * CELLS
        self.decoded = [None] * CELLS  # decoded contents, None if not yet known

    def set_cell(self, cell, value):
        self.store[cell] = value
        self.decoded[cell] = None

    def fetch(self, place):
        """Decode the instruction at PLACE and remember it for later."""
        if not 0 <= place < CELLS:
            raise Blocked(f"no cell {place}")
        instruction = decode(self.store[place])
        if instruction is None:
            raise Blocked(f"bad instruction {self.store[place]}")
        self.decoded[place] = instruction
        return instruction

    def advance(self, limit, outputs, watches=frozenset(), breaks=frozenset()):
        """Do up to LIMIT instructions and return the Outcome.

        Printed values are appended to OUTPUTS. This is the only place that
        knows what instructions do. It is one long loop, as programs may run
        for millions of steps. Everything that can block an instruction is
        checked before the first change.
        """
        store = self.store
        registers = self.registers
        decoded = self.decoded
        counts = self.counts
        inputs = self.inputs
        place = self.place
        flag = self.flag
        steps = 0
        try:
            while steps < limit:
                instruction = decoded[place] if 0 <= place < CELLS else None
                code, kind, mode, register, operand = instruction or self.fetch(place)

                # Find V (value), or the cell of P or T (cell)
                cell = operand
                if mode == INDIRECT:
                    cell = registers[operand]
                    if not 0 <= cell < CELLS:
                        raise Blocked(f"no cell {cell}")
                if kind == VALUE:
                    if mode == IMMEDIATE:
                        value = operand
                    elif mode == REGISTER:
                        value = registers[operand]
                    else:
                        value = store[cell]

                following = place + 1
                writes = False  # whether VALUE has to be written to P

                if code <= CMP:
                    if code == ADD or code == SUB or code == MUL:
                        if code == ADD:
                            result = registers[register] + value
                        elif code == SUB:
                            result = registers[register] - value
                        else:
                            result = registers[register] * value
                        if not -LARGEST <= result <= LARGEST:
                            raise Blocked("number too large")
                        registers[register] = result
                    elif code == CMP:
                        left = registers[register]
                        flag = (left > value) - (left < value)
                    elif code == LOAD:
                        registers[register] = value
                    elif code == STORE:
                        value = registers[register]
                        writes = True
                    elif code == HALT:
                        counts[place] += 1
                        steps += 1
                        return Outcome(f"halted at {place}", steps)
                    else:
                        if value == 0:
                            raise Blocked("division by zero")
                        left = registers[register]
                        quotient = abs(left) // abs(value)
                        if (left < 0) != (value < 0):
                            quotient = -quotient
                        registers[register] = quotient if code == DIV else left - quotient * value
                elif code <= JGE:
                    if flag in JUMP_FLAGS[code]:
                        following = cell
                elif code == PRINT:
                    outputs.append(value)
                elif code == READ:
                    if not inputs:
                        raise Blocked("no input left")
                    value = inputs.popleft()
                    writes = True
                elif code == PUSH or code == CALL:
                    top = registers[STACK] - 1
                    if not 0 <= top < CELLS:
                        raise Blocked(f"no cell {top}")
                    registers[STACK] = top
                    if code == CALL:
                        value = following
                        following = cell
                    # From here on like a store to the new top of the stack
                    cell = top
                    mode = DIRECT
                    writes = True
                else:  # POP or RET
                    top = registers[STACK]
                    if not 0 <= top < CELLS:
                        raise Blocked(f"no cell {top}")
                    value = store[top]
                    registers[STACK] = top + 1
                    if code == RET:
                        following = value
                    else:
                        writes = True

                counts[place] += 1
                steps += 1
                done, place = place, following
                if writes:
                    if mode == REGISTER:
                        registers[operand] = value
                    else:
                        old = store[cell]
                        if old != value:
                            store[cell] = value
                            decoded[cell] = None
                            if cell in watches:
                                return Outcome(
                                    f"watch {cell} changed from {old} to {value} at {done}", steps)
                if place in breaks:
                    return Outcome(f"break at {place}", steps)
            return Outcome(f"limit at {place}", steps, at_limit=True)
        except Blocked as reason:
            return Outcome(f"stopped at {place}: {reason}", steps)
        finally:
            self.place = place
            self.flag = flag

    def run(self, limit):
        """Do the command run and return its lines."""
        outputs = []
        outcome = self.advance(limit, outputs, self.watches, self.breaks)
        lines = [str(outcome)]
        if outputs:
            lines.insert(0, "output " + " ".join(map(str, outputs)))
        return lines

    def step(self, count):
        """Do the command step and return its lines."""
        lines = []
        for done in range(count):
            place = self.place
            flag = self.flag
            registers = self.registers[:]
            store = self.store[:]
            outputs = []
            outcome = self.advance(1, outputs)
            if outcome.steps:
                effects = [f"r{number} = {new}"
                           for number, (old, new) in enumerate(zip(registers, self.registers))
                           if old != new]
                if store != self.store:
                    effects += [f"cell {cell} = {new}"
                                for cell, (old, new) in enumerate(zip(store, self.store))
                                if old != new]
                if flag != self.flag:
                    effects.append(f"flag = {self.flag}")
                effects += [f"out {value}" for value in outputs]
                if outcome.at_limit and self.place != place + 1:
                    effects.append(f"to {self.place}")
                arrow = " -> " if effects else ""
                lines.append(f"{place:03} {content_text(store[place])}{arrow}{', '.join(effects)}")
            if not outcome.at_limit:
                outcome.steps += done
                lines.append(str(outcome))
                break
        return lines

    def profile(self, count):
        """Do the command profile and return its lines."""
        total = sum(self.counts)
        if total == 0:
            return ["nothing has run"]
        used = [cell for cell in range(CELLS) if self.counts[cell]]
        used.sort(key=lambda cell: -self.counts[cell])
        return [f"{cell:03} {self.counts[cell]} times, {self.counts[cell] * 100 // total}%: "
                f"{content_text(self.store[cell])}" for cell in used[:count]]

    def dump(self, first, last):
        """Do the command dump and return its lines."""
        lines = []
        for start in range(first, last + 1, 10):
            contents = self.store[start:min(start + 10, last + 1)]
            if any(contents):
                lines.append(f"{start:03}: {' '.join(map(str, contents))}")
        return lines or ["all 0"]


# ---------------------------------------------------------------------------
# Fields of commands. A field type takes the text of a field, and returns its
# value or raises ValueError.

def number_field(low, high):
    def convert(text):
        if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return convert


def value_field(text):
    if not re.fullmatch("-?[0-9]+", text) or abs(int(text)) > LARGEST:
        raise ValueError(text)
    return int(text)


def name_field(text):
    if not NAME.fullmatch(text):
        raise ValueError(text)
    return text


cell_field = number_field(0, CELLS - 1)


def where_field(text):
    return text if text == "at" or text in REGISTERS else cell_field(text)


def convert_fields(types, fields):
    if len(fields) != len(types):
        raise CommandError("wrong number of fields")
    values = []
    for convert, text in zip(types, fields):
        try:
            values.append(convert(text))
        except ValueError:
            raise CommandError(f"bad field {text}") from None
    return values


# ---------------------------------------------------------------------------
# Commands

def without_comment(text):
    return text.partition(";")[0]


class Interpreter:
    def __init__(self, text):
        lines = enumerate(text.split("\n"), 1)
        self.lines = deque((number, line) for number, line in lines
                           if line.strip() and not line.lstrip().startswith("#"))
        self.output = []
        self.programs = {}
        self.loaded = None

    def run(self):
        while self.lines:
            number, line = self.lines.popleft()
            try:
                self.command(number, line)
            except CommandError as error:
                self.report(error, number)
        return self.output

    def report(self, error, number):
        self.output.append(f"line {error.line or number}: {error.message}")

    def command(self, number, line):
        word, *fields = line.split()
        if word == "program":
            self.program(without_comment(line).split()[1:])
            return
        if word not in self.COMMANDS:
            raise CommandError(f"unknown command {word}")
        types, action = self.COMMANDS[word]
        if word == "input":
            types = types * max(1, len(fields))
        values = convert_fields(types, fields)
        if word in ("show", "dump") and values[0] > values[1]:
            raise CommandError(f"bad field {fields[1]}")
        action(self, *values)

    # Programs

    def read_block(self):
        """Take the lines of a block; the second result tells if it has an end."""
        block = []
        while self.lines:
            number, line = self.lines.popleft()
            code = without_comment(line)
            if code.strip() == "end":
                return block, True
            if code.strip():
                block.append((number, code))
        return block, False

    def program(self, fields):
        block, complete = self.read_block()
        name, = convert_fields([name_field], fields)
        if not complete:
            raise CommandError("program without end")
        try:
            program = Translator(name, block).translate()
        except TranslationError as failure:
            for error in failure.errors:
                self.report(error, error.line)
            return
        self.programs[name] = program
        self.output.append(f"{name}: {len(program.cells)} cells")

    def find_program(self, name):
        if name not in self.programs:
            raise CommandError(f"unknown program {name}")
        return self.programs[name]

    def list(self, name):
        self.output += list_program(self.find_program(name))

    def names(self, name):
        names = self.find_program(name).names
        self.output += [f"{key} = {names[key]}" for key in sorted(names)] or ["no names"]

    def load(self, name):
        self.loaded = Machine(self.find_program(name))

    # The loaded machine

    @property
    def machine(self):
        if self.loaded is None:
            raise CommandError("nothing loaded")
        return self.loaded

    def input(self, *values):
        self.machine.inputs.extend(values)

    def run_machine(self, limit):
        self.output += self.machine.run(limit)

    def step(self, count):
        self.output += self.machine.step(count)

    def set_break(self, cell):
        self.machine.breaks.add(cell)

    def set_watch(self, cell):
        self.machine.watches.add(cell)

    def clear(self, cell):
        machine = self.machine
        if cell not in machine.breaks and cell not in machine.watches:
            raise CommandError(f"nothing set at {cell}")
        machine.breaks.discard(cell)
        machine.watches.discard(cell)

    def regs(self):
        machine = self.machine
        self.output.append(", ".join(f"r{number} = {value}"
                                     for number, value in enumerate(machine.registers)))
        self.output.append(f"at {machine.place}, flag {machine.flag}, {sum(machine.counts)} steps, "
                           f"{len(machine.inputs)} inputs left")

    def set(self, where, value):
        machine = self.machine
        if where == "at":
            if not 0 <= value < CELLS:
                raise CommandError(f"no cell {value}")
            machine.place = value
        elif where in REGISTERS:
            machine.registers[REGISTERS[where]] = value
        else:
            machine.set_cell(where, value)

    def show(self, first, last):
        store = self.machine.store
        self.output += [f"{cell:03} {content_text(store[cell])}"
                        for cell in range(first, last + 1)]

    def dump(self, first, last):
        self.output += self.machine.dump(first, last)

    def profile(self, count):
        self.output += self.machine.profile(count)

    # For every command the types of its fields, and what does it. The type
    # for input stands for any number of fields.
    COMMANDS = {
        "list": ([name_field], list),
        "names": ([name_field], names),
        "load": ([name_field], load),
        "input": ([value_field], input),
        "run": ([number_field(1, 9999999)], run_machine),
        "step": ([number_field(1, 99)], step),
        "break": ([cell_field], set_break),
        "watch": ([cell_field], set_watch),
        "clear": ([cell_field], clear),
        "regs": ([], regs),
        "set": ([where_field, value_field], set),
        "show": ([cell_field, cell_field], show),
        "dump": ([cell_field, cell_field], dump),
        "profile": ([number_field(1, 99)], profile),
    }


def main():
    sys.setrecursionlimit(10000)  # for expressions with very many parentheses
    for line in Interpreter(sys.stdin.read()).run():
        print(line)


if __name__ == "__main__":
    main()
