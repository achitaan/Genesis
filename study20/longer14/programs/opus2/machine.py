"""Translate and run programs for a small decimal computer.

The file has four parts: the instruction set, the translator (tokens, syntax,
evaluation), the machine that runs a program, and the commands of the user.
"""

import operator
import re
import sys
from collections import deque
from dataclasses import dataclass, field

CELLS = 1000
REGISTERS = 8
MAX_NUMBER = 9999999
STACK_REGISTER = 7


# ---------------------------------------------------------------- instructions

# Every instruction in the order of its code, with the kinds of its operands:
# R a register, V a value, P a cell or register to write into, T a jump target.
INSTRUCTIONS = [
    ("halt", ""), ("load", "RV"), ("store", "RP"), ("add", "RV"),
    ("sub", "RV"), ("mul", "RV"), ("div", "RV"), ("rem", "RV"),
    ("cmp", "RV"), ("jump", "T"), ("jeq", "T"), ("jne", "T"),
    ("jlt", "T"), ("jgt", "T"), ("jle", "T"), ("jge", "T"),
    ("call", "T"), ("ret", ""), ("push", "V"), ("pop", "P"),
    ("read", "P"), ("print", "V"),
]
CODES = {name: code for code, (name, _) in enumerate(INSTRUCTIONS)}
OPERANDS = dict(INSTRUCTIONS)
HALT = 0

IMMEDIATE, CELL, REGISTER, POINTER = range(4)
MODES = {
    "V": (IMMEDIATE, CELL, REGISTER, POINTER),
    "P": (CELL, REGISTER, POINTER),
    "T": (CELL, POINTER),
}
MODE_TEXT = {IMMEDIATE: "#{}", CELL: "{}", REGISTER: "r{}", POINTER: "[r{}]"}

REGISTER_NAMES = {f"r{k}": k for k in range(REGISTERS)}
RESERVED = {*CODES, "const", "data", "space", *REGISTER_NAMES}


@dataclass(frozen=True)
class Instruction:
    name: str
    mode: int = 0
    register: int = 0
    operand: int = 0

    def encode(self):
        return (CODES[self.name] * 100000 + self.mode * 10000
                + self.register * 1000 + self.operand)

    def __str__(self):
        parts = []
        for kind in OPERANDS[self.name]:
            if kind == "R":
                parts.append(f"r{self.register}")
            else:
                parts.append(MODE_TEXT[self.mode].format(self.operand))
        return f"{self.name} {', '.join(parts)}".rstrip()


def decode(content):
    """Return the Instruction that a number stands for, or None."""
    code, rest = divmod(content, 100000)
    if not 0 <= code < len(INSTRUCTIONS):
        return None
    mode, rest = divmod(rest, 10000)
    register, operand = divmod(rest, 1000)
    name, kinds = INSTRUCTIONS[code]
    if register >= (REGISTERS if "R" in kinds else 1):
        return None
    if not kinds:
        if mode or operand:
            return None
    elif mode not in MODES[kinds[-1]]:
        return None
    elif mode in (REGISTER, POINTER) and operand >= REGISTERS:
        return None
    return Instruction(name, mode, register, operand)


def content_text(content):
    return str(decode(content) or f"data {content}")


# ------------------------------------------------------------ parsing of a line

class TranslationError(Exception):
    """An error in one line of a program."""


@dataclass(frozen=True)
class Token:
    kind: str       # "name", "number", "sign" or "end"
    text: str
    column: int


@dataclass(frozen=True)
class Number:
    value: int


@dataclass(frozen=True)
class Name:
    name: str


@dataclass(frozen=True)
class Negation:
    inner: object


@dataclass(frozen=True)
class Operation:
    sign: str
    left: object
    right: object


@dataclass(frozen=True)
class Const:
    name: str
    value: object


@dataclass(frozen=True)
class Data:
    values: list


@dataclass(frozen=True)
class Space:
    size: object


@dataclass(frozen=True)
class Command:
    """An instruction whose operand is still an expression."""
    name: str
    register: int
    mode: int
    operand: object


@dataclass(frozen=True)
class ProgramLine:
    number: int
    label: str | None
    statement: object | None


TOKEN = re.compile(r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)|(?P<number>[0-9]+)"
                   r"|(?P<sign>[:,#\[\]()+\-*=])")


def without_comment(text):
    return text.partition(";")[0].rstrip(" ")


def tokenize(text):
    """Cut a line without its comment into tokens, with one "end" behind them."""
    tokens = []
    position = 0
    while position < len(text):
        if text[position] == " ":
            position += 1
            continue
        match = TOKEN.match(text, position)
        if not match:
            raise TranslationError(
                f"column {position + 1}: unexpected character {text[position]}")
        tokens.append(Token(match.lastgroup, match.group(), position + 1))
        position = match.end()
    tokens.append(Token("end", "end of line", len(text) + 1))
    return tokens


class LineParser:
    """Recursive descent over the tokens of one line."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    @property
    def token(self):
        return self.tokens[self.position]

    def advance(self):
        token = self.token
        self.position += 1
        return token

    def unexpected(self):
        token = self.token
        return TranslationError(f"column {token.column}: unexpected {token.text}")

    def at_sign(self, signs):
        return self.token.kind == "sign" and self.token.text in signs

    def expect_sign(self, sign):
        if not self.at_sign(sign):
            raise self.unexpected()
        self.advance()

    def expect_name(self):
        if self.token.kind != "name":
            raise self.unexpected()
        return self.advance().text

    def expect_register(self):
        if self.token.text not in REGISTER_NAMES:
            raise self.unexpected()
        return REGISTER_NAMES[self.advance().text]

    def parse(self):
        """Return the label and the statement; either may be None."""
        label = None
        if self.token.kind != "name":
            raise self.unexpected()
        following = self.tokens[self.position + 1]
        if following.kind == "sign" and following.text == ":":
            label = self.advance().text
            self.advance()
        statement = None
        if label is None or self.token.kind != "end":
            statement = self.statement()
        if self.token.kind != "end":
            raise self.unexpected()
        return label, statement

    def statement(self):
        start = self.token
        word = self.expect_name()
        if word == "const":
            name = self.expect_name()
            self.expect_sign("=")
            return Const(name, self.expression())
        if word == "data":
            values = [self.expression()]
            while self.at_sign(","):
                self.advance()
                values.append(self.expression())
            return Data(values)
        if word == "space":
            return Space(self.expression())
        if word in CODES:
            return self.command(word)
        raise TranslationError(f"column {start.column}: unknown instruction {word}")

    def command(self, word):
        kinds = OPERANDS[word]
        register, mode, operand = 0, 0, Number(0)
        if kinds.startswith("R"):
            register = self.expect_register()
            self.expect_sign(",")
        if kinds:
            mode, operand = self.operand(MODES[kinds[-1]])
        return Command(word, register, mode, operand)

    def operand(self, modes):
        if IMMEDIATE in modes and self.at_sign("#"):
            self.advance()
            return IMMEDIATE, self.expression()
        if REGISTER in modes and self.token.text in REGISTER_NAMES:
            return REGISTER, Number(self.expect_register())
        if POINTER in modes and self.at_sign("["):
            self.advance()
            register = self.expect_register()
            self.expect_sign("]")
            return POINTER, Number(register)
        return CELL, self.expression()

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
            self.expect_sign(")")
            return inner
        if self.token.kind == "number":
            return Number(int(self.advance().text))
        if self.token.kind == "name" and self.token.text not in RESERVED:
            return Name(self.advance().text)
        raise self.unexpected()


# ------------------------------------------------------------------ translation

ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul}


def in_range(value, low=-MAX_NUMBER, high=MAX_NUMBER):
    if not low <= value <= high:
        raise TranslationError(f"number {value} is out of range")
    return value


def evaluate(expression, names):
    match expression:
        case Number(value):
            return in_range(value)
        case Name(name):
            if name not in names:
                raise TranslationError(f"unknown name {name}")
            return names[name]
        case Negation(inner):
            return -evaluate(inner, names)
        case Operation(sign, left, right):
            first = evaluate(left, names)
            second = evaluate(right, names)
            return in_range(ARITHMETIC[sign](first, second))
    raise TypeError(expression)


@dataclass
class Program:
    name: str
    cells: list = field(default_factory=list)       # the contents
    instructions: set = field(default_factory=set)  # cells made by instructions
    labels: list = field(default_factory=list)      # (label, cell) by line
    names: dict = field(default_factory=dict)       # labels and constants

    def start(self):
        return dict(self.labels).get("start", 0)

    def listing(self):
        labels = deque(self.labels)
        for number, content in enumerate(self.cells):
            while labels and labels[0][1] == number:
                yield f"{labels.popleft()[0]}:"
            text = f" {decode(content)}" if number in self.instructions else ""
            yield f"{number:03d} {content}{text}"
        for label, _ in labels:
            yield f"{label}:"


class Translator:
    """Translates the lines of one program in three stages.

    Afterwards either `errors` holds pairs (line number, message), or
    `program` is complete.
    """

    def __init__(self, name, lines):
        self.program = Program(name)
        self.errors = []
        for stage in (self.parse, self.lay_out, self.fill):
            lines = stage(lines)
            if self.errors:
                break

    def parse(self, lines):
        """Stage 1: look at every (number, text) by itself."""
        defined = set()
        parsed = []
        for number, text in lines:
            try:
                label, statement = LineParser(tokenize(text)).parse()
                self.define(label, statement, defined)
                parsed.append(ProgramLine(number, label, statement))
            except TranslationError as error:
                self.errors.append((number, str(error)))
        return parsed

    @staticmethod
    def define(label, statement, defined):
        names = [] if label is None else [label]
        if isinstance(statement, Const):
            names.append(statement.name)
        for name in names:
            if name in RESERVED:
                raise TranslationError(f"{name} is reserved")
        repeated = None
        for name in names:
            if name in defined and repeated is None:
                repeated = name
            defined.add(name)
        if repeated is not None:
            raise TranslationError(f"{repeated} is defined twice")

    def lay_out(self, lines):
        """Stage 2: give out the cells; return (first cell, line) pairs."""
        names = self.program.names
        placed = []
        cell = 0
        for line in lines:
            if line.label is not None:
                names[line.label] = cell
                self.program.labels.append((line.label, cell))
            placed.append((cell, line))
            try:
                cell += self.size(line.statement)
                if cell > CELLS:
                    raise TranslationError(f"program is longer than {CELLS} cells")
            except TranslationError as error:
                self.errors.append((line.number, str(error)))
                break
        self.program.cells = [0] * cell
        return placed

    def size(self, statement):
        """The number of cells of a statement; a const is defined here."""
        names = self.program.names
        match statement:
            case None:
                return 0
            case Const(name, value):
                names[name] = evaluate(value, names)
                return 0
            case Space(size):
                return in_range(evaluate(size, names), 1, CELLS)
            case Data(values):
                return len(values)
        return 1

    def fill(self, placed):
        """Stage 3: calculate the contents of the cells."""
        program = self.program
        for cell, line in placed:
            try:
                match line.statement:
                    case Data(values):
                        for offset, value in enumerate(values):
                            program.cells[cell + offset] = evaluate(
                                value, program.names)
                    case Command(name, register, mode, operand):
                        value = in_range(evaluate(operand, program.names),
                                         0, CELLS - 1)
                        instruction = Instruction(name, mode, register, value)
                        program.cells[cell] = instruction.encode()
                        program.instructions.add(cell)
            except TranslationError as error:
                self.errors.append((line.number, str(error)))


# ------------------------------------------------------------------ the machine

class Fault(Exception):
    """The reason why an instruction cannot be done."""


def quotient(a, b):
    if b == 0:
        raise Fault("division by zero")
    result = abs(a) // abs(b)
    return result if (a < 0) == (b < 0) else -result


def remainder(a, b):
    return a - b * quotient(a, b)


CALCULATIONS = {"add": operator.add, "sub": operator.sub, "mul": operator.mul,
                "div": quotient, "rem": remainder}
# The flags for which a jump is done.
JUMPS = {"jump": (-1, 0, 1), "jeq": (0,), "jne": (-1, 1), "jlt": (-1,),
         "jgt": (1,), "jle": (-1, 0), "jge": (0, 1)}


class Machine:
    """The store, the registers and everything counted since a load.

    The registers lie in `memory` directly behind the cells, so that a number
    from 0 to CELLS + REGISTERS - 1 is the address of a cell or a register.
    For speed, every instruction is turned once into a function ("action")
    that gets the place, does the instruction and returns the next place; it
    raises a Fault before it has changed anything.
    """

    def __init__(self, program):
        self.memory = program.cells + [0] * (CELLS + REGISTERS - len(program.cells))
        self.stack = CELLS + STACK_REGISTER     # the address of r7
        self.memory[self.stack] = CELLS
        self.place = program.start()
        self.flag = 0
        self.inputs = deque()
        self.outputs = []           # of the present command
        self.breaks = set()
        self.watches = set()
        self.counts = [0] * CELLS   # instructions done, by cell
        self.change = None          # (cell, old, new) of the last instruction
        self.actions = {}           # by content

    @property
    def registers(self):
        return self.memory[CELLS:]

    @property
    def steps(self):
        return sum(self.counts)

    # Doing instructions

    def execute(self):
        """Do one instruction; return True if it was halt."""
        place = self.place
        if not 0 <= place < CELLS:
            raise Fault(f"no cell {place}")
        content = self.memory[place]
        action = self.actions.get(content)
        if action is None:
            action = self.actions[content] = self.action(content)
        self.change = None
        self.place = action(place)
        self.counts[place] += 1
        return content == HALT

    def run(self, limit):
        """Run up to the next reason to stop, and return the line for it."""
        self.outputs = []
        for steps in range(1, limit + 1):
            place = self.place
            try:
                halted = self.execute()
            except Fault as fault:
                return f"stopped at {place}: {fault}, {steps - 1} steps"
            if halted:
                return f"halted at {place}, {steps} steps"
            if self.change and self.change[0] in self.watches:
                cell, old, new = self.change
                return (f"watch {cell} changed from {old} to {new} "
                        f"at {place}, {steps} steps")
            if self.place in self.breaks:
                return f"break at {self.place}, {steps} steps"
        return f"limit at {self.place}, {limit} steps"

    def trace(self, count):
        """Do up to `count` instructions; yield a line for each."""
        for steps in range(1, count + 1):
            place, flag, registers = self.place, self.flag, self.registers
            self.outputs = []
            text = str(decode(self.memory[place])) if 0 <= place < CELLS else ""
            try:
                halted = self.execute()
            except Fault as fault:
                yield f"stopped at {place}: {fault}, {steps - 1} steps"
                return
            effects = [f"r{k} = {new}" for k, (old, new)
                       in enumerate(zip(registers, self.registers)) if old != new]
            if self.change:
                effects.append(f"cell {self.change[0]} = {self.change[2]}")
            if self.flag != flag:
                effects.append(f"flag = {self.flag}")
            effects += [f"out {value}" for value in self.outputs]
            if self.place != place + 1 and not halted:
                effects.append(f"to {self.place}")
            arrow = " -> " if effects else ""
            yield f"{place:03d} {text}{arrow}{', '.join(effects)}"
            if halted:
                yield f"halted at {place}, {steps} steps"
                return

    # Building the actions

    def write(self, address, value):
        old = self.memory[address]
        if address < CELLS and old != value:
            self.change = (address, old, value)
        self.memory[address] = value

    def pointer(self, address):
        """Return a function for the cell whose number is at an address."""
        memory = self.memory

        def cell():
            number = memory[address]
            if not 0 <= number < CELLS:
                raise Fault(f"no cell {number}")
            return number
        return cell

    def locator(self, instruction):
        """Return a function for the address of an operand P or T."""
        operand = instruction.operand
        if instruction.mode == POINTER:
            return self.pointer(CELLS + operand)
        address = operand + (CELLS if instruction.mode == REGISTER else 0)
        return lambda: address

    def reader(self, instruction):
        """Return a function for the value of an operand V."""
        memory = self.memory
        operand = instruction.operand
        if instruction.mode == IMMEDIATE:
            return lambda: operand
        if instruction.mode == POINTER:
            cell = self.pointer(CELLS + operand)
            return lambda: memory[cell()]
        address = operand + (CELLS if instruction.mode == REGISTER else 0)
        return lambda: memory[address]

    def action(self, content):
        instruction = decode(content)
        if instruction is None:
            raise Fault(f"bad instruction {content}")
        name = instruction.name
        if name in CALCULATIONS:
            return self.calculation(instruction)
        if name in JUMPS:
            return self.jump(instruction)
        return getattr(self, f"do_{name}")(instruction)

    def calculation(self, instruction):
        memory = self.memory
        value = self.reader(instruction)
        register = CELLS + instruction.register
        calculate = CALCULATIONS[instruction.name]

        def action(place):
            result = calculate(memory[register], value())
            if not -MAX_NUMBER <= result <= MAX_NUMBER:
                raise Fault("number too large")
            memory[register] = result
            return place + 1
        return action

    def jump(self, instruction):
        target = self.locator(instruction)
        flags = JUMPS[instruction.name]

        def action(place):
            goal = target()
            return goal if self.flag in flags else place + 1
        return action

    def do_halt(self, instruction):
        return lambda place: place

    def do_load(self, instruction):
        memory = self.memory
        value = self.reader(instruction)
        register = CELLS + instruction.register

        def action(place):
            memory[register] = value()
            return place + 1
        return action

    def do_store(self, instruction):
        target = self.locator(instruction)
        register = CELLS + instruction.register

        def action(place):
            self.write(target(), self.memory[register])
            return place + 1
        return action

    def do_cmp(self, instruction):
        memory = self.memory
        value = self.reader(instruction)
        register = CELLS + instruction.register

        def action(place):
            left, right = memory[register], value()
            self.flag = (left > right) - (left < right)
            return place + 1
        return action

    def push(self, value):
        cell = self.memory[self.stack] - 1
        if not 0 <= cell < CELLS:
            raise Fault(f"no cell {cell}")
        self.memory[self.stack] = cell
        self.write(cell, value)

    def pop(self):
        cell = self.memory[self.stack]
        if not 0 <= cell < CELLS:
            raise Fault(f"no cell {cell}")
        self.memory[self.stack] = cell + 1
        return self.memory[cell]

    def do_call(self, instruction):
        target = self.locator(instruction)

        def action(place):
            goal = target()
            self.push(place + 1)
            return goal
        return action

    def do_ret(self, instruction):
        return lambda place: self.pop()

    def do_push(self, instruction):
        value = self.reader(instruction)

        def action(place):
            self.push(value())
            return place + 1
        return action

    def do_pop(self, instruction):
        target = self.locator(instruction)

        def action(place):
            address = target()
            self.write(address, self.pop())
            return place + 1
        return action

    def do_read(self, instruction):
        target = self.locator(instruction)

        def action(place):
            address = target()
            if not self.inputs:
                raise Fault("no input left")
            self.write(address, self.inputs.popleft())
            return place + 1
        return action

    def do_print(self, instruction):
        value = self.reader(instruction)

        def action(place):
            self.outputs.append(value())
            return place + 1
        return action


# ----------------------------------------------------------- fields of commands

class CommandError(Exception):
    """An error on the line of a command."""


def bad_field(text):
    return CommandError(f"bad field {text}")


def integer(low, high):
    """Return a parser for integers from low to high."""
    def parse(text):
        if not re.fullmatch(r"-?[0-9]+" if low < 0 else r"[0-9]+", text):
            raise bad_field(text)
        value = int(text)
        if not low <= value <= high:
            raise bad_field(text)
        return value
    return parse


def program_name(text):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", text):
        raise bad_field(text)
    return text


cell_number = integer(0, CELLS - 1)
any_value = integer(-MAX_NUMBER, MAX_NUMBER)


def where(text):
    """The word "at", or the address of a register or a cell."""
    if text == "at":
        return text
    if text in REGISTER_NAMES:
        return CELLS + REGISTER_NAMES[text]
    return cell_number(text)


def parse_fields(words, parsers):
    if len(words) != len(parsers):
        raise CommandError("wrong number of fields")
    return [parse(word) for parse, word in zip(parsers, words)]


# --------------------------------------------------------------------- commands

class Session:
    """Reads the commands and collects the output."""

    def __init__(self, text):
        self.lines = [(number, line)
                      for number, line in enumerate(text.split("\n"), 1)
                      if line.strip(" ") and not line.lstrip(" ").startswith("#")]
        self.next_line = 0
        self.output = []
        self.programs = {}
        self.machine = None
        # The handler and the forms of the fields of every simple command.
        self.program_commands = {
            "list": self.list_program,
            "names": self.list_names,
            "load": self.load,
        }
        self.machine_commands = {
            "run": (self.run_machine, [integer(1, 9999999)]),
            "step": (self.step, [integer(1, 99)]),
            "break": (self.set_break, [cell_number]),
            "watch": (self.set_watch, [cell_number]),
            "clear": (self.clear, [cell_number]),
            "regs": (self.show_registers, []),
            "set": (self.set_content, [where, any_value]),
            "show": (self.show, [cell_number, cell_number]),
            "dump": (self.dump, [cell_number, cell_number]),
            "profile": (self.profile, [integer(1, 99)]),
        }

    def print(self, line):
        self.output.append(line)

    def error(self, number, message):
        self.print(f"line {number}: {message}")

    def run(self):
        while self.next_line < len(self.lines):
            number, line = self.lines[self.next_line]
            self.next_line += 1
            word, *fields = line.split()
            try:
                self.command(number, word, fields)
            except CommandError as error:
                self.error(number, error)

    def command(self, number, word, fields):
        if word == "program":
            self.translate(fields)
        elif word in self.program_commands:
            [name] = parse_fields(fields, [program_name])
            if name not in self.programs:
                raise CommandError(f"unknown program {name}")
            self.program_commands[word](self.programs[name])
        elif word == "input":
            values = parse_fields(fields, [any_value] * max(1, len(fields)))
            self.loaded().inputs.extend(values)
        elif word in self.machine_commands:
            handler, parsers = self.machine_commands[word]
            values = parse_fields(fields, parsers)
            if word in ("show", "dump") and values[1] < values[0]:
                raise bad_field(fields[1])
            handler(self.loaded(), *values)
        else:
            raise CommandError(f"unknown command {word}")

    def loaded(self):
        if self.machine is None:
            raise CommandError("nothing loaded")
        return self.machine

    # Programs

    def read_block(self):
        """Return the lines up to "end" without comments, or None if it is missing."""
        block = []
        while self.next_line < len(self.lines):
            number, line = self.lines[self.next_line]
            self.next_line += 1
            code = without_comment(line)
            if code.strip(" ") == "end":
                return block
            if code:
                block.append((number, code))
        return None

    def translate(self, fields):
        block = self.read_block()
        [name] = parse_fields(fields, [program_name])
        if block is None:
            raise CommandError("program without end")
        translator = Translator(name, block)
        for number, message in translator.errors:
            self.error(number, message)
        if not translator.errors:
            self.programs[name] = translator.program
            self.print(f"{name}: {len(translator.program.cells)} cells")

    def list_program(self, program):
        self.output.extend(list(program.listing()) or ["empty program"])

    def list_names(self, program):
        for name, value in sorted(program.names.items()):
            self.print(f"{name} = {value}")
        if not program.names:
            self.print("no names")

    def load(self, program):
        self.machine = Machine(program)

    # Running

    def run_machine(self, machine, limit):
        result = machine.run(limit)
        if machine.outputs:
            self.print(f"output {' '.join(map(str, machine.outputs))}")
        self.print(result)

    def step(self, machine, count):
        self.output.extend(machine.trace(count))

    def set_break(self, machine, cell):
        machine.breaks.add(cell)

    def set_watch(self, machine, cell):
        machine.watches.add(cell)

    def clear(self, machine, cell):
        if cell not in machine.breaks | machine.watches:
            raise CommandError(f"nothing set at {cell}")
        machine.breaks.discard(cell)
        machine.watches.discard(cell)

    # Looking at the machine and changing it

    def show_registers(self, machine):
        self.print(", ".join(f"r{k} = {value}"
                             for k, value in enumerate(machine.registers)))
        self.print(f"at {machine.place}, flag {machine.flag}, "
                   f"{machine.steps} steps, {len(machine.inputs)} inputs left")

    def set_content(self, machine, target, value):
        if target != "at":
            machine.memory[target] = value
        elif 0 <= value < CELLS:
            machine.place = value
        else:
            raise CommandError(f"no cell {value}")

    def show(self, machine, first, last):
        for cell in range(first, last + 1):
            self.print(f"{cell:03d} {content_text(machine.memory[cell])}")

    def dump(self, machine, first, last):
        empty = True
        for start in range(first, last + 1, 10):
            contents = machine.memory[start:min(start + 10, last + 1)]
            if any(contents):
                self.print(f"{start:03d}: {' '.join(map(str, contents))}")
                empty = False
        if empty:
            self.print("all 0")

    def profile(self, machine, count):
        total = machine.steps
        if total == 0:
            self.print("nothing has run")
            return
        used = [cell for cell in range(CELLS) if machine.counts[cell]]
        used.sort(key=lambda cell: -machine.counts[cell])
        for cell in used[:count]:
            times = machine.counts[cell]
            self.print(f"{cell:03d} {times} times, {times * 100 // total}%: "
                       f"{content_text(machine.memory[cell])}")


def main():
    sys.setrecursionlimit(10000)    # for deeply nested expressions
    session = Session(sys.stdin.read())
    session.run()
    for line in session.output:
        print(line)


if __name__ == "__main__":
    main()
