"""Expressions over the signals of a flat circuit, ready to be evaluated."""


class Node:
    def evaluate(self, values):
        return 0

    def sources(self, found):
        """Adds the numbers of the signals that the expression names."""


class Constant(Node):
    def __init__(self, value):
        self.value = value

    def evaluate(self, values):
        return self.value


class Read(Node):
    def __init__(self, index, low, mask):
        self.index = index
        self.low = low
        self.mask = mask

    def evaluate(self, values):
        return (values[self.index] >> self.low) & self.mask

    def sources(self, found):
        found.append(self.index)


class Invert(Node):
    def __init__(self, operand, mask):
        self.operand = operand
        self.mask = mask

    def evaluate(self, values):
        return self.operand.evaluate(values) ^ self.mask

    def sources(self, found):
        self.operand.sources(found)


class Binary(Node):
    def __init__(self, operator, left, right, mask):
        self.operator = operator
        self.left = left
        self.right = right
        self.mask = mask

    def evaluate(self, values):
        a = self.left.evaluate(values)
        b = self.right.evaluate(values)
        operator = self.operator
        if operator == "&":
            return a & b
        if operator == "|":
            return a | b
        if operator == "^":
            return a ^ b
        if operator == "==":
            return 1 if a == b else 0
        if operator == "!=":
            return 1 if a != b else 0
        if operator == "<":
            return 1 if a < b else 0
        if operator == "<=":
            return 1 if a <= b else 0
        if operator == ">":
            return 1 if a > b else 0
        if operator == ">=":
            return 1 if a >= b else 0
        if operator == "+":
            return (a + b) & self.mask
        return (a - b) & self.mask

    def sources(self, found):
        self.left.sources(found)
        self.right.sources(found)


class Choose(Node):
    def __init__(self, condition, first, second):
        self.condition = condition
        self.first = first
        self.second = second

    def evaluate(self, values):
        if self.condition.evaluate(values) == 1:
            return self.first.evaluate(values)
        return self.second.evaluate(values)

    def sources(self, found):
        self.condition.sources(found)
        self.first.sources(found)
        self.second.sources(found)


class Join(Node):
    def __init__(self, items, widths):
        self.items = items
        self.widths = widths

    def evaluate(self, values):
        result = 0
        for i in range(len(self.items)):
            result = (result << self.widths[i]) | self.items[i].evaluate(values)
        return result

    def sources(self, found):
        for item in self.items:
            item.sources(found)
