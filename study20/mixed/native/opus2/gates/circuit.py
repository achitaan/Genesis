"""A module with all its parts, flattened into cells and simple operations on them."""
from model import (CHOOSE, CONCAT, CONSTANT, INPUT, INVERT, REG, SIGNAL, SLICE, Design, Expr,
                   Module, signals_in)
from structure import dependency_order

COPY = 0
SELECT = 1       # (a >> amount) & mask
JOIN = 2         # (a << amount) | b
FLIP = 3         # a ^ mask
CHOICE = 4       # c ? a : b
ADD = 5
SUBTRACT = 6
AND = 7
XOR = 8
OR = 9
EQUAL = 10
NOT_EQUAL = 11
LESS = 12
LESS_EQUAL = 13

OPERATORS = {"+": ADD, "-": SUBTRACT, "&": AND, "^": XOR, "|": OR, "==": EQUAL, "!=": NOT_EQUAL,
             "<": LESS, "<=": LESS_EQUAL, ">": LESS, ">=": LESS_EQUAL}


class Operation:
    """Computes the cell `target` from the cells a, b and c."""

    def __init__(self, code: int, target: int, a: int, b: int, c: int) -> None:
        self.code = code
        self.target = target
        self.a = a
        self.b = b
        self.c = c
        self.amount = 0
        self.mask = 0


class Driver:
    """An expression that gives a cell its value; `prefix` is the path of its module."""

    def __init__(self, cell: int, expr: Expr, prefix: str) -> None:
        self.cell = cell
        self.expr = expr
        self.prefix = prefix


class Circuit:
    def __init__(self, design: Design, top: Module) -> None:
        self.design = design
        self.top = top
        self.cells: dict[str, int] = {}  # the cell of each signal, by its path
        self.widths: list[int] = []  # of the signals
        self.values: list[int] = []
        self.registers: list[Driver] = []
        self.drivers: list[Driver] = []
        self.settle_steps: list[Operation] = []
        self.clock_steps: list[Operation] = []
        self.next_cells: list[int] = []  # the new values of the registers
        self.settled = False
        self.add_module(top, "")
        self.compile()

    # ------------------------------------------------------------- building

    def add_module(self, module: Module, prefix: str) -> None:
        for signal in module.signals:
            cell = len(self.values)
            self.cells[prefix + signal.name] = cell
            self.widths.append(signal.width)
            self.values.append(signal.start)
            if signal.kind == REG:
                self.registers.append(Driver(cell, signal.expr, prefix))
            elif signal.kind != INPUT:
                self.drivers.append(Driver(cell, signal.expr, prefix))
        for part in module.parts:
            inner = prefix + part.label + "."
            self.add_module(self.design.by_name[part.module], inner)
            for connection in part.connections:
                cell = self.cells[inner + connection.name]
                self.drivers.append(Driver(cell, connection.expr, prefix))

    def compile(self) -> None:
        needs: list[list[int]] = [[] for _ in self.values]
        driver_of = [-1] * len(self.values)
        for i in range(len(self.drivers)):
            driver = self.drivers[i]
            driver_of[driver.cell] = i
            for name in signals_in(driver.expr):
                needs[driver.cell].append(self.cells[driver.prefix + name])
        for cell in dependency_order(needs):
            if driver_of[cell] >= 0:
                driver = self.drivers[driver_of[cell]]
                self.translate(driver.expr, driver.prefix, cell, self.settle_steps)
        for register in self.registers:
            cell = self.new_cell(0)
            self.next_cells.append(cell)
            self.translate(register.expr, register.prefix, cell, self.clock_steps)

    def new_cell(self, value: int) -> int:
        self.values.append(value)
        return len(self.values) - 1

    def operand(self, expr: Expr, prefix: str, steps: list[Operation]) -> int:
        """The cell that has the value of an expression after the steps."""
        if expr.kind == SIGNAL:
            return self.cells[prefix + signals_in(expr)[0]]
        if expr.kind == CONSTANT:
            return self.new_cell(expr.value)
        cell = self.new_cell(0)
        self.translate(expr, prefix, cell, steps)
        return cell

    def translate(self, expr: Expr, prefix: str, target: int, steps: list[Operation]) -> None:
        """Add the steps that put the value of an expression into the cell `target`."""
        if expr.kind == SIGNAL or expr.kind == CONSTANT:
            steps.append(Operation(COPY, target, self.operand(expr, prefix, steps), 0, 0))
            return
        cells = [self.operand(part, prefix, steps) for part in expr.parts]
        mask = (1 << expr.width) - 1
        if expr.kind == SLICE:
            step = Operation(SELECT, target, cells[0], 0, 0)
            step.amount = expr.low
        elif expr.kind == INVERT:
            step = Operation(FLIP, target, cells[0], 0, 0)
        elif expr.kind == CHOOSE:
            step = Operation(CHOICE, target, cells[1], cells[2], cells[0])
        elif expr.kind == CONCAT:
            joined = cells[0]
            for i in range(1, len(cells)):
                step = Operation(JOIN, self.new_cell(0), joined, cells[i], 0)
                step.amount = expr.parts[i].width
                steps.append(step)
                joined = step.target
            step = Operation(COPY, target, joined, 0, 0)
        elif expr.kind == ">" or expr.kind == ">=":
            step = Operation(OPERATORS[expr.kind], target, cells[1], cells[0], 0)
        else:
            step = Operation(OPERATORS[expr.kind], target, cells[0], cells[1], 0)
        step.mask = mask
        steps.append(step)

    # -------------------------------------------------------------- running

    def set_value(self, cell: int, value: int) -> None:
        if self.values[cell] != value:
            self.values[cell] = value
            self.settled = False

    def settle(self) -> None:
        """Bring everything up to date with the present inputs and registers."""
        if not self.settled:
            execute(self.settle_steps, self.values)
            self.settled = True

    def clock(self) -> None:
        """Let all registers take their new values at the same moment."""
        self.settle()
        execute(self.clock_steps, self.values)
        for i in range(len(self.registers)):
            self.set_value(self.registers[i].cell, self.values[self.next_cells[i]])


def execute(steps: list[Operation], values: list[int]) -> None:
    for step in steps:
        code = step.code
        a = values[step.a]
        b = values[step.b]
        if code == COPY:
            result = a
        elif code == SELECT:
            result = (a >> step.amount) & step.mask
        elif code == JOIN:
            result = (a << step.amount) | b
        elif code == FLIP:
            result = a ^ step.mask
        elif code == CHOICE:
            result = a if values[step.c] == 1 else b
        elif code == ADD:
            result = (a + b) & step.mask
        elif code == SUBTRACT:
            result = (a - b) & step.mask
        elif code == AND:
            result = a & b
        elif code == XOR:
            result = a ^ b
        elif code == OR:
            result = a | b
        elif code == EQUAL:
            result = 1 if a == b else 0
        elif code == NOT_EQUAL:
            result = 1 if a != b else 0
        elif code == LESS:
            result = 1 if a < b else 0
        else:
            result = 1 if a <= b else 0
        values[step.target] = result
