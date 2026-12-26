"""Assembler and simulator for a tiny 16-bit register machine.

Each ".program NAME" section of the input is assembled in two passes, listed,
and then run.
"""
import re
import sys

REGISTERS = {f"r{i}": i for i in range(8)}
MEMORY_WORDS = 1024
STEP_LIMIT = 5000

# mnemonic -> (opcode, operand signature)
# d: destination register, s: source register, v: register or immediate,
# a: address expression, m: memory reference like [r1+4]
OPCODES = {
    "halt": (0x00, ""),
    "mov": (0x01, "dv"),
    "add": (0x02, "dsv"),
    "sub": (0x03, "dsv"),
    "mul": (0x04, "dsv"),
    "div": (0x05, "dsv"),
    "mod": (0x06, "dsv"),
    "and": (0x07, "dsv"),
    "xor": (0x08, "dsv"),
    "shl": (0x09, "dsv"),
    "ld": (0x10, "dm"),
    "st": (0x11, "sm"),
    "jmp": (0x20, "a"),
    "jz": (0x21, "sa"),
    "jnz": (0x22, "sa"),
    "jlt": (0x23, "sva"),
    "call": (0x24, "a"),
    "ret": (0x25, ""),
    "push": (0x30, "v"),
    "pop": (0x31, "d"),
    "out": (0x40, "v"),
    "outc": (0x41, "v"),
    "outs": (0x42, "v"),
}

ARITHMETIC = {
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "mul": lambda a, b: a * b,
    "div": lambda a, b: a // b,
    "mod": lambda a, b: a % b,
    "and": lambda a, b: a & b,
    "xor": lambda a, b: a ^ b,
    "shl": lambda a, b: a << (b & 15),
}


class AsmError(Exception):
    pass


class Trap(Exception):
    pass


def signed(word):
    word &= 0xFFFF
    return word - 0x10000 if word & 0x8000 else word


def strip_comment(line):
    """Remove a ';' comment, leaving semicolons inside quotes alone."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == ";":
            return line[:i]
    return line


def split_operands(text):
    if not text.strip():
        return []
    return [part.strip() for part in re.split(r",(?=(?:[^\"']*[\"'][^\"']*[\"'])*[^\"']*$)", text)]


def evaluate(expr, symbols):
    """Sum and difference of numbers, characters and symbols."""
    tokens = re.findall(r"'\\?.'|0x[0-9a-fA-F]+|\d+|[A-Za-z_]\w*|[+-]|\S", expr)
    total, sign, want_term = 0, 1, True
    for tok in tokens:
        if tok in "+-" and len(tok) == 1:
            if tok == "-":
                sign = -sign
            want_term = True
            continue
        if not want_term:
            raise AsmError(f"missing operator before {tok!r}")
        if tok.startswith("0x"):
            value = int(tok, 16)
        elif tok.isdigit():
            value = int(tok)
        elif tok.startswith("'") and len(tok) > 2:
            value = ord(tok[1:-1].encode().decode("unicode_escape"))
        elif tok in symbols:
            value = symbols[tok]
        elif re.fullmatch(r"[A-Za-z_]\w*", tok):
            raise AsmError(f"undefined symbol {tok!r}")
        else:
            raise AsmError(f"bad token {tok!r}")
        total += sign * value
        sign, want_term = 1, False
    if want_term:
        raise AsmError(f"incomplete expression {expr!r}")
    return total


class Assembler:
    def __init__(self, lines):
        self.lines = lines  # list of (line number, text)
        self.symbols = {}
        self.statements = []  # (line number, address, op, operands)
        self.memory = [0] * MEMORY_WORDS
        self.code = {}
        self.errors = []
        self.data_end = 0

    def error(self, number, message):
        self.errors.append((number, message))

    def define(self, name, value):
        if name in self.symbols:
            raise AsmError(f"symbol {name!r} redefined")
        if name in REGISTERS:
            raise AsmError(f"{name!r} is a register name")
        self.symbols[name] = value

    def first_pass(self):
        code_at, data_at, section = 0, 0, "text"
        for number, raw in self.lines:
            text = strip_comment(raw).strip()
            try:
                while m := re.match(r"([A-Za-z_]\w*):\s*", text):
                    self.define(m[1], code_at if section == "text" else data_at)
                    text = text[m.end():]
                if not text:
                    continue
                op, _, rest = text.partition(" ")
                op = op.lower()
                args = split_operands(rest)
                if op in (".text", ".data"):
                    section = op[1:]
                elif op == ".equ":
                    if len(args) != 2:
                        raise AsmError(".equ needs a name and a value")
                    self.define(args[0], evaluate(args[1], self.symbols))
                elif op in (".word", ".asciz", ".space"):
                    if section != "data":
                        raise AsmError(f"{op} outside .data")
                    self.statements.append((number, data_at, op, args))
                    data_at += self.size_of(op, args)
                    if data_at > MEMORY_WORDS:
                        raise AsmError("data does not fit in memory")
                elif op in OPCODES:
                    if section != "text":
                        raise AsmError("instruction inside .data")
                    self.statements.append((number, code_at, op, args))
                    code_at += 1
                else:
                    raise AsmError(f"unknown mnemonic {op!r}")
            except AsmError as exc:
                self.error(number, str(exc))
        self.data_end = data_at

    def size_of(self, op, args):
        if op == ".word":
            return len(args)
        if op == ".space":
            size = evaluate(args[0] if args else "", self.symbols)
            if size < 0:
                raise AsmError("negative .space")
            return size
        return len(self.string(args)) + 1

    def string(self, args):
        if len(args) != 1 or len(args[0]) < 2 or args[0][0] != '"' or args[0][-1] != '"':
            raise AsmError(".asciz needs one quoted string")
        return args[0][1:-1].encode().decode("unicode_escape")

    def second_pass(self):
        for number, address, op, args in self.statements:
            try:
                if op == ".word":
                    for offset, arg in enumerate(args):
                        self.memory[address + offset] = evaluate(arg, self.symbols) & 0xFFFF
                elif op == ".asciz":
                    for offset, ch in enumerate(self.string(args)):
                        self.memory[address + offset] = ord(ch)
                elif op != ".space":
                    self.code[address] = (number, op, self.operands(op, args))
            except AsmError as exc:
                self.error(number, str(exc))

    def operands(self, op, args):
        signature = OPCODES[op][1]
        if len(args) != len(signature):
            raise AsmError(f"{op} takes {len(signature)} operand(s), got {len(args)}")
        result = []
        for kind, arg in zip(signature, args):
            lowered = arg.lower()
            if kind in "ds":
                if lowered not in REGISTERS:
                    raise AsmError(f"expected a register, got {arg!r}")
                result.append(("reg", REGISTERS[lowered]))
            elif kind == "v" and lowered in REGISTERS:
                result.append(("reg", REGISTERS[lowered]))
            elif kind == "m":
                m = re.fullmatch(r"\[\s*(r[0-7])?\s*(.*?)\s*\]", arg)
                if not m:
                    raise AsmError(f"expected a memory reference, got {arg!r}")
                base = REGISTERS[m[1]] if m[1] else None
                offset = evaluate(m[2], self.symbols) if m[2] else 0
                result.append(("mem", base, offset))
            else:
                value = evaluate(arg, self.symbols)
                if not -0x8000 <= value <= 0xFFFF:
                    raise AsmError(f"value {value} does not fit in 16 bits")
                result.append(("imm", value))
        return result

    def listing(self):
        for address in sorted(self.code):
            number, op, operands = self.code[address]
            fields = []
            for operand in operands:
                if operand[0] == "reg":
                    fields.append(f"r{operand[1]}")
                elif operand[0] == "imm":
                    fields.append(f"#{operand[1]}")
                else:
                    _, base, offset = operand
                    fields.append(f"[{offset}]" if base is None else f"[r{base}{offset:+d}]")
            print(f"  {address:04x}  {OPCODES[op][0]:02x}  {op:<5}{', '.join(fields)}")


class Machine:
    def __init__(self, code, memory):
        self.code = code
        self.memory = list(memory)
        self.regs = [0] * 8
        self.stack = []
        self.output = []
        self.pc = 0
        self.steps = 0

    def value(self, operand):
        return self.regs[operand[1]] if operand[0] == "reg" else signed(operand[1])

    def address(self, operand):
        _, base, offset = operand
        where = offset + (self.regs[base] if base is not None else 0)
        if not 0 <= where < MEMORY_WORDS:
            raise Trap(f"address {where} out of range")
        return where

    def pop(self):
        if not self.stack:
            raise Trap("stack underflow")
        return self.stack.pop()

    def push(self, value):
        if len(self.stack) >= 256:
            raise Trap("stack overflow")
        self.stack.append(value)

    def step(self):
        if self.pc not in self.code:
            raise Trap(f"no instruction at {self.pc:04x}")
        _, op, args = self.code[self.pc]
        self.pc += 1
        self.steps += 1
        if op in ARITHMETIC:
            left, right = self.regs[args[1][1]], self.value(args[2])
            if right == 0 and op in ("div", "mod"):
                raise Trap("division by zero")
            self.regs[args[0][1]] = signed(ARITHMETIC[op](left, right))
        elif op == "mov":
            self.regs[args[0][1]] = self.value(args[1])
        elif op == "ld":
            self.regs[args[0][1]] = signed(self.memory[self.address(args[1])])
        elif op == "st":
            self.memory[self.address(args[1])] = self.regs[args[0][1]] & 0xFFFF
        elif op == "jmp":
            self.pc = args[0][1]
        elif op in ("jz", "jnz"):
            if (self.regs[args[0][1]] == 0) == (op == "jz"):
                self.pc = args[1][1]
        elif op == "jlt":
            if self.regs[args[0][1]] < self.value(args[1]):
                self.pc = args[2][1]
        elif op == "call":
            self.push(self.pc)
            self.pc = args[0][1]
        elif op == "ret":
            self.pc = self.pop()
        elif op == "push":
            self.push(self.value(args[0]))
        elif op == "pop":
            self.regs[args[0][1]] = self.pop()
        elif op == "out":
            self.output.append(f"{self.value(args[0])}\n")
        elif op == "outc":
            self.output.append(chr(self.value(args[0]) & 0xFF))
        elif op == "outs":
            where = self.value(args[0])
            while 0 <= where < MEMORY_WORDS and self.memory[where]:
                self.output.append(chr(self.memory[where]))
                where += 1
        return op != "halt"

    def run(self):
        try:
            while self.steps < STEP_LIMIT:
                if not self.step():
                    return "halted"
            return "step limit reached"
        except Trap as exc:
            line = self.code.get(self.pc - 1, ("?",))[0]
            return f"trap at line {line}: {exc}"


def sections(text):
    name, lines = None, []
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith(".program"):
            if name is not None:
                yield name, lines
            name, lines = line[len(".program"):].strip() or "unnamed", []
        elif name is not None:
            lines.append((number, line))
        elif strip_comment(line).strip():
            print(f"line {number}: ignored, before the first .program")
    if name is not None:
        yield name, lines


def process(name, lines):
    print(f"== {name} ==")
    asm = Assembler(lines)
    asm.first_pass()
    asm.second_pass()
    if asm.errors:
        for number, message in sorted(asm.errors):
            print(f"  line {number}: {message}")
        print(f"  {len(asm.errors)} error(s), not run")
        return
    asm.listing()
    if asm.data_end:
        print(f"  data: {asm.data_end} word(s)")
    machine = Machine(asm.code, asm.memory)
    status = machine.run()
    for line in "".join(machine.output).splitlines():
        print(f"> {line}")
    live = " ".join(f"r{i}={v}" for i, v in enumerate(machine.regs) if v)
    print(f"  {status} after {machine.steps} steps; {live or 'registers all zero'}")


def main():
    found = False
    for name, lines in sections(sys.stdin.read()):
        found = True
        process(name, lines)
    if not found:
        print("no programs in input")


if __name__ == "__main__":
    main()
