"""The chosen module with all its parts, flattened into numbered signals."""

from model import Module, Op


class Step:
    """One step of compiled postfix code."""

    def __init__(self, kind: str, value: int, mask: int):
        self.kind = kind
        self.value = value
        self.mask = mask
        # For a join: how far to shift each of its parts.
        self.shifts: list[int] = []


class Instance:
    def __init__(self, module: Module):
        self.module = module
        self.signals: dict[str, int] = {}
        self.parts: dict[str, int] = {}


class Netlist:
    def __init__(self):
        self.instances: list[Instance] = []
        self.widths: list[int] = []
        self.values: list[int] = []
        self.codes: list[list[Step]] = []
        self.wires: list[int] = []
        self.registers: list[int] = []

    def add_instance(self, module: Module) -> int:
        instance = Instance(module)
        for signal in module.signals:
            instance.signals[signal.name] = len(self.widths)
            self.widths.append(signal.width)
            self.values.append(signal.start)
            self.codes.append([])
        self.instances.append(instance)
        return len(self.instances) - 1

    def find(self, path: list[str]) -> int:
        """The number of the signal named by labels and a name, or -1."""
        instance = self.instances[0]
        for label in path[:-1]:
            if label not in instance.parts:
                return -1
            instance = self.instances[instance.parts[label]]
        return instance.signals.get(path[-1], -1)

    def compile(self, code: list[Op], instance: Instance) -> list[Step]:
        steps: list[Step] = []
        # The widths of the values that would be on the stack.
        widths: list[int] = []
        for op in code:
            if op.kind == "signal":
                scope = instance
                if op.label != "":
                    scope = self.instances[instance.parts[op.label]]
                index = scope.signals[op.name]
                steps.append(Step("signal", index, 0))
                if op.high < 0:
                    widths.append(self.widths[index])
                else:
                    width = op.high - op.low + 1
                    steps.append(Step("bits", op.low, (1 << width) - 1))
                    widths.append(width)
            elif op.kind == "const":
                steps.append(Step("const", op.value, 0))
                widths.append(op.width)
            elif op.kind == "cat":
                parts = widths[len(widths) - op.count:]
                del widths[len(widths) - op.count:]
                # The last part is lowest.
                total = 0
                positions = [0] * len(parts)
                for i in range(len(parts) - 1, -1, -1):
                    positions[i] = total
                    total += parts[i]
                join = Step("cat", 0, 0)
                join.shifts = positions
                steps.append(join)
                widths.append(total)
            elif op.kind == "~":
                steps.append(Step("~", 0, (1 << widths[-1]) - 1))
            elif op.kind == "?":
                widths.pop()
                right = widths.pop()
                widths.pop()
                widths.append(right)
                steps.append(Step("?", 0, 0))
            else:
                widths.pop()
                width = widths.pop()
                steps.append(Step(op.kind, 0, (1 << width) - 1))
                if op.kind in ["==", "!=", "<", "<=", ">", ">="]:
                    widths.append(1)
                else:
                    widths.append(width)
        return steps

    def evaluate(self, steps: list[Step]) -> int:
        values = self.values
        stack: list[int] = []
        for step in steps:
            kind = step.kind
            if kind == "signal":
                stack.append(values[step.value])
            elif kind == "const":
                stack.append(step.value)
            elif kind == "bits":
                stack[-1] = (stack[-1] >> step.value) & step.mask
            elif kind == "~":
                stack[-1] = stack[-1] ^ step.mask
            elif kind == "cat":
                joined = 0
                for i in range(len(step.shifts) - 1, -1, -1):
                    joined |= stack.pop() << step.shifts[i]
                stack.append(joined)
            elif kind == "?":
                otherwise = stack.pop()
                chosen = stack.pop()
                if stack[-1] == 1:
                    stack[-1] = chosen
                else:
                    stack[-1] = otherwise
            else:
                right = stack.pop()
                left = stack[-1]
                if kind == "&":
                    result = left & right
                elif kind == "|":
                    result = left | right
                elif kind == "^":
                    result = left ^ right
                elif kind == "+":
                    result = (left + right) & step.mask
                elif kind == "-":
                    result = (left - right) & step.mask
                elif kind == "==":
                    result = 1 if left == right else 0
                elif kind == "!=":
                    result = 1 if left != right else 0
                elif kind == "<":
                    result = 1 if left < right else 0
                elif kind == "<=":
                    result = 1 if left <= right else 0
                elif kind == ">":
                    result = 1 if left > right else 0
                else:
                    result = 1 if left >= right else 0
                stack[-1] = result
        return stack[0]

    def settle(self) -> None:
        """Gives every output, wire and part input its present value."""
        for index in self.wires:
            self.values[index] = self.evaluate(self.codes[index])

    def clock(self) -> None:
        following = [self.evaluate(self.codes[i]) for i in self.registers]
        for i in range(len(self.registers)):
            self.values[self.registers[i]] = following[i]


def build_netlist(top: Module, modules: dict[str, Module]) -> Netlist:
    """Lays out every part, then compiles the expressions and orders them."""
    net = Netlist()
    net.add_instance(top)
    position = 0
    while position < len(net.instances):
        instance = net.instances[position]
        for part in instance.module.parts:
            instance.parts[part.label] = net.add_instance(modules[part.module_name])
        position += 1
    needs: dict[int, list[int]] = {}
    for instance in net.instances:
        for signal in instance.module.signals:
            index = instance.signals[signal.name]
            if signal.kind != "input":
                net.codes[index] = net.compile(signal.code, instance)
            if signal.kind == "output" or signal.kind == "wire":
                needs[index] = []
            if signal.kind == "reg":
                net.registers.append(index)
        for part in instance.module.parts:
            child = net.instances[instance.parts[part.label]]
            for argument in part.arguments:
                index = child.signals[argument.name]
                net.codes[index] = net.compile(argument.code, instance)
                needs[index] = []
    order_wires(net, needs)
    return net


def order_wires(net: Netlist, needs: dict[int, list[int]]) -> None:
    """Puts each computed signal after the computed signals it reads."""
    users: dict[int, list[int]] = {}
    for index in needs:
        users[index] = []
    for index in needs:
        for step in net.codes[index]:
            if step.kind == "signal" and step.value in needs:
                needs[index].append(step.value)
                users[step.value].append(index)
    waiting: dict[int, int] = {}
    for index in needs:
        waiting[index] = len(needs[index])
        if waiting[index] == 0:
            net.wires.append(index)
    position = 0
    while position < len(net.wires):
        for user in users[net.wires[position]]:
            waiting[user] -= 1
            if waiting[user] == 0:
                net.wires.append(user)
        position += 1
