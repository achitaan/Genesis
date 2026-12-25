"""The chosen module unfolded with all its parts into one list of simple steps.

Every signal of every part, every constant and every value in between has a slot, a place in
the list of values. A step computes one slot from others.
"""
from design import (CHOOSE, CONST, INPUT, JOIN, NOT, REG, SIGNAL, SLICE, Module, Op)

COPY = 0        # first
INVERT = 1      # first, with the mask of its width in extra
ADD = 2         # first + second, mask in extra
SUBTRACT = 3
AND = 4
XOR = 5
OR = 6
EQUAL = 7
UNEQUAL = 8
LESS = 9
AT_MOST = 10
SELECT = 11     # if the slot extra is 1 first, otherwise second
CUT = 12        # first shifted right by second (a number), mask in extra
CONNECT = 13    # first shifted left by extra, joined with second


def mask(width: int) -> int:
    return (1 << width) - 1


class Step:
    def __init__(self, action: int, target: int, first: int, second: int, extra: int) -> None:
        self.action = action
        self.target = target
        self.first = first
        self.second = second
        self.extra = extra


class Assignment:
    """All steps that give one signal its value, and the signals they read."""

    def __init__(self, target: int) -> None:
        self.target = target
        self.steps: list[Step] = []
        self.reads: list[int] = []


class Place:
    """Where to find a signal."""

    def __init__(self, slot: int, width: int) -> None:
        self.slot = slot
        self.width = width


class Circuit:
    def __init__(self, top: Module, by_name: dict[str, Module]) -> None:
        self.by_name = by_name
        self.values: list[int] = []
        self.places: dict[str, Place] = {}  # by path, such as u1.u2.t
        self.constants: dict[int, int] = {}
        self.assignments: list[Assignment] = []
        self.registers: list[int] = []
        self.next_values: list[int] = []    # the slot of what each register takes next
        self.steps: list[Step] = []
        self.unfold(top, "")
        self.order_steps()

    def new_slot(self, value: int) -> int:
        self.values.append(value)
        return len(self.values) - 1

    def constant(self, value: int) -> int:
        if value not in self.constants:
            self.constants[value] = self.new_slot(value)
        return self.constants[value]

    def unfold(self, module: Module, prefix: str) -> None:
        for signal in module.signals:
            slot = self.new_slot(signal.start)
            self.places[prefix + signal.name] = Place(slot, signal.width)
        for part in module.parts:
            self.unfold(self.by_name[part.module_name], prefix + part.label + ".")
        for signal in module.signals:
            if signal.kind == INPUT:
                continue
            slot = self.places[prefix + signal.name].slot
            if signal.kind == REG:
                self.registers.append(slot)
                slot = self.new_slot(0)
                self.next_values.append(slot)
            self.assign(slot, signal.expr, prefix)
        for part in module.parts:
            for connection in part.connections:
                path = prefix + part.label + "." + connection.name
                self.assign(self.places[path].slot, connection.expr, prefix)

    def assign(self, target: int, expr: list[Op], prefix: str) -> None:
        assignment = Assignment(target)
        steps = assignment.steps
        slots: list[int] = []
        widths: list[int] = []
        for op in expr:
            kind = op.kind
            if kind == SIGNAL:
                path = prefix + op.name
                if op.label != "":
                    path = prefix + op.label + "." + op.name
                place = self.places[path]
                assignment.reads.append(place.slot)
                slots.append(place.slot)
                widths.append(place.width)
                continue
            if kind == CONST:
                slots.append(self.constant(op.first))
                widths.append(op.second)
                continue
            result = self.new_slot(0)
            right = slots.pop()
            width = widths.pop()
            if kind == NOT:
                steps.append(Step(INVERT, result, right, 0, mask(width)))
            elif kind == SLICE:
                width = op.first - op.second + 1
                steps.append(Step(CUT, result, right, op.second, mask(width)))
            else:
                left = slots.pop()
                left_width = widths.pop()
                if kind == JOIN:
                    steps.append(Step(CONNECT, result, left, right, width))
                    width += left_width
                elif kind == CHOOSE:
                    condition = slots.pop()
                    widths.pop()
                    steps.append(Step(SELECT, result, left, right, condition))
                elif kind == "+":
                    steps.append(Step(ADD, result, left, right, mask(width)))
                elif kind == "-":
                    steps.append(Step(SUBTRACT, result, left, right, mask(width)))
                elif kind == "&":
                    steps.append(Step(AND, result, left, right, 0))
                elif kind == "^":
                    steps.append(Step(XOR, result, left, right, 0))
                elif kind == "|":
                    steps.append(Step(OR, result, left, right, 0))
                else:
                    steps.append(comparison(kind, result, left, right))
                    width = 1
            slots.append(result)
            widths.append(width)
        if len(steps) > 0:
            steps[len(steps) - 1].target = target
        else:
            steps.append(Step(COPY, target, slots[0], 0, 0))
        self.assignments.append(assignment)

    def order_steps(self) -> None:
        """Puts every assignment after those that it reads from; there are no loops."""
        index_of: dict[int, int] = {}
        for index, assignment in enumerate(self.assignments):
            index_of[assignment.target] = index
        waits_for = [0 for _ in self.assignments]
        readers: list[list[int]] = [[] for _ in self.assignments]
        for index, assignment in enumerate(self.assignments):
            for slot in assignment.reads:
                if slot in index_of:
                    waits_for[index] += 1
                    readers[index_of[slot]].append(index)
        ready = [i for i in range(len(waits_for)) if waits_for[i] == 0]
        while len(ready) > 0:
            index = ready.pop()
            for step in self.assignments[index].steps:
                self.steps.append(step)
            for reader in readers[index]:
                waits_for[reader] -= 1
                if waits_for[reader] == 0:
                    ready.append(reader)

    def settle(self) -> None:
        """Gives every signal the value that follows from the inputs and registers."""
        values = self.values
        for step in self.steps:
            action = step.action
            first = values[step.first]
            if action == COPY:
                values[step.target] = first
                continue
            if action == INVERT:
                values[step.target] = first ^ step.extra
                continue
            if action == CUT:
                values[step.target] = (first >> step.second) & step.extra
                continue
            second = values[step.second]
            result = 0
            if action == SELECT:
                result = first if values[step.extra] == 1 else second
            elif action == AND:
                result = first & second
            elif action == XOR:
                result = first ^ second
            elif action == OR:
                result = first | second
            elif action == ADD:
                result = (first + second) & step.extra
            elif action == SUBTRACT:
                result = (first - second) & step.extra
            elif action == CONNECT:
                result = (first << step.extra) | second
            elif action == EQUAL:
                result = 1 if first == second else 0
            elif action == UNEQUAL:
                result = 1 if first != second else 0
            elif action == LESS:
                result = 1 if first < second else 0
            else:
                result = 1 if first <= second else 0
            values[step.target] = result

    def clock(self) -> bool:
        """All registers take their new values; tells if any of them changed."""
        values = self.values
        news = [values[slot] for slot in self.next_values]
        changed = False
        for index, slot in enumerate(self.registers):
            if values[slot] != news[index]:
                values[slot] = news[index]
                changed = True
        return changed


def comparison(kind: str, result: int, left: int, right: int) -> Step:
    if kind == "==":
        return Step(EQUAL, result, left, right, 0)
    if kind == "!=":
        return Step(UNEQUAL, result, left, right, 0)
    if kind == "<":
        return Step(LESS, result, left, right, 0)
    if kind == "<=":
        return Step(AT_MOST, result, left, right, 0)
    if kind == ">":
        return Step(LESS, result, right, left, 0)
    return Step(AT_MOST, result, right, left, 0)
