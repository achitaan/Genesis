#!/usr/bin/env python3
"""Translator and simulator for a small decimal computer.

Reads commands from stdin and prints the results. The file is organised as:
instruction set, assembler (tokens, parser, three translation stages),
the machine itself, and the command interpreter.
"""
import re
import sys
from collections import deque

CELLS = 1000
LIMIT = 9999999
REGISTERS = 8
SP = 7  # r7 is the stack pointer

# --- Instruction set ---------------------------------------------------------

MNEMONICS = ("halt load store add sub mul div rem cmp jump jeq jne jlt jgt "
             "jle jge call ret push pop read print").split()
CODE = {name: code for code, name in enumerate(MNEMONICS)}

# Operand shape of every instruction: whether it has a register R, and the kind
# of its other operand ("V", "P", "T" or None).
SHAPES = {
    "halt": (False, None), "ret": (False, None),
    "load": (True, "V"), "store": (True, "P"), "add": (True, "V"),
    "sub": (True, "V"), "mul": (True, "V"), "div": (True, "V"),
    "rem": (True, "V"), "cmp": (True, "V"),
    "jump": (False, "T"), "jeq": (False, "T"), "jne": (False, "T"),
    "jlt": (False, "T"), "jgt": (False, "T"), "jle": (False, "T"),
    "jge": (False, "T"), "call": (False, "T"),
    "push": (False, "V"), "pop": (False, "P"), "read": (False, "P"),
    "print": (False, "V"),
}
MODES = {"V": (0, 1, 2, 3), "P": (1, 2, 3), "T": (1, 3)}
IMMEDIATE, DIRECT, REGISTER, INDIRECT = range(4)

REGISTER_NAMES = {f"r{k}": k for k in range(REGISTERS)}
RESERVED = set(MNEMONICS) | {"const", "data", "space"} | set(REGISTER_NAMES)

JUMP_CONDITIONS = {
    "jump": lambda flag: True,
    "jeq": lambda flag: flag == 0, "jne": lambda flag: flag != 0,
    "jlt": lambda flag: flag < 0, "jgt": lambda flag: flag > 0,
    "jle": lambda flag: flag <= 0, "jge": lambda flag: flag >= 0,
}


def encode(mnemonic, mode, register, operand):
    return CODE[mnemonic] * 100000 + mode * 10000 + register * 1000 + operand


_decoded = {}


def decode(value):
    """Return (mnemonic, mode, register, operand), or None if no instruction."""
    try:
        return _decoded[value]
    except KeyError:
        pass
    result = None
    code = value // 100000
    if value >= 0 and code < len(MNEMONICS):
        mode, register, operand = (value // 10000 % 10, value // 1000 % 10,
                                   value % 1000)
        mnemonic = MNEMONICS[code]
        has_register, kind = SHAPES[mnemonic]
        valid = register < REGISTERS if has_register else register == 0
        if kind is None:
            valid = valid and mode == 0 and operand == 0
        else:
            valid = valid and mode in MODES[kind]
            if mode in (REGISTER, INDIRECT):
                valid = valid and operand < REGISTERS
        if valid:
            result = (mnemonic, mode, register, operand)
    _decoded[value] = result
    return result


def instruction_text(value):
    decoded = decode(value)
    if decoded is None:
        return f"data {value}"
    mnemonic, mode, register, operand = decoded
    has_register, kind = SHAPES[mnemonic]
    parts = [f"r{register}"] if has_register else []
    if kind is not None:
        parts.append({IMMEDIATE: f"#{operand}", DIRECT: f"{operand}",
                      REGISTER: f"r{operand}",
                      INDIRECT: f"[r{operand}]"}[mode])
    return f"{mnemonic} {', '.join(parts)}" if parts else mnemonic


# --- Assembler: tokens and parsing -------------------------------------------

TOKEN = re.compile(r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)|(?P<number>[0-9]+)"
                   r"|(?P<sign>[:,#\[\]()+\-*=])|(?P<space> +)|(?P<bad>.)")
MAX_DEPTH = 20


class LineError(Exception):
    """An error in one line of a program."""


class Token:
    def __init__(self, kind, text, column):
        self.kind, self.text, self.column = kind, text, column


def tokenize(code):
    tokens = []
    for match in TOKEN.finditer(code):
        kind = match.lastgroup
        if kind == "bad":
            raise LineError(f"column {match.start() + 1}: "
                            f"unexpected character {match.group()}")
        if kind != "space":
            tokens.append(Token(kind, match.group(), match.start() + 1))
    return tokens


class SourceLine:
    """A parsed line: label, statement and the statement's expressions."""

    def __init__(self, number):
        self.number = number
        self.label = None
        self.statement = None    # mnemonic, "const", "data" or "space"
        self.const_name = None
        self.register = 0
        self.mode = 0
        self.operand = None      # expression, or register number
        self.expressions = []    # for const, data and space


class Parser:
    """Recursive descent parser for one line.

    Expressions are tuples: ("num", value), ("name", name), ("neg", e) or
    (sign, left, right).
    """

    def __init__(self, code):
        self.tokens = tokenize(code)
        self.end_column = len(code.rstrip(" ")) + 1
        self.position = 0

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return None

    def next_is(self, text):
        token = self.peek()
        return token is not None and token.text == text

    def fail(self):
        token = self.peek()
        if token is None:
            raise LineError(f"column {self.end_column}: unexpected end of line")
        raise LineError(f"column {token.column}: unexpected {token.text}")

    def take(self):
        token = self.peek()
        if token is None:
            self.fail()
        self.position += 1
        return token

    def expect(self, text):
        if not self.next_is(text):
            self.fail()
        self.position += 1

    def name(self):
        token = self.peek()
        if token is None or token.kind != "name":
            self.fail()
        self.position += 1
        return token.text

    def register(self):
        token = self.peek()
        if token is None or token.text not in REGISTER_NAMES:
            self.fail()
        self.position += 1
        return REGISTER_NAMES[token.text]

    def parse(self, number):
        line = SourceLine(number)
        tokens = self.tokens
        if len(tokens) >= 2 and tokens[0].kind == "name" and tokens[1].text == ":":
            line.label = tokens[0].text
            self.position = 2
            if self.peek() is None:
                return line
        self.statement(line)
        if self.peek() is not None:
            self.fail()
        return line

    def statement(self, line):
        token = self.peek()
        if token is None or token.kind != "name":
            self.fail()
        word = token.text
        if word not in CODE and word not in ("const", "data", "space"):
            raise LineError(f"column {token.column}: unknown instruction {word}")
        self.position += 1
        line.statement = word
        if word == "const":
            line.const_name = self.name()
            self.expect("=")
            line.expressions = [self.expression()]
        elif word == "space":
            line.expressions = [self.expression()]
        elif word == "data":
            line.expressions = [self.expression()]
            while self.next_is(","):
                self.position += 1
                line.expressions.append(self.expression())
        else:
            has_register, kind = SHAPES[word]
            if has_register:
                line.register = self.register()
                self.expect(",")
            if kind is not None:
                line.mode, line.operand = self.operand(kind)

    def operand(self, kind):
        token = self.peek()
        if token is None:
            self.fail()
        if token.text == "#" and kind == "V":
            self.position += 1
            return IMMEDIATE, self.expression()
        if token.text in REGISTER_NAMES and kind != "T":
            self.position += 1
            return REGISTER, REGISTER_NAMES[token.text]
        if token.text == "[":
            self.position += 1
            register = self.register()
            self.expect("]")
            return INDIRECT, register
        return DIRECT, self.expression()

    def expression(self, depth=0):
        value = self.term(depth)
        while self.next_is("+") or self.next_is("-"):
            sign = self.take().text
            value = (sign, value, self.term(depth))
        return value

    def term(self, depth):
        value = self.factor(depth)
        while self.next_is("*"):
            self.position += 1
            value = ("*", value, self.factor(depth))
        return value

    def factor(self, depth):
        token = self.peek()
        if token is None:
            self.fail()
        if token.kind == "number":
            self.position += 1
            return ("num", int(token.text))
        if token.kind == "name" and token.text not in RESERVED:
            self.position += 1
            return ("name", token.text)
        if token.text in ("-", "(") and depth < MAX_DEPTH:
            self.position += 1
            if token.text == "-":
                return ("neg", self.factor(depth + 1))
            value = self.expression(depth + 1)
            self.expect(")")
            return value
        self.fail()


# --- Assembler: translation --------------------------------------------------

def check_range(value, low=-LIMIT, high=LIMIT):
    if not low <= value <= high:
        raise LineError(f"number {value} is out of range")
    return value


def evaluate(expression, names):
    kind = expression[0]
    if kind == "num":
        return check_range(expression[1])
    if kind == "name":
        if expression[1] not in names:
            raise LineError(f"unknown name {expression[1]}")
        return names[expression[1]]
    if kind == "neg":
        return check_range(-evaluate(expression[1], names))
    left = evaluate(expression[1], names)
    right = evaluate(expression[2], names)
    if kind == "+":
        return check_range(left + right)
    if kind == "-":
        return check_range(left - right)
    return check_range(left * right)


class Program:
    def __init__(self, lines, names, labels, cells):
        self.lines = lines
        self.names = names      # name -> value
        self.labels = labels    # (name, cell) in the order of the lines
        self.cells = cells      # (value, is_instruction)


class TranslationFailed(Exception):
    def __init__(self, errors):
        super().__init__(errors)
        self.errors = errors    # (line number, message)


def parse_lines(source):
    """Stage 1: check every line by itself."""
    lines, errors, defined = [], [], set()
    for number, text in source:
        try:
            line = Parser(text).parse(number)
            own = [name for name in (line.label, line.const_name)
                   if name is not None]
            for name in own:
                if name in RESERVED:
                    raise LineError(f"{name} is reserved")
            twice = None
            for name in own:
                if name in defined and twice is None:
                    twice = name
                defined.add(name)
            if twice is not None:
                raise LineError(f"{twice} is defined twice")
            lines.append(line)
        except LineError as error:
            errors.append((number, str(error)))
    if errors:
        raise TranslationFailed(errors)
    return lines


def allocate(lines):
    """Stage 2: give out the cells and calculate const and space.

    Returns the names, the labels and the number of cells of every line.
    """
    names, labels, sizes = {}, [], []
    cell = 0
    for line in lines:
        try:
            if line.label is not None:
                names[line.label] = cell
                labels.append((line.label, cell))
            size = 0
            if line.statement == "const":
                names[line.const_name] = evaluate(line.expressions[0], names)
            elif line.statement == "space":
                size = check_range(evaluate(line.expressions[0], names),
                                   1, CELLS)
            elif line.statement == "data":
                size = len(line.expressions)
            elif line.statement is not None:
                size = 1
            if cell + size > CELLS:
                raise LineError(f"program is longer than {CELLS} cells")
        except LineError as error:
            raise TranslationFailed([(line.number, str(error))]) from None
        sizes.append(size)
        cell += size
    return names, labels, sizes


def generate(lines, names, sizes):
    """Stage 3: calculate all other expressions and fill the cells."""
    cells, errors = [], []
    for line, size in zip(lines, sizes):
        try:
            if line.statement == "space":
                cells.extend([(0, False)] * size)
            elif line.statement == "data":
                cells.extend([(evaluate(e, names), False)
                              for e in line.expressions])
            elif line.statement in CODE:
                operand = line.operand or 0
                if isinstance(operand, tuple):
                    operand = check_range(evaluate(operand, names),
                                          0, CELLS - 1)
                value = encode(line.statement, line.mode, line.register,
                               operand)
                cells.append((value, True))
        except LineError as error:
            errors.append((line.number, str(error)))
    if errors:
        raise TranslationFailed(errors)
    return cells


def translate(source):
    """Translate [(line number, code without comment)] into a Program."""
    lines = parse_lines(source)
    names, labels, sizes = allocate(lines)
    return Program(lines, names, labels, generate(lines, names, sizes))


# --- The machine -------------------------------------------------------------

class Fault(Exception):
    """An instruction that cannot be done."""


def check_cell(number):
    if not 0 <= number < CELLS:
        raise Fault(f"no cell {number}")
    return number


class Machine:
    def __init__(self, program):
        self.store = [value for value, _ in program.cells]
        self.store += [0] * (CELLS - len(self.store))
        self.registers = [0] * REGISTERS
        self.registers[SP] = CELLS
        self.place = next((cell for name, cell in program.labels
                           if name == "start"), 0)
        self.flag = 0
        self.inputs = deque()
        self.breaks = set()
        self.watches = set()
        self.steps = 0
        self.profile = [0] * CELLS
        # Results of the last instruction:
        self.changed = None     # (cell, old value) if a cell got a new value
        self.output = None
        self.halted = False

    def _write_cell(self, cell, value):
        old = self.store[cell]
        if old != value:
            self.store[cell] = value
            self.changed = (cell, old)

    def _write(self, mode, address, value):
        if mode == REGISTER:
            self.registers[address] = value
        else:
            self._write_cell(address, value)

    def execute(self):
        """Do the instruction at the place, or raise Fault changing nothing."""
        place = check_cell(self.place)
        content = self.store[place]
        decoded = decode(content)
        if decoded is None:
            raise Fault(f"bad instruction {content}")
        mnemonic, mode, register, operand = decoded
        registers = self.registers
        kind = SHAPES[mnemonic][1]

        # Find V, P or T before anything is changed.
        address = operand
        if mode == INDIRECT:
            address = check_cell(registers[operand])
        value = None
        if kind == "V":
            if mode == IMMEDIATE:
                value = operand
            elif mode == REGISTER:
                value = registers[operand]
            else:
                value = self.store[address]

        self.changed = self.output = None
        following = place + 1
        if mnemonic == "load":
            registers[register] = value
        elif mnemonic == "store":
            self._write(mode, address, registers[register])
        elif mnemonic in ("add", "sub", "mul", "div", "rem"):
            registers[register] = self._arithmetic(mnemonic,
                                                   registers[register], value)
        elif mnemonic == "cmp":
            left = registers[register]
            self.flag = (left > value) - (left < value)
        elif mnemonic in JUMP_CONDITIONS:
            if JUMP_CONDITIONS[mnemonic](self.flag):
                following = address
        elif mnemonic == "push":
            self._push(value)
        elif mnemonic == "call":
            self._push(place + 1)
            following = address
        elif mnemonic == "pop":
            self._write(mode, address, self._pop())
        elif mnemonic == "ret":
            following = self._pop()
        elif mnemonic == "read":
            if not self.inputs:
                raise Fault("no input left")
            self._write(mode, address, self.inputs.popleft())
        elif mnemonic == "print":
            self.output = value
        else:  # halt
            self.halted = True
            following = place
        self.place = following
        self.steps += 1
        self.profile[place] += 1

    @staticmethod
    def _arithmetic(mnemonic, left, right):
        if mnemonic in ("div", "rem"):
            if right == 0:
                raise Fault("division by zero")
            quotient = abs(left) // abs(right)
            if (left < 0) != (right < 0):
                quotient = -quotient
            return quotient if mnemonic == "div" else left - right * quotient
        if mnemonic == "add":
            result = left + right
        elif mnemonic == "sub":
            result = left - right
        else:
            result = left * right
        if not -LIMIT <= result <= LIMIT:
            raise Fault("number too large")
        return result

    def _push(self, value):
        top = check_cell(self.registers[SP] - 1)
        self.registers[SP] = top
        self._write_cell(top, value)

    def _pop(self):
        top = check_cell(self.registers[SP])
        value = self.store[top]
        self.registers[SP] = top + 1
        return value

    def run(self, limit):
        """Run at most limit instructions; return (outputs, final message)."""
        outputs = []
        done = 0
        self.halted = False
        while True:
            place = self.place
            try:
                self.execute()
            except Fault as fault:
                return outputs, f"stopped at {place}: {fault}, {done} steps"
            done += 1
            if self.output is not None:
                outputs.append(self.output)
            if self.halted:
                return outputs, f"halted at {place}, {done} steps"
            if self.changed is not None and self.changed[0] in self.watches:
                cell, old = self.changed
                return outputs, (f"watch {cell} changed from {old} to "
                                 f"{self.store[cell]} at {place}, {done} steps")
            if self.place in self.breaks:
                return outputs, f"break at {self.place}, {done} steps"
            if done == limit:
                return outputs, f"limit at {self.place}, {done} steps"

    def trace(self, count):
        """Do up to count instructions and describe each of them."""
        report = []
        self.halted = False
        for done in range(count):
            place = self.place
            registers = list(self.registers)
            flag = self.flag
            content = self.store[place] if 0 <= place < CELLS else None
            try:
                self.execute()
            except Fault as fault:
                report.append(f"stopped at {place}: {fault}, {done} steps")
                break
            effects = [f"r{k} = {new}" for k, (old, new)
                       in enumerate(zip(registers, self.registers))
                       if old != new]
            if self.changed is not None:
                cell = self.changed[0]
                effects.append(f"cell {cell} = {self.store[cell]}")
            if self.flag != flag:
                effects.append(f"flag = {self.flag}")
            if self.output is not None:
                effects.append(f"out {self.output}")
            if not self.halted and self.place != place + 1:
                effects.append(f"to {self.place}")
            line = f"{place:03d} {instruction_text(content)}"
            if effects:
                line += " -> " + ", ".join(effects)
            report.append(line)
            if self.halted:
                report.append(f"halted at {place}, {done + 1} steps")
                break
        return report


# --- Commands ----------------------------------------------------------------

class CommandError(Exception):
    pass


NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def name_field(word):
    return word if NAME.fullmatch(word) else None


def number_field(low, high):
    def parse(word):
        if re.fullmatch(r"[0-9]+", word) and low <= int(word) <= high:
            return int(word)
        return None
    return parse


def value_field(word):
    if re.fullmatch(r"-?[0-9]+", word) and -LIMIT <= int(word) <= LIMIT:
        return int(word)
    return None


cell_field = number_field(0, CELLS - 1)


def where_field(word):
    """A register, a cell or "at", as (kind, index)."""
    if word == "at":
        return ("at", None)
    if word in REGISTER_NAMES:
        return ("register", REGISTER_NAMES[word])
    cell = cell_field(word)
    return None if cell is None else ("cell", cell)


# command -> parsers of its fields; "input" takes one or more values.
FORMS = {
    "program": [name_field], "list": [name_field], "names": [name_field],
    "load": [name_field], "input": None,
    "run": [number_field(1, LIMIT)], "step": [number_field(1, 99)],
    "break": [cell_field], "watch": [cell_field], "clear": [cell_field],
    "regs": [], "set": [where_field, value_field],
    "show": [cell_field, cell_field], "dump": [cell_field, cell_field],
    "profile": [number_field(1, 99)],
}
NEEDS_MACHINE = {"input", "run", "step", "break", "watch", "clear", "regs",
                 "set", "show", "dump", "profile"}


def parse_fields(command, words):
    parsers = FORMS[command]
    if parsers is None:
        parsers = [value_field] * max(len(words), 1)
    if len(words) != len(parsers):
        raise CommandError("wrong number of fields")
    values = []
    for word, parser in zip(words, parsers):
        value = parser(word)
        if value is None:
            raise CommandError(f"bad field {word}")
        values.append(value)
    if command in ("show", "dump") and values[0] > values[1]:
        raise CommandError(f"bad field {words[1]}")
    return values


class Interpreter:
    def __init__(self, text):
        self.lines = text.split("\n")
        self.index = 0
        self.programs = {}
        self.machine = None
        self.out = []

    def next_line(self):
        """Return the next line that is not ignored, as (number, text)."""
        while self.index < len(self.lines):
            text = self.lines[self.index].rstrip("\r")
            self.index += 1
            stripped = text.strip(" ")
            if stripped and not stripped.startswith("#"):
                return self.index, text
        return None

    def error(self, number, message):
        self.out.append(f"line {number}: {message}")

    def read_block(self):
        """Read the lines of a program, without comments, up to "end"."""
        block = []
        while (line := self.next_line()) is not None:
            number, text = line
            code = text.split(";", 1)[0]
            if code.strip(" ") == "end":
                return block, True
            if code.strip(" "):
                block.append((number, code))
        return block, False

    def run(self):
        while (line := self.next_line()) is not None:
            number, text = line
            command, *words = text.split()
            block = None
            if command == "program":
                block = self.read_block()
            try:
                if command not in FORMS:
                    raise CommandError(f"unknown command {command}")
                values = parse_fields(command, words)
                if command in NEEDS_MACHINE and self.machine is None:
                    raise CommandError("nothing loaded")
                handler = getattr(self, "do_" + command)
                if command == "program":
                    handler(values[0], *block)
                else:
                    handler(*values)
            except CommandError as error:
                self.error(number, str(error))
        return self.out

    def do_program(self, name, source, ended):
        if not ended:
            raise CommandError("program without end")
        try:
            program = translate(source)
        except TranslationFailed as failure:
            for number, message in failure.errors:
                self.error(number, message)
            return
        self.programs[name] = program
        self.out.append(f"{name}: {len(program.cells)} cells")

    def program(self, name):
        if name not in self.programs:
            raise CommandError(f"unknown program {name}")
        return self.programs[name]

    def do_list(self, name):
        program = self.program(name)
        labels = deque(program.labels)
        result = []
        for cell, (value, is_instruction) in enumerate(program.cells):
            while labels and labels[0][1] <= cell:
                result.append(f"{labels.popleft()[0]}:")
            text = f" {instruction_text(value)}" if is_instruction else ""
            result.append(f"{cell:03d} {value}{text}")
        result.extend(f"{label}:" for label, _ in labels)
        self.out.extend(result or ["empty program"])

    def do_names(self, name):
        names = self.program(name).names
        self.out.extend([f"{key} = {names[key]}" for key in sorted(names)]
                        or ["no names"])

    def do_load(self, name):
        self.machine = Machine(self.program(name))

    def do_input(self, *values):
        self.machine.inputs.extend(values)

    def do_run(self, limit):
        outputs, message = self.machine.run(limit)
        if outputs:
            self.out.append("output " + " ".join(map(str, outputs)))
        self.out.append(message)

    def do_step(self, count):
        self.out.extend(self.machine.trace(count))

    def do_break(self, cell):
        self.machine.breaks.add(cell)

    def do_watch(self, cell):
        self.machine.watches.add(cell)

    def do_clear(self, cell):
        machine = self.machine
        if cell not in machine.breaks and cell not in machine.watches:
            raise CommandError(f"nothing set at {cell}")
        machine.breaks.discard(cell)
        machine.watches.discard(cell)

    def do_regs(self):
        machine = self.machine
        registers = ", ".join(f"r{k} = {v}"
                              for k, v in enumerate(machine.registers))
        self.out.append(registers)
        self.out.append(f"at {machine.place}, flag {machine.flag}, "
                        f"{machine.steps} steps, "
                        f"{len(machine.inputs)} inputs left")

    def do_set(self, where, value):
        kind, index = where
        if kind == "register":
            self.machine.registers[index] = value
        elif kind == "cell":
            self.machine.store[index] = value
        else:
            if not 0 <= value < CELLS:
                raise CommandError(f"no cell {value}")
            self.machine.place = value

    def do_show(self, first, last):
        store = self.machine.store
        self.out.extend(f"{cell:03d} {instruction_text(store[cell])}"
                        for cell in range(first, last + 1))

    def do_dump(self, first, last):
        store = self.machine.store
        result = []
        for start in range(first, last + 1, 10):
            values = store[start:min(start + 10, last + 1)]
            if any(values):
                result.append(f"{start:03d}: " + " ".join(map(str, values)))
        self.out.extend(result or ["all 0"])

    def do_profile(self, count):
        machine = self.machine
        used = sorted((cell for cell in range(CELLS) if machine.profile[cell]),
                      key=lambda cell: (-machine.profile[cell], cell))
        if not used:
            self.out.append("nothing has run")
        for cell in used[:count]:
            times = machine.profile[cell]
            self.out.append(f"{cell:03d} {times} times, "
                            f"{times * 100 // machine.steps}%: "
                            f"{instruction_text(machine.store[cell])}")


def main():
    output = Interpreter(sys.stdin.read()).run()
    if output:
        print("\n".join(output))


if __name__ == "__main__":
    main()
