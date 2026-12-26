"""Assembler and virtual machine for a tiny stack computer.

    program NAME        begin a program; instructions follow, one per line
    end                 assemble and store it
    run NAME [N...]     execute with N... on the stack, last one on top
    trace NAME [N...]   the same, printing every step
    list NAME           disassemble
    limit N             maximum number of steps per run

Inside a program, 'label:' marks a position and ';' starts a comment.
"""

import inspect
import sys
from collections.abc import Callable
from dataclasses import dataclass, field


class AssemblyError(Exception):
    pass


class MachineFault(Exception):
    pass


@dataclass(frozen=True)
class Opcode:
    name: str
    pops: int
    operand: str | None  # None, "number", "label" or "slot"
    action: Callable


@dataclass(frozen=True)
class Instruction:
    opcode: Opcode
    operand: int | None = None

    def __str__(self):
        name = self.opcode.name
        return name if self.operand is None else f"{name} {self.operand}"


@dataclass
class Program:
    name: str
    code: list[Instruction]
    labels: dict[str, int]


@dataclass
class Machine:
    program: Program
    stack: list[int]
    memory: dict[int, int] = field(default_factory=dict)
    calls: list[int] = field(default_factory=list)
    output: list[str] = field(default_factory=list)
    counter: int = 0
    steps: int = 0
    halted: bool = False


OPCODES: dict[str, Opcode] = {}


def opcode(name: str, operand: str | None = None):
    """Register a function as an instruction.

    The function receives the machine, then the operand if the instruction
    has one, then the values popped from the stack (deepest first). Whatever
    it returns is pushed: nothing, one number, or a tuple of numbers.
    """

    def register(action):
        parameters = len(inspect.signature(action).parameters)
        pops = parameters - 1 - (operand is not None)
        OPCODES[name] = Opcode(name, pops, operand, action)
        return action

    return register


@opcode("push", "number")
def push(vm, number):
    return number


@opcode("pop")
def pop(vm, a):
    return None


@opcode("dup")
def dup(vm, a):
    return a, a


@opcode("swap")
def swap(vm, a, b):
    return b, a


@opcode("over")
def over(vm, a, b):
    return a, b, a


@opcode("add")
def add(vm, a, b):
    return a + b


@opcode("sub")
def sub(vm, a, b):
    return a - b


@opcode("mul")
def mul(vm, a, b):
    if a.bit_length() + b.bit_length() > 4096:
        raise MachineFault("number too large")
    return a * b


@opcode("div")
def div(vm, a, b):
    if b == 0:
        raise MachineFault("division by zero")
    return a // b


@opcode("mod")
def mod(vm, a, b):
    if b == 0:
        raise MachineFault("division by zero")
    return a % b


@opcode("eq")
def eq(vm, a, b):
    return int(a == b)


@opcode("lt")
def lt(vm, a, b):
    return int(a < b)


@opcode("not")
def logical_not(vm, a):
    return int(not a)


@opcode("load", "slot")
def load(vm, slot):
    if slot not in vm.memory:
        raise MachineFault(f"slot {slot} was never stored")
    return vm.memory[slot]


@opcode("store", "slot")
def store(vm, slot, a):
    vm.memory[slot] = a


@opcode("jump", "label")
def jump(vm, target):
    vm.counter = target


@opcode("jz", "label")
def jump_if_zero(vm, target, a):
    if a == 0:
        vm.counter = target


@opcode("call", "label")
def call(vm, target):
    if len(vm.calls) >= 200:
        raise MachineFault("call stack overflow")
    vm.calls.append(vm.counter)
    vm.counter = target


@opcode("ret")
def ret(vm):
    if not vm.calls:
        raise MachineFault("return without a call")
    vm.counter = vm.calls.pop()


@opcode("print")
def print_number(vm, a):
    vm.output.append(str(a))


@opcode("emit")
def emit(vm, a):
    if not 32 <= a < 127:
        raise MachineFault(f"{a} is not a printable character")
    vm.output.append(chr(a))


@opcode("halt")
def halt(vm):
    vm.halted = True


# --- assembler ---------------------------------------------------------------


def assemble(name: str, source: list[tuple[int, str]]) -> Program:
    """Two passes: collect labels and split lines, then resolve operands."""
    labels: dict[str, int] = {}
    parsed: list[tuple[int, list[str]]] = []
    for number, text in source:
        text = text.partition(";")[0].strip()
        if ":" in text:
            label, _, text = text.partition(":")
            if not label.isidentifier():
                raise AssemblyError(f"line {number}: bad label '{label}'")
            if label in labels:
                raise AssemblyError(f"line {number}: label '{label}' is defined twice")
            labels[label] = len(parsed)
        if words := text.split():
            parsed.append((number, words))
    if not parsed:
        raise AssemblyError(f"program {name} is empty")
    code = []
    for number, words in parsed:
        try:
            code.append(encode(words, labels))
        except AssemblyError as error:
            raise AssemblyError(f"line {number}: {error}") from None
    return Program(name, code, labels)


def encode(words: list[str], labels: dict[str, int]) -> Instruction:
    mnemonic, *operands = words
    op = OPCODES.get(mnemonic)
    if op is None:
        raise AssemblyError(f"unknown instruction '{mnemonic}'")
    if len(operands) != (op.operand is not None):
        needed = f"one {op.operand}" if op.operand else "no operand"
        raise AssemblyError(f"'{mnemonic}' takes {needed}")
    if op.operand is None:
        return Instruction(op)
    text = operands[0]
    if op.operand == "label":
        if text not in labels:
            raise AssemblyError(f"label '{text}' is not defined")
        return Instruction(op, labels[text])
    value = parse_int(text, AssemblyError)
    if op.operand == "slot" and not 0 <= value < 100:
        raise AssemblyError(f"slot {value} is outside 0-99")
    return Instruction(op, value)


def parse_int(text: str, error: type[Exception]) -> int:
    try:
        return int(text)
    except ValueError:
        raise error(f"'{text}' is not a number") from None


# --- execution ---------------------------------------------------------------


def step(vm: Machine) -> None:
    instruction = vm.program.code[vm.counter]
    op = instruction.opcode
    if len(vm.stack) < op.pops:
        raise MachineFault(f"'{op.name}' needs {op.pops} values, stack has {len(vm.stack)}")
    split = len(vm.stack) - op.pops
    arguments = vm.stack[split:]
    del vm.stack[split:]
    if instruction.operand is not None:
        arguments.insert(0, instruction.operand)
    vm.counter += 1
    vm.steps += 1
    result = op.action(vm, *arguments)
    if isinstance(result, tuple):
        vm.stack.extend(result)
    elif result is not None:
        vm.stack.append(result)


def execute(program: Program, arguments: list[int], limit: int, trace: bool) -> None:
    vm = Machine(program, list(arguments))
    address = 0
    try:
        while not vm.halted and vm.counter < len(program.code):
            address = vm.counter
            if vm.steps >= limit:
                raise MachineFault(f"stopped after {limit} steps")
            step(vm)
            if trace:
                print(f"  {address:>3}  {program.code[address]!s:<10} {vm.stack}")
    except MachineFault as fault:
        print(f"{program.name}: fault at {describe_address(program, address)}: {fault}")
    if vm.output:
        print(f"{program.name} printed: {' '.join(vm.output)}")
    print(f"{program.name}: {vm.steps} steps, stack {vm.stack}")


def describe_address(program: Program, address: int) -> str:
    """Give an address together with its offset from the closest label before it."""
    before = [(at, label) for label, at in program.labels.items() if at <= address]
    if not before:
        return str(address)
    at, label = max(before)
    return f"{address} ({label}+{address - at})"


def disassemble(program: Program) -> None:
    names = {at: label for label, at in program.labels.items()}
    for address, instruction in enumerate(program.code):
        label = f"{names[address]}:" if address in names else ""
        text = str(instruction)
        if instruction.opcode.operand == "label":
            text = f"{instruction.opcode.name} {names[instruction.operand]}"
        print(f"  {address:>3}  {label:<8} {text}")


def main() -> None:
    programs: dict[str, Program] = {}
    limit = 10_000
    lines = enumerate(sys.stdin, 1)
    for number, line in lines:
        words = line.partition(";")[0].split()
        if not words:
            continue
        try:
            match words:
                case ["program", name]:
                    source = []
                    for inner in lines:
                        if inner[1].strip() == "end":
                            break
                        source.append(inner)
                    else:
                        raise AssemblyError(f"line {number}: program {name} has no end")
                    programs[name] = assemble(name, source)
                    print(f"{name}: {len(programs[name].code)} instructions")
                case ["limit", count]:
                    limit = max(1, parse_int(count, AssemblyError))
                    print(f"limit is {limit} steps")
                case ["run" | "trace" | "list", name, *_] if name not in programs:
                    print(f"line {number}: no program named '{name}'")
                case ["list", name]:
                    disassemble(programs[name])
                case ["run" | "trace" as mode, name, *numbers]:
                    arguments = [parse_int(n, AssemblyError) for n in numbers]
                    execute(programs[name], arguments, limit, mode == "trace")
                case _:
                    print(f"line {number}: cannot understand '{' '.join(words)}'")
        except AssemblyError as error:
            message = str(error)
            print(message if message.startswith("line ") else f"line {number}: {message}")


if __name__ == "__main__":
    main()
