"""Working out the values of all cells."""
from sheetlib import functions
from sheetlib import operators
from sheetlib import values
from sheetlib.cycles import search
from sheetlib.formula import decimal_fraction
from sheetlib.formula import parse_formula


def is_number_text(text):
    if text.startswith("-"):
        text = text[1:]
    pieces = text.split(".")
    if len(pieces) > 2:
        return False
    for piece in pieces:
        if piece == "":
            return False
        for char in piece:
            if char not in "0123456789":
                return False
    return True


def constant(content):
    """The value of a content that is not a formula."""
    if is_number_text(content):
        return values.number_value(decimal_fraction(content))
    if content == "TRUE" or content == "FALSE":
        return values.truth_value(content == "TRUE")
    if content.startswith("'"):
        return values.text_value(content[1:])
    return values.text_value(content)


class Evaluator:
    """The values of the cells of a book. Call `run` before asking for them."""

    def __init__(self, book):
        self.book = book
        self.ordered = sorted(book.cells.keys())
        self.results = {}

    def cells_in(self, area):
        """The cells of the area that are in the file, row by row."""
        cells = self.book.cells
        if area.size() <= len(cells):
            found = []
            for position in range(area.size()):
                cell = area.cell_at(position)
                if cell in cells:
                    found.append(cell)
            return found
        return [cell for cell in self.ordered if area.contains(cell)]

    def value_of(self, cell):
        if cell in self.results:
            return self.results[cell]
        return values.empty_value()

    def run(self):
        formulas = {}
        graph = {}
        for cell in self.ordered:
            content = self.book.cells[cell]
            targets = []
            if content.startswith("="):
                formula = parse_formula(content[1:])
                formulas[cell] = formula
                for area in formula.areas:
                    targets.extend(self.cells_in(area))
            graph[cell] = targets
        found = search(graph)
        for cell in found.circular:
            self.results[cell] = values.error_value("#CYCLE!")
        for cell in found.order:
            if cell in found.circular:
                continue
            if cell in formulas:
                self.results[cell] = self.result_of(formulas[cell])
            else:
                self.results[cell] = constant(self.book.cells[cell])

    def result_of(self, formula):
        if formula.root is None:
            return values.error_value("#SYNTAX!")
        value = self.evaluate(formula.root)
        if value.kind == values.EMPTY:
            return values.number_value(values.ZERO)
        return value

    def evaluate(self, node):
        kind = node.kind
        if kind == "number":
            return values.number_value(node.number)
        if kind == "text":
            return values.text_value(node.text)
        if kind == "truth":
            return values.truth_value(node.number == 1)
        if kind == "ref":
            if node.area.size() != 1:
                return values.error_value("#VALUE!")
            return self.value_of(node.area.cell_at(0))
        if kind == "deadref":
            return values.error_value("#REF!")
        if kind == "negate":
            return self.negate(node)
        if kind == "chain":
            return self.chain(node)
        if kind == "compare":
            return self.comparison(node)
        return functions.call(self, node.text, node.children)

    def negate(self, node):
        value = functions.as_number(self.evaluate(node.children[0]))
        if value.kind == values.ERROR:
            return value
        return values.number_value(value.number * node.number)

    def chain(self, node):
        result = self.evaluate(node.children[0])
        for position in range(len(node.operators)):
            if result.kind == values.ERROR:
                return result
            right = self.evaluate(node.children[position + 1])
            if right.kind == values.ERROR:
                return right
            operator = node.operators[position]
            if operator == "&":
                result = operators.join(result, right)
            else:
                result = operators.arithmetic(operator, result, right)
        return result

    def comparison(self, node):
        left = self.evaluate(node.children[0])
        if left.kind == values.ERROR:
            return left
        right = self.evaluate(node.children[1])
        if right.kind == values.ERROR:
            return right
        return operators.compare(node.text, left, right)


def evaluate_book(book):
    evaluator = Evaluator(book)
    evaluator.run()
    return evaluator
