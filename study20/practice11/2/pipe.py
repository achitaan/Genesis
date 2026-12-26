"""Five-stage pipelined CPU simulator (IF ID EX MEM WB).

The input holds one or more programs.  A program starts with a line

    .program NAME [forwarding=on|off] [trace=on|off] [limit=N]

followed by assembly text and ends at the next .program or at end of file.
Data words are declared with ".word LABEL V1 V2 ..." and ";" starts a comment.
Branches are resolved in EX and predicted not taken, so a taken branch costs
two squashed instructions.
"""

import operator
import re
import sys
from collections import Counter, OrderedDict
from enum import Enum, auto
from typing import NamedTuple, Optional

REGISTER_COUNT = 16
MEMORY_WORDS = 64
WORD_MASK = 0xFFFFFFFF


class Format(Enum):
    RRR = auto()      # add  r1, r2, r3
    RRI = auto()      # addi r1, r2, 5
    LOAD = auto()     # lw   r1, 4(r2)
    STORE = auto()    # sw   r1, 4(r2)
    BRANCH = auto()   # beq  r1, r2, label
    JUMP = auto()     # j    label
    OUT = auto()      # out  r1
    NONE = auto()     # nop, halt


class AssemblyError(Exception):
    def __init__(self, line_number, message):
        super().__init__(f"line {line_number}: {message}")


class MachineFault(Exception):
    """An instruction did something the hardware does not allow."""


class Instruction(NamedTuple):
    op: str
    format: Format
    rd: Optional[int] = None
    sources: tuple = ()
    imm: int = 0
    text: str = ""


def signed(value):
    value &= WORD_MASK
    return value - (1 << 32) if value >> 31 else value


def divide(a, b):
    if b == 0:
        raise MachineFault("division by zero")
    quotient = abs(a) // abs(b)
    return quotient if (a < 0) == (b < 0) else -quotient


ALU = {
    "add": operator.add, "sub": operator.sub, "mul": operator.mul,
    "div": divide, "and": operator.and_, "or": operator.or_,
    "xor": operator.xor, "slt": lambda a, b: int(a < b),
    "sll": lambda a, b: a << (b & 31), "sra": lambda a, b: a >> (b & 31),
}
CONDITIONS = {
    "beq": operator.eq, "bne": operator.ne, "blt": operator.lt, "bge": operator.ge,
}
FORMATS = (
    dict.fromkeys(ALU, Format.RRR)
    | {name + "i": Format.RRI for name in ALU}
    | dict.fromkeys(CONDITIONS, Format.BRANCH)
    | {"lw": Format.LOAD, "sw": Format.STORE, "j": Format.JUMP,
       "out": Format.OUT, "nop": Format.NONE, "halt": Format.NONE}
)
OPERAND_COUNT = {
    Format.RRR: 3, Format.RRI: 3, Format.LOAD: 2, Format.STORE: 2,
    Format.BRANCH: 3, Format.JUMP: 1, Format.OUT: 1, Format.NONE: 0,
}
ADDRESS = re.compile(r"(?P<offset>-?\w+)?\((?P<base>\w+)\)")
LABEL = re.compile(r"([A-Za-z_]\w*):\s*(.*)")


class Assembler:
    """Two-pass assembler: collect labels first, then encode operands."""

    def __init__(self, lines):
        self.labels = {}
        self.data = []
        self.pending = []
        for number, text in lines:
            self._first_pass(number, text)

    def _define(self, number, label, value):
        if label in self.labels:
            raise AssemblyError(number, f"label {label!r} defined twice")
        self.labels[label] = value

    def _first_pass(self, number, text):
        if text.startswith(".word"):
            _, label, *values = text.split()
            self._define(number, label, len(self.data))
            self.data.extend(self._integer(number, v) for v in values)
            if len(self.data) > MEMORY_WORDS:
                raise AssemblyError(number, "data does not fit in memory")
            return
        if found := LABEL.match(text):
            self._define(number, found[1], len(self.pending))
            text = found[2]
        if text:
            self.pending.append((number, text))

    def assemble(self):
        return [self._encode(number, text) for number, text in self.pending]

    def _encode(self, number, text):
        op, _, rest = text.partition(" ")
        if op not in FORMATS:
            raise AssemblyError(number, f"unknown instruction {op!r}")
        fmt = FORMATS[op]
        args = [a.strip() for a in rest.split(",")] if rest.strip() else []
        if len(args) != OPERAND_COUNT[fmt]:
            raise AssemblyError(
                number, f"{op} takes {OPERAND_COUNT[fmt]} operand(s), got {len(args)}")
        reg = lambda i: self._register(number, args[i])
        rd, sources, imm = None, (), 0
        if fmt is Format.RRR:
            rd, sources = reg(0), (reg(1), reg(2))
        elif fmt is Format.RRI:
            rd, sources, imm = reg(0), (reg(1),), self._value(number, args[2])
        elif fmt in (Format.LOAD, Format.STORE):
            address = ADDRESS.fullmatch(args[1])
            if address is None:
                raise AssemblyError(number, f"bad address {args[1]!r}")
            base = self._register(number, address["base"])
            imm = self._value(number, address["offset"] or "0")
            if fmt is Format.LOAD:
                rd, sources = reg(0), (base,)
            else:
                sources = (base, reg(0))
        elif fmt is Format.BRANCH:
            sources, imm = (reg(0), reg(1)), self._value(number, args[2])
        elif fmt is Format.JUMP:
            imm = self._value(number, args[0])
        elif fmt is Format.OUT:
            sources = (reg(0),)
        return Instruction(op, fmt, rd, sources, imm, " ".join(text.split()))

    @staticmethod
    def _register(number, text):
        if re.fullmatch(r"r\d+", text) and int(text[1:]) < REGISTER_COUNT:
            return int(text[1:])
        raise AssemblyError(number, f"bad register {text!r}")

    @staticmethod
    def _integer(number, text):
        try:
            return int(text, 0)
        except ValueError:
            raise AssemblyError(number, f"bad number {text!r}") from None

    def _value(self, number, text):
        return self.labels[text] if text in self.labels else self._integer(number, text)


class Slot:
    """An instruction in flight, together with its pipeline registers."""

    __slots__ = ("pc", "instr", "operands", "result")

    def __init__(self, pc, instr):
        self.pc = pc
        self.instr = instr
        self.operands = ()
        self.result = None

    @property
    def writes(self):
        return self.instr.rd or None  # r0 is hard-wired to zero


class Pipeline:
    STAGES = ("IF", "ID", "EX", "MEM", "WB")

    def __init__(self, program, data, forwarding=True, limit=500):
        self.program = program
        self.memory = data + [0] * (MEMORY_WORDS - len(data))
        self.registers = [0] * REGISTER_COUNT
        self.forwarding = forwarding
        self.limit = limit
        self.pc = 0
        self.stage = dict.fromkeys(self.STAGES)
        self.stats = Counter()
        self.output = []
        self.trace = []
        self.halting = False

    def run(self):
        # Whatever reached WB has already been committed, so it needs no cycle.
        while not self.halting or any(self.stage[s] for s in self.STAGES[:-1]):
            if self.stats["cycles"] >= self.limit:
                raise MachineFault(f"no halt within {self.limit} cycles")
            self._cycle()

    def _cycle(self):
        """Advance one clock; stages act from the back of the pipe forwards."""
        self.stats["cycles"] += 1
        stage = self.stage
        stage["WB"], stage["MEM"] = stage["MEM"], stage["EX"]
        stage["EX"] = None
        self._write_back(stage["WB"])
        if stage["ID"] and (reason := self._hazard(stage["ID"])):
            self.stats[reason] += 1
        else:
            stage["EX"], stage["ID"], stage["IF"] = stage["ID"], stage["IF"], None
        # EX reads its operands before MEM overwrites the bypass source.
        target = self._execute(stage["EX"])
        self._access_memory(stage["MEM"])
        if stage["IF"] is None:
            self._fetch()
        self._record()
        if target is not None:
            self.stats["squashed"] += sum(stage[s] is not None for s in ("IF", "ID"))
            stage["IF"] = stage["ID"] = None
            self.pc = target
            self.halting = False

    def _fetch(self):
        if self.halting:
            return
        if not 0 <= self.pc < len(self.program):
            # Fault only once older instructions, perhaps branches, have drained.
            if not any(self.stage.values()):
                raise MachineFault(f"fetch outside program at pc={self.pc}")
            return
        instr = self.program[self.pc]
        self.stage["IF"] = Slot(self.pc, instr)
        self.pc += 1
        self.halting = instr.op == "halt"

    def _hazard(self, slot):
        """Name the reason the instruction in ID must wait, if there is one."""
        needed = set(slot.instr.sources) - {0}
        ahead = self.stage["MEM"]
        if ahead and ahead.writes in needed:
            if not self.forwarding:
                return "data stalls"
            if ahead.instr.op == "lw":
                return "load-use stalls"
        return None

    def _read(self, register):
        ahead = self.stage["MEM"]
        if self.forwarding and register and ahead and ahead.writes == register:
            self.stats["forwards"] += 1
            return ahead.result
        return self.registers[register]

    def _execute(self, slot):
        """Compute the result; return the new pc when a branch is taken."""
        if slot is None:
            return None
        instr = slot.instr
        slot.operands = values = tuple(map(self._read, instr.sources))
        if instr.format is Format.RRR:
            slot.result = signed(ALU[instr.op](*values))
        elif instr.format is Format.RRI:
            slot.result = signed(ALU[instr.op.removesuffix("i")](values[0], instr.imm))
        elif instr.format in (Format.LOAD, Format.STORE):
            slot.result = values[0] + instr.imm
        elif instr.format is Format.JUMP:
            return instr.imm
        elif instr.format is Format.BRANCH:
            self.stats["branches"] += 1
            if CONDITIONS[instr.op](*values):
                self.stats["taken"] += 1
                return instr.imm
        return None

    def _access_memory(self, slot):
        if slot is None or slot.instr.format not in (Format.LOAD, Format.STORE):
            return
        address = slot.result
        if not 0 <= address < MEMORY_WORDS:
            raise MachineFault(f"address {address} out of range in '{slot.instr.text}'")
        if slot.instr.format is Format.LOAD:
            slot.result = self.memory[address]
        else:
            self.memory[address] = slot.operands[1]

    def _write_back(self, slot):
        if slot is None:
            return
        self.stats["retired"] += 1
        if slot.writes:
            self.registers[slot.writes] = slot.result
        elif slot.instr.op == "out":
            self.output.append(slot.operands[0])

    def _record(self):
        cells = (f"{s.pc:>4}" if (s := self.stage[name]) else "   ." for name in self.STAGES)
        self.trace.append(f"{self.stats['cycles']:>7} " + " ".join(cells))


def parse_options(words):
    options = {"forwarding": True, "trace": False, "limit": 500}
    for word in words:
        key, _, value = word.partition("=")
        if key == "limit" and value.isdecimal():
            options[key] = int(value)
        elif key in ("forwarding", "trace") and value in ("on", "off"):
            options[key] = value == "on"
        else:
            raise ValueError(f"bad option {word!r}")
    return options


def read_programs(stream):
    """Group source lines by program header, keeping their line numbers."""
    programs = OrderedDict()
    current = None
    for number, raw in enumerate(stream, 1):
        text = raw.split(";", 1)[0].strip()
        if not text:
            continue
        if text.startswith(".program"):
            current = programs.setdefault(number, (text.split()[1:], []))
        elif current is None:
            print(f"line {number}: ignored, no .program yet: {text}")
        else:
            current[1].append((number, text))
    return programs.values()


def report(cpu, trace):
    if trace:
        print("  cycle " + " ".join(f"{name:>4}" for name in cpu.STAGES))
        print("\n".join(cpu.trace))
    print("  output:   ", *(cpu.output or ["(none)"]))
    live = [f"r{i}={v}" for i, v in enumerate(cpu.registers) if v]
    print("  registers:", *(live or ["all zero"]))
    memory = [f"[{i}]={v}" for i, v in enumerate(cpu.memory) if v]
    print("  memory:   ", *(memory or ["all zero"]))
    for name in sorted(cpu.stats):
        print(f"  {name:<16}{cpu.stats[name]:>5}")
    if cpu.stats["retired"]:
        print(f"  {'CPI':<16}{cpu.stats['cycles'] / cpu.stats['retired']:>5.2f}")


def main():
    for header, lines in read_programs(sys.stdin):
        print(f"== {header[0] if header else '(unnamed)'} ==")
        try:
            options = parse_options(header[1:])
            trace = options.pop("trace")
            assembler = Assembler(lines)
            cpu = Pipeline(assembler.assemble(), assembler.data, **options)
        except (AssemblyError, ValueError) as error:
            print(f"  rejected: {error}\n")
            continue
        try:
            cpu.run()
        except MachineFault as fault:
            print(f"  FAULT in cycle {cpu.stats['cycles']}: {fault}")
        report(cpu, trace)
        print()


if __name__ == "__main__":
    main()
