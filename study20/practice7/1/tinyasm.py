"""Two-pass assembler and simulator for the T16, an imaginary 16-bit machine.

The input is assembly source.  A line consisting of `%%` ends the source; each
later line is one run of the program, listing the numbers offered to `in`.
Output: a listing with machine code, the symbol table, then the runs.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum, auto

MEMORY_WORDS = 1024
STEP_LIMIT = 20_000
MASK = 0xFFFF


class Shape(Enum):
    """How the operands of an instruction are written and packed."""

    NONE = auto()
    REG = auto()            # op rd
    REG_REG = auto()        # op rd, rs
    REG_IMM = auto()        # op rd, value     (value in the next word)
    REG_MEM = auto()        # op rd, [rs+off]  (offset in the next word)
    TARGET = auto()         # op address       (address in the next word)

    @property
    def words(self) -> int:
        return 2 if self in (Shape.REG_IMM, Shape.REG_MEM, Shape.TARGET) else 1


OPCODES: dict[str, tuple[int, Shape]] = {
    "halt": (0x00, Shape.NONE), "ret": (0x01, Shape.NONE),
    "in": (0x10, Shape.REG), "out": (0x11, Shape.REG),
    "push": (0x12, Shape.REG), "pop": (0x13, Shape.REG), "outc": (0x14, Shape.REG),
    "mov": (0x20, Shape.REG_REG), "add": (0x21, Shape.REG_REG), "sub": (0x22, Shape.REG_REG),
    "mul": (0x23, Shape.REG_REG), "div": (0x24, Shape.REG_REG), "cmp": (0x25, Shape.REG_REG),
    "li": (0x30, Shape.REG_IMM), "addi": (0x31, Shape.REG_IMM), "cmpi": (0x32, Shape.REG_IMM),
    "ld": (0x40, Shape.REG_MEM), "st": (0x41, Shape.REG_MEM),
    "jmp": (0x50, Shape.TARGET), "jz": (0x51, Shape.TARGET), "jnz": (0x52, Shape.TARGET),
    "jlt": (0x53, Shape.TARGET), "call": (0x54, Shape.TARGET),
}
BY_CODE = {code: (name, shape) for name, (code, shape) in OPCODES.items()}

LABEL = re.compile(r"\s*([A-Za-z_]\w*):")
MEMORY = re.compile(r"\[\s*(r[0-7])\s*(?:([+-])\s*([^\]]+?)\s*)?\]")
TERM = re.compile(r"\s*([+-]?)\s*('(?:\\.|[^'\\])'|0x[0-9a-fA-F]+|\d+|[A-Za-z_]\w*)\s*")
ESCAPES = {"n": "\n", "t": "\t", "0": "\0", "\\": "\\", "'": "'", '"': '"'}


class AsmError(Exception):
    """A mistake in the source, reported against its line."""


class MachineFault(Exception):
    """A mistake made by the running program."""


@dataclass
class Statement:
    line_no: int
    source: str
    address: int = 0
    op: str = ""
    operands: list[str] = field(default_factory=list)
    words: list[int] = field(default_factory=list)


def unescape(text: str) -> str:
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m[1], m[1]), text)


def strip_comment(line: str) -> str:
    match = re.match(r"""(?:[^;"']|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])')*""", line)
    rest = line[match.end():] if match else line
    if rest and rest[0] != ";":
        raise AsmError("unterminated quote")
    return line[: len(line) - len(rest)].rstrip()


def split_operands(text: str) -> list[str]:
    parts = re.findall(r"""(?:[^,"']|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])')+""", text)
    return [part.strip() for part in parts]


class Assembler:
    def __init__(self) -> None:
        self.symbols: dict[str, int] = {}
        self.statements: list[Statement] = []
        self.errors: list[tuple[int, str]] = []

    def assemble(self, lines: list[str]) -> list[int]:
        address = 0
        for number, line in enumerate(lines, 1):
            statement = Statement(number, line.rstrip(), address)
            self.statements.append(statement)
            try:
                address += self.first_pass(statement)
            except AsmError as exc:
                self.errors.append((number, str(exc)))
                statement.op = ""
        image: list[int] = []
        for statement in self.statements:
            try:
                statement.words = list(self.encode(statement)) if statement.op else []
            except AsmError as exc:
                self.errors.append((statement.line_no, str(exc)))
            image += statement.words
        if len(image) > MEMORY_WORDS:
            self.errors.append((len(lines), "program does not fit in memory"))
        self.errors.sort()
        return image

    def define(self, name: str, value: int) -> None:
        if name in self.symbols:
            raise AsmError(f"symbol {name!r} is already defined")
        if re.fullmatch(r"r[0-7]", name):
            raise AsmError(f"{name!r} is a register name")
        self.symbols[name] = value

    def first_pass(self, statement: Statement) -> int:
        """Record labels, split the statement and return its size in words."""
        text = strip_comment(statement.source)
        while match := LABEL.match(text):
            self.define(match[1], statement.address)
            text = text[match.end():]
        op, _, rest = text.strip().partition(" ")
        statement.op = op.lower()
        statement.operands = operands = split_operands(rest)
        match statement.op:
            case "":
                return 0
            case ".equ":
                if len(operands) != 2:
                    raise AsmError(".equ needs a name and a value")
                self.define(operands[0], self.value(operands[1]))
                statement.op = ""
                return 0
            case ".word":
                return len(operands)
            case ".space":
                size = self.value(operands[0]) if len(operands) == 1 else -1
                if size < 0:
                    raise AsmError(".space needs one non-negative size")
                return size
            case ".string":
                if len(operands) != 1 or not re.fullmatch(r'".*"', operands[0]):
                    raise AsmError(".string needs one quoted string")
                return len(unescape(operands[0][1:-1])) + 1
            case name if name in OPCODES:
                return OPCODES[name][1].words
            case name:
                raise AsmError(f"unknown instruction {name!r}")

    def value(self, text: str) -> int:
        """Evaluate a sum of numbers, characters and symbols."""
        total, pos = 0, 0
        while pos < len(text) or pos == 0:
            match = TERM.match(text, pos)
            if not match or (pos and not match[1]):
                raise AsmError(f"bad expression {text!r}")
            token = match[2]
            if token[0] == "'":
                amount = ord(unescape(token[1:-1]))
            elif token[0].isdigit():
                amount = int(token, 16 if token.startswith("0x") else 10)
            elif token in self.symbols:
                amount = self.symbols[token]
            else:
                raise AsmError(f"undefined symbol {token!r}")
            total += -amount if match[1] == "-" else amount
            pos = match.end()
        if not -0x8000 <= total <= MASK:
            raise AsmError(f"{text!r} does not fit in 16 bits")
        return total & MASK

    def encode(self, statement: Statement) -> Iterator[int]:
        op, operands = statement.op, statement.operands
        if op == ".word":
            yield from map(self.value, operands)
            return
        if op == ".space":
            yield from [0] * self.value(operands[0])
            return
        if op == ".string":
            yield from map(ord, unescape(operands[0][1:-1]) + "\0")
            return
        code, shape = OPCODES[op]
        expected = {Shape.NONE: 0, Shape.REG: 1, Shape.TARGET: 1}.get(shape, 2)
        if len(operands) != expected:
            raise AsmError(f"{op} takes {expected} operand(s), got {len(operands)}")
        match shape:
            case Shape.NONE:
                yield code << 8
            case Shape.REG:
                yield code << 8 | register(operands[0]) << 4
            case Shape.REG_REG:
                yield code << 8 | register(operands[0]) << 4 | register(operands[1])
            case Shape.REG_IMM:
                yield code << 8 | register(operands[0]) << 4
                yield self.value(operands[1])
            case Shape.REG_MEM:
                match = MEMORY.fullmatch(operands[1])
                if not match:
                    raise AsmError(f"expected [register+offset], got {operands[1]!r}")
                yield code << 8 | register(operands[0]) << 4 | register(match[1])
                yield self.value((match[2] or "") + (match[3] or "0"))
            case Shape.TARGET:
                yield code << 8
                yield self.value(operands[0])


def register(text: str) -> int:
    if not re.fullmatch(r"r[0-7]", text):
        raise AsmError(f"expected a register, got {text!r}")
    return int(text[1])


def signed(word: int) -> int:
    return word - 0x10000 if word & 0x8000 else word


ARITHMETIC: dict[str, Callable[[int, int], int]] = {
    "mov": lambda a, b: b, "li": lambda a, b: b,
    "add": lambda a, b: a + b, "addi": lambda a, b: a + b,
    "sub": lambda a, b: a - b, "mul": lambda a, b: a * b,
    "div": lambda a, b: int(a / b),
}


class Machine:
    """Registers r0-r7; r7 is the stack pointer and starts past the memory."""

    def __init__(self, image: list[int], inputs: list[int]) -> None:
        self.memory = image + [0] * (MEMORY_WORDS - len(image))
        self.regs = [0] * 7 + [MEMORY_WORDS]
        self.inputs = iter(inputs)
        self.flag = 0
        self.pc = 0
        self.steps = 0
        self.output: list[str] = []

    def load(self, address: int) -> int:
        if not 0 <= address < MEMORY_WORDS:
            raise MachineFault(f"address {address} is outside memory")
        return self.memory[address]

    def store(self, address: int, value: int) -> None:
        self.load(address)
        self.memory[address] = value & MASK

    def push(self, value: int) -> None:
        self.regs[7] = (self.regs[7] - 1) & MASK
        self.store(self.regs[7], value)

    def pop(self) -> int:
        value = self.load(self.regs[7])
        self.regs[7] += 1
        return value

    def fetch(self) -> int:
        word = self.load(self.pc)
        self.pc += 1
        return word

    def run(self) -> None:
        while self.step():
            self.steps += 1
            if self.steps >= STEP_LIMIT:
                raise MachineFault(f"no halt within {STEP_LIMIT} steps")

    def step(self) -> bool:
        word = self.fetch()
        if word >> 8 not in BY_CODE:
            raise MachineFault(f"illegal instruction {word:04x} at {self.pc - 1:04x}")
        name, shape = BY_CODE[word >> 8]
        rd, rs = word >> 4 & 7, word & 7
        extra = self.fetch() if shape.words == 2 else 0
        regs = self.regs
        match name:
            case "halt":
                return False
            case "ret":
                self.pc = self.pop()
            case "in":
                regs[rd] = next(self.inputs, 0) & MASK
            case "out":
                self.output.append(f"{signed(regs[rd])} ")
            case "outc":
                self.output.append(chr(regs[rd]))
            case "push":
                self.push(regs[rd])
            case "pop":
                regs[rd] = self.pop()
            case "ld":
                regs[rd] = self.load((regs[rs] + extra) & MASK)
            case "st":
                self.store((regs[rs] + extra) & MASK, regs[rd])
            case "cmp" | "cmpi":
                other = regs[rs] if name == "cmp" else extra
                self.flag = signed(regs[rd]) - signed(other)
            case "call":
                self.push(self.pc)
                self.pc = extra
            case "jmp" | "jz" | "jnz" | "jlt":
                taken = {"jmp": True, "jz": self.flag == 0,
                         "jnz": self.flag != 0, "jlt": self.flag < 0}
                if taken[name]:
                    self.pc = extra
            case _:
                right = regs[rs] if shape is Shape.REG_REG else extra
                if name == "div" and right == 0:
                    raise MachineFault("division by zero")
                regs[rd] = ARITHMETIC[name](signed(regs[rd]), signed(right)) & MASK
        return True


def print_listing(assembler: Assembler) -> None:
    for item in assembler.statements:
        chunks = [item.words[i:i + 4] for i in range(0, len(item.words), 4)] or [[]]
        for index, chunk in enumerate(chunks):
            where = f"{item.address + 4 * index:04x}" if chunk else ""
            code = " ".join(f"{word:04x}" for word in chunk)
            source = f"{item.line_no:4}  {item.source}" if index == 0 else ""
            print(f"{where:4}  {code:19} {source}".rstrip())


def main() -> None:
    lines = sys.stdin.read().splitlines()
    split = lines.index("%%") if "%%" in lines else len(lines)
    assembler = Assembler()
    image = assembler.assemble(lines[:split])
    print_listing(assembler)
    print("\nsymbols")
    for name, value in sorted(assembler.symbols.items(), key=lambda item: (item[1], item[0])):
        print(f"  {value:04x} {name}")
    if assembler.errors:
        print(f"\n{len(assembler.errors)} error(s)")
        for number, message in assembler.errors:
            print(f"  line {number}: {message}")
        print("not run")
        return
    for line in lines[split + 1:]:
        print(f"\nrun with [{line.strip()}]")
        try:
            machine = Machine(image, [int(word) for word in line.split()])
        except ValueError:
            print("  bad input: whole numbers expected")
            continue
        try:
            machine.run()
            status = "halted"
        except MachineFault as fault:
            status = f"fault: {fault}"
        for text in "".join(machine.output).splitlines():
            print(f"  | {text.rstrip()}")
        print(f"  {status} after {machine.steps} steps")


if __name__ == "__main__":
    main()
