"""Two-pass assembler with labels and macros for a tiny register machine.

Source lines have the form  [label:] [mnemonic [operand, ...]] [; comment]

Registers are r0-r7. Operands may be expressions over numbers (decimal, 0x, 0b,
'c'), symbols and + - * / ( ). Directives:

    .org ADDR           continue assembling at ADDR
    .equ NAME, EXPR     define a constant
    .byte EXPR, ...     emit bytes
    .word EXPR, ...     emit 16 bit little endian words
    .ascii "TEXT"       emit the characters of TEXT
    .macro NAME a, b    start a macro; refer to parameters as \\a and \\b
    .endm               end it; \\@ in a body is unique per expansion

The output is a listing, the symbol table and any errors.
"""

from __future__ import annotations

import ast
import operator
import re
import sys
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field

MEMORY_SIZE = 0x10000
MAX_EXPANSION_DEPTH = 16

LABEL = re.compile(r"^\s*([A-Za-z_.$][\w.$]*):")
SYMBOL = re.compile(r"[A-Za-z_][\w]*")
REGISTER = re.compile(r"r[0-7]", re.IGNORECASE)
# Commas and semicolons inside quotes must not split operands or start comments.
QUOTED = r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])'"""
COMMENT = re.compile(rf"({QUOTED})|;.*")
OPERAND = re.compile(rf"(?:{QUOTED}|[^,])+")
CHARACTER = re.compile(r"'(\\.|[^'\\])'")

# mnemonic -> (opcode, operand signature). r: register, i: imm8, a: addr16
INSTRUCTIONS: dict[str, tuple[int, str]] = {
    "nop": (0x00, ""),
    "halt": (0x01, ""),
    "ldi": (0x10, "ri"),
    "mov": (0x11, "rr"),
    "load": (0x12, "ra"),
    "store": (0x13, "ra"),
    "add": (0x20, "rr"),
    "sub": (0x21, "rr"),
    "and": (0x22, "rr"),
    "or": (0x23, "rr"),
    "xor": (0x24, "rr"),
    "addi": (0x25, "ri"),
    "cmpi": (0x26, "ri"),
    "jmp": (0x30, "a"),
    "jz": (0x31, "a"),
    "jnz": (0x32, "a"),
    "call": (0x33, "a"),
    "ret": (0x34, ""),
    "push": (0x40, "r"),
    "pop": (0x41, "r"),
    "out": (0x50, "r"),
}

BINARY_OPERATORS: dict[type[ast.operator], Callable[[int, int], int]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.floordiv,
    ast.FloorDiv: operator.floordiv,
}


class AsmError(Exception):
    pass


@dataclass(frozen=True)
class Line:
    number: int
    text: str
    label: str | None
    mnemonic: str
    operands: tuple[str, ...]


@dataclass
class Macro:
    name: str
    parameters: tuple[str, ...]
    line: int
    body: list[str] = field(default_factory=list)


@dataclass
class Statement:
    """A line that occupies memory, sized in pass one and encoded in pass two."""

    line: Line
    address: int
    size: int
    code: bytes = b""


def parse_line(number: int, text: str) -> Line:
    code = COMMENT.sub(lambda m: m[1] or "", text).rstrip()
    label = None
    if found := LABEL.match(code):
        label, code = found[1], code[found.end() :]
    mnemonic, _, rest = code.strip().partition(" ")
    operands = tuple(part.strip() for part in OPERAND.findall(rest.strip()))
    return Line(number, text.rstrip(), label, mnemonic.lower(), operands)


def evaluate(expression: str, symbols: Mapping[str, int]) -> int:
    """Evaluate an integer expression by walking a restricted syntax tree."""

    def visit(node: ast.expr) -> int:
        match node:
            case ast.Constant(value=int(value)) if not isinstance(value, bool):
                return value
            case ast.Name(id=name):
                if name not in symbols:
                    raise AsmError(f"undefined symbol '{name}'")
                return symbols[name]
            case ast.UnaryOp(op=ast.USub(), operand=operand):
                return -visit(operand)
            case ast.BinOp(left=left, op=op, right=right) if type(op) in BINARY_OPERATORS:
                try:
                    return BINARY_OPERATORS[type(op)](visit(left), visit(right))
                except ZeroDivisionError:
                    raise AsmError("division by zero") from None
            case _:
                raise AsmError(f"unsupported expression '{expression}'")

    source = CHARACTER.sub(lambda m: str(ord(unescape(m[1]))), expression)
    try:
        tree = ast.parse(source.strip(), mode="eval")
    except SyntaxError:
        raise AsmError(f"bad expression '{expression}'") from None
    return visit(tree.body)


def unescape(text: str) -> str:
    escapes = {"n": "\n", "t": "\t", "0": "\0", "\\": "\\", '"': '"', "'": "'"}

    def replace(match: re.Match[str]) -> str:
        if match[1] not in escapes:
            raise AsmError(f"unknown escape '\\{match[1]}'")
        return escapes[match[1]]

    return re.sub(r"\\(.)", replace, text)


def fit(value: int, bits: int) -> int:
    """Accept signed or unsigned values and return the unsigned encoding."""
    if not -(1 << (bits - 1)) <= value < (1 << bits):
        raise AsmError(f"value {value} does not fit in {bits} bits")
    return value & ((1 << bits) - 1)


class Preprocessor:
    """Collects macro definitions and expands their uses."""

    def __init__(self, errors: list[tuple[int, str]]) -> None:
        self.macros: dict[str, Macro] = {}
        self.errors = errors
        self.expansions = 0

    def process(self, source: list[str]) -> Iterator[Line]:
        current: Macro | None = None
        for number, text in enumerate(source, start=1):
            line = parse_line(number, text)
            if line.mnemonic == ".macro":
                if current:
                    self.errors.append((number, "macros cannot be nested"))
                else:
                    current = self.open_macro(line)
            elif line.mnemonic == ".endm":
                if current is None:
                    self.errors.append((number, ".endm without .macro"))
                elif current.name:
                    self.macros[current.name] = current
                current = None
            elif current:
                current.body.append(text)
            else:
                yield from self.expand(line, depth=0)
        if current:
            self.errors.append((current.line, f"macro '{current.name}' is never closed"))

    def open_macro(self, line: Line) -> Macro:
        """An invalid header still opens a macro, so that its body is skipped."""
        words = " ".join(line.operands).replace(",", " ").split()
        name, *parameters = words or [""]
        name = name.lower()
        problem = None
        if not name:
            problem = ".macro needs a name"
        elif name in INSTRUCTIONS or name in self.macros:
            problem = f"'{name}' is already defined"
        if problem:
            self.errors.append((line.number, problem))
            name = ""
        return Macro(name, tuple(parameters), line.number)

    def expand(self, line: Line, depth: int) -> Iterator[Line]:
        macro = self.macros.get(line.mnemonic)
        if macro is None:
            yield line
            return
        if depth >= MAX_EXPANSION_DEPTH:
            self.errors.append((line.number, f"macro '{macro.name}' recurses too deeply"))
            return
        if len(line.operands) != len(macro.parameters):
            self.errors.append(
                (line.number, f"macro '{macro.name}' takes {len(macro.parameters)} argument(s)")
            )
            return
        if line.label:
            yield Line(line.number, f"{line.label}:", line.label, "", ())
        self.expansions += 1
        unique = str(self.expansions)
        arguments = dict(zip(macro.parameters, line.operands))
        for body in macro.body:
            text = re.sub(
                r"\\(@|[A-Za-z_]\w*)",
                lambda m: unique if m[1] == "@" else arguments.get(m[1], m[0]),
                body,
            )
            yield from self.expand(parse_line(line.number, text), depth + 1)


class Assembler:
    def __init__(self) -> None:
        self.symbols: dict[str, int] = {}
        self.statements: list[Statement] = []
        self.errors: list[tuple[int, str]] = []
        self.used: dict[int, int] = {}  # address -> line that filled it

    def define(self, name: str, value: int) -> None:
        if not SYMBOL.fullmatch(name) or REGISTER.fullmatch(name):
            raise AsmError(f"'{name}' is not a valid symbol name")
        if name in self.symbols:
            raise AsmError(f"symbol '{name}' is already defined")
        self.symbols[name] = value

    def size_of(self, line: Line) -> int:
        match line.mnemonic:
            case ".byte":
                return len(line.operands)
            case ".word":
                return 2 * len(line.operands)
            case ".ascii":
                return len(self.string_operand(line))
            case name if name in INSTRUCTIONS:
                signature = INSTRUCTIONS[name][1]
                return 1 + sum(2 if kind == "a" else 1 for kind in signature)
            case name:
                raise AsmError(f"unknown mnemonic '{name}'")

    @staticmethod
    def string_operand(line: Line) -> bytes:
        match line.operands:
            case [text] if len(text) >= 2 and text[0] == text[-1] == '"':
                try:
                    return unescape(text[1:-1]).encode("ascii")
                except UnicodeEncodeError:
                    raise AsmError("only ASCII text is allowed") from None
            case _:
                raise AsmError(".ascii needs one quoted string")

    def first_pass(self, lines: Iterator[Line]) -> None:
        address = 0
        for line in lines:
            try:
                if line.label:
                    self.define(line.label, address)
                match line.mnemonic:
                    case "":
                        continue
                    case ".org":
                        if len(line.operands) != 1:
                            raise AsmError(".org needs one address")
                        target = evaluate(line.operands[0], self.symbols)
                        if not 0 <= target < MEMORY_SIZE:
                            raise AsmError(f"address {target} is out of range")
                        address = target
                    case ".equ":
                        if len(line.operands) != 2:
                            raise AsmError(".equ needs a name and a value")
                        name, expression = line.operands
                        self.define(name, evaluate(expression, self.symbols))
                    case _:
                        size = self.size_of(line)
                        if address + size > MEMORY_SIZE:
                            raise AsmError("program runs past the end of memory")
                        self.statements.append(Statement(line, address, size))
                        address += size
            except AsmError as exc:
                self.errors.append((line.number, str(exc)))

    def encode(self, line: Line) -> bytes:
        def value(text: str, bits: int) -> int:
            return fit(evaluate(text, self.symbols), bits)

        match line.mnemonic:
            case ".byte":
                return bytes(value(op, 8) for op in line.operands)
            case ".word":
                return b"".join(value(op, 16).to_bytes(2, "little") for op in line.operands)
            case ".ascii":
                return self.string_operand(line)
        opcode, signature = INSTRUCTIONS[line.mnemonic]
        if len(line.operands) != len(signature):
            raise AsmError(f"{line.mnemonic} takes {len(signature)} operand(s)")
        code = bytearray([opcode])
        for kind, text in zip(signature, line.operands):
            if kind == "r":
                if not REGISTER.fullmatch(text):
                    raise AsmError(f"'{text}' is not a register")
                code.append(int(text[1]))
            elif kind == "i":
                code.append(value(text, 8))
            else:
                code += value(text, 16).to_bytes(2, "little")
        return bytes(code)

    def second_pass(self) -> None:
        for statement in self.statements:
            number = statement.line.number
            try:
                statement.code = self.encode(statement.line)
                for address in range(statement.address, statement.address + statement.size):
                    if address in self.used:
                        raise AsmError(
                            f"address {address:04X} already used by line {self.used[address]}"
                        )
                    self.used[address] = number
            except AsmError as exc:
                self.errors.append((number, str(exc)))

    def assemble(self, source: list[str]) -> None:
        self.first_pass(Preprocessor(self.errors).process(source))
        self.second_pass()

    def listing(self) -> Iterator[str]:
        for statement in self.statements:
            data = statement.code.hex(" ").upper() or "??"
            # Long data is wrapped, four bytes to a row.
            rows = [data[i : i + 12].strip() for i in range(0, len(data), 12)]
            source = statement.line.text.strip()
            yield f"{statement.address:04X}  {rows[0]:<11}  {statement.line.number:>3}  {source}"
            for offset, row in enumerate(rows[1:], start=1):
                yield f"{statement.address + 4 * offset:04X}  {row}"

    def report(self) -> Iterator[str]:
        yield from self.listing()
        yield "symbols:"
        for name, value in sorted(self.symbols.items(), key=lambda kv: (kv[1], kv[0])):
            yield f"  {name:<14} {value:>6}  0x{value & 0xFFFF:04X}"
        total = sum(len(s.code) for s in self.statements)
        yield f"{total} byte(s), {len(self.errors)} error(s)"
        for number, message in sorted(self.errors, key=lambda e: e[0]):
            yield f"line {number}: {message}"


def main() -> None:
    assembler = Assembler()
    assembler.assemble(sys.stdin.read().splitlines())
    print("\n".join(assembler.report()))


if __name__ == "__main__":
    main()
