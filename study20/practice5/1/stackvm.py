"""Assembler and virtual machine for a small stack-based language.

Input is a sequence of directives:

    program NAME        start a program; instructions follow, then "end"
    run NAME [INT...]   execute with the integers as the initial stack
    list NAME           show the assembled code
    trace on|off        print the stack after every instruction

Inside a program a line is "[label:] [mnemonic [operand]]"; ";" starts a comment.
"""

import sys
from collections.abc import Callable
from enum import Enum


STEP_LIMIT = 10_000
STACK_LIMIT = 256
LARGEST = 2**63 - 1


class OperandKind(Enum):
    NONE = "no operand"
    INTEGER = "an integer"
    LABEL = "a label"
    SLOT = "a variable name"
    TEXT = "a quoted string"


OPCODES = {
    "push": OperandKind.INTEGER,
    "pop": OperandKind.NONE,
    "dup": OperandKind.NONE,
    "swap": OperandKind.NONE,
    "over": OperandKind.NONE,
    "add": OperandKind.NONE,
    "sub": OperandKind.NONE,
    "mul": OperandKind.NONE,
    "div": OperandKind.NONE,
    "mod": OperandKind.NONE,
    "eq": OperandKind.NONE,
    "lt": OperandKind.NONE,
    "load": OperandKind.SLOT,
    "store": OperandKind.SLOT,
    "jump": OperandKind.LABEL,
    "jz": OperandKind.LABEL,
    "call": OperandKind.LABEL,
    "ret": OperandKind.NONE,
    "print": OperandKind.NONE,
    "say": OperandKind.TEXT,
    "halt": OperandKind.NONE,
}


class AssemblyError(Exception):
    pass


class MachineFault(Exception):
    pass


class Instruction:
    __slots__ = ("mnemonic", "operand", "line")

    def __init__(self, mnemonic: str, operand: int | str | None, line: int):
        self.mnemonic = mnemonic
        self.operand = operand
        self.line = line

    def __str__(self) -> str:
        if self.operand is None:
            return self.mnemonic
        if OPCODES[self.mnemonic] is OperandKind.TEXT:
            return f'{self.mnemonic} "{self.operand}"'
        return f"{self.mnemonic} {self.operand}"


class Program:
    """Assembled code. Labels are resolved once the whole body has been read."""

    def __init__(self, name: str):
        self.name = name
        self.code: list[Instruction] = []
        self.labels: dict[str, int] = {}

    def add_line(self, text: str, line: int) -> None:
        text = strip_comment(text).strip()
        head, colon, rest = text.partition(":")
        if colon and head.isidentifier():
            if head in self.labels:
                raise AssemblyError(f"label '{head}' is already defined")
            self.labels[head] = len(self.code)
            text = rest.strip()
        if text:
            self.code.append(self._assemble(text, line))

    def _assemble(self, text: str, line: int) -> Instruction:
        mnemonic, _, raw = text.partition(" ")
        mnemonic = mnemonic.lower()
        raw = raw.strip()
        if mnemonic not in OPCODES:
            raise AssemblyError(f"unknown instruction '{mnemonic}'")
        kind = OPCODES[mnemonic]
        if (kind is OperandKind.NONE) != (raw == ""):
            raise AssemblyError(f"'{mnemonic}' takes {kind.value}")
        return Instruction(mnemonic, self._operand(mnemonic, kind, raw), line)

    @staticmethod
    def _operand(mnemonic: str, kind: OperandKind, raw: str) -> int | str | None:
        if kind is OperandKind.NONE:
            return None
        if kind is OperandKind.INTEGER:
            try:
                return int(raw)
            except ValueError:
                pass
        elif kind is OperandKind.TEXT:
            if len(raw) >= 2 and raw[0] == raw[-1] == '"':
                return raw[1:-1]
        elif raw.isidentifier():
            return raw
        raise AssemblyError(f"'{mnemonic}' takes {kind.value}, not '{raw}'")

    def missing_labels(self) -> list[tuple[int, str]]:
        return [
            (instruction.line, instruction.operand)
            for instruction in self.code
            if OPCODES[instruction.mnemonic] is OperandKind.LABEL
            and instruction.operand not in self.labels
        ]

    def listing(self) -> list[str]:
        names: dict[int, list[str]] = {}
        for label, address in self.labels.items():
            names.setdefault(address, []).append(label)
        lines = []
        for address, instruction in enumerate(self.code):
            lines += [f"{label}:" for label in names.get(address, [])]
            lines.append(f"  {address:3}  {instruction}")
        lines += [f"{label}:" for label in names.get(len(self.code), [])]
        return lines


def strip_comment(text: str) -> str:
    in_string = False
    for index, char in enumerate(text):
        if char == '"':
            in_string = not in_string
        elif char == ";" and not in_string:
            return text[:index]
    return text


class Machine:
    def __init__(self, program: Program, stack: list[int], trace: bool = False):
        self.program = program
        self.stack = stack
        self.trace = trace
        self.calls: list[int] = []
        self.slots: dict[str, int] = {}
        self.pc = 0
        self.steps = 0
        self.binary: dict[str, Callable[[int, int], int]] = {
            "add": lambda a, b: a + b,
            "sub": lambda a, b: a - b,
            "mul": lambda a, b: a * b,
            "div": self._divide,
            "mod": self._modulo,
            "eq": lambda a, b: int(a == b),
            "lt": lambda a, b: int(a < b),
        }

    def run(self) -> None:
        code = self.program.code
        while self.pc < len(code):
            if self.steps >= STEP_LIMIT:
                raise MachineFault(f"gave up after {STEP_LIMIT} steps")
            instruction = code[self.pc]
            self.pc += 1
            self.steps += 1
            if instruction.mnemonic == "halt":
                break
            self._execute(instruction)
            if self.trace:
                print(f"    {str(instruction):<14} {self.stack}")

    def current_line(self) -> int:
        return self.program.code[self.pc - 1].line

    def _execute(self, instruction: Instruction) -> None:
        name = instruction.mnemonic
        if name in self.binary:
            right, left = self._pop(), self._pop()
            self._push(self.binary[name](left, right))
        else:
            getattr(self, "_do_" + name)(instruction.operand)

    def _pop(self) -> int:
        if not self.stack:
            raise MachineFault("stack is empty")
        return self.stack.pop()

    def _push(self, value: int) -> None:
        if len(self.stack) >= STACK_LIMIT:
            raise MachineFault("stack overflow")
        if abs(value) > LARGEST:
            raise MachineFault("number is too large")
        self.stack.append(value)

    @staticmethod
    def _divide(left: int, right: int) -> int:
        if right == 0:
            raise MachineFault("division by zero")
        return left // right

    @staticmethod
    def _modulo(left: int, right: int) -> int:
        if right == 0:
            raise MachineFault("division by zero")
        return left % right

    def _do_push(self, value: int) -> None:
        self._push(value)

    def _do_pop(self, _) -> None:
        self._pop()

    def _do_dup(self, _) -> None:
        value = self._pop()
        self._push(value)
        self._push(value)

    def _do_swap(self, _) -> None:
        top, below = self._pop(), self._pop()
        self._push(top)
        self._push(below)

    def _do_over(self, _) -> None:
        top, below = self._pop(), self._pop()
        for value in (below, top, below):
            self._push(value)

    def _do_load(self, slot: str) -> None:
        if slot not in self.slots:
            raise MachineFault(f"variable '{slot}' has no value")
        self._push(self.slots[slot])

    def _do_store(self, slot: str) -> None:
        self.slots[slot] = self._pop()

    def _do_jump(self, label: str) -> None:
        self.pc = self.program.labels[label]

    def _do_jz(self, label: str) -> None:
        if self._pop() == 0:
            self._do_jump(label)

    def _do_call(self, label: str) -> None:
        if len(self.calls) >= STACK_LIMIT:
            raise MachineFault("too many nested calls")
        self.calls.append(self.pc)
        self._do_jump(label)

    def _do_ret(self, _) -> None:
        if not self.calls:
            raise MachineFault("'ret' without a matching 'call'")
        self.pc = self.calls.pop()

    def _do_print(self, _) -> None:
        print(f"  {self._pop()}")

    def _do_say(self, text: str) -> None:
        print(f"  {text}")


class Session:
    def __init__(self):
        self.programs: dict[str, Program] = {}
        self.open_program: Program | None = None
        self.open_errors = 0
        self.trace = False

    def feed(self, text: str, line: int) -> None:
        if self.open_program is not None:
            self._feed_body(text, line)
            return
        words = strip_comment(text).split()
        if not words:
            return
        match words:
            case ["program", name]:
                self.open_program = Program(name)
                self.open_errors = 0
            case ["run", name, *arguments]:
                self._run(name, arguments, line)
            case ["list", name]:
                if program := self._find(name, line):
                    print(f"{name}: {len(program.code)} instructions")
                    print("\n".join(program.listing()))
            case ["trace", ("on" | "off") as state]:
                self.trace = state == "on"
            case _:
                complain(line, f"bad directive '{' '.join(words)}'")

    def _feed_body(self, text: str, line: int) -> None:
        if strip_comment(text).strip() == "end":
            self._finish()
            return
        try:
            self.open_program.add_line(text, line)
        except AssemblyError as error:
            self.open_errors += 1
            complain(line, str(error))

    def _finish(self) -> None:
        program, self.open_program = self.open_program, None
        for line, label in program.missing_labels():
            self.open_errors += 1
            complain(line, f"label '{label}' is not defined")
        if self.open_errors:
            print(f"program {program.name} rejected, errors: {self.open_errors}")
        else:
            self.programs[program.name] = program
            print(f"program {program.name} assembled")

    def _find(self, name: str, line: int) -> Program | None:
        if name not in self.programs:
            complain(line, f"no program named '{name}'")
        return self.programs.get(name)

    def _run(self, name: str, arguments: list[str], line: int) -> None:
        program = self._find(name, line)
        if program is None:
            return
        try:
            stack = [int(argument) for argument in arguments]
        except ValueError:
            complain(line, "arguments must be integers")
            return
        print(f"run {' '.join([name, *arguments])}")
        machine = Machine(program, stack, self.trace)
        try:
            machine.run()
        except MachineFault as fault:
            print(f"  fault at line {machine.current_line()}: {fault}")
        else:
            print(f"  done in {machine.steps} steps, stack {machine.stack}")

    def close(self, line: int) -> None:
        if self.open_program is not None:
            complain(line, f"program '{self.open_program.name}' has no 'end'")


def complain(line: int, message: str) -> None:
    print(f"line {line}: error: {message}")


def main() -> None:
    session = Session()
    number = 0
    for number, text in enumerate(sys.stdin, start=1):
        session.feed(text.rstrip("\n"), number)
    session.close(number)


if __name__ == "__main__":
    main()
