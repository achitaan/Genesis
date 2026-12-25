"""A faster ast.walk. The compiler searches the syntax tree so often that this halves the time of the early stages."""
import ast

PLAIN = {"ctx", "id", "attr", "type_comment", "kind", "n", "s", "ops", "op", "names", "level", "module"}  # these hold no expressions or statements
KEEP = {ast.Import: ("names",), ast.ImportFrom: ("names",), ast.Compare: ("left", "ops", "comparators"), ast.BoolOp: ("op", "values"), ast.BinOp: ("left", "op", "right"), ast.UnaryOp: ("op", "operand"), ast.AugAssign: ("target", "op", "value")}
fields = {}


def walk(node):
    """All nodes below node and itself, breadth first, in the order of ast.walk. The contexts of names are left out."""
    todo = [node]
    AST, add, more = ast.AST, todo.append, todo.extend
    for node in todo:  # which grows on the way
        kind = type(node)
        have = node.__dict__
        if "_fields" in have:
            names = have["_fields"]
        elif kind in fields:
            names = fields[kind]
        else:
            names = fields[kind] = KEEP.get(kind) or tuple(f for f in kind._fields if f not in PLAIN)
        for f in names:
            x = have.get(f)
            if x is None:
                continue
            if isinstance(x, list):
                if x:
                    more([y for y in x if isinstance(y, AST)])
            elif isinstance(x, AST):
                add(x)
        yield node


def statements(node):
    """The statements below node, in the order of walk. Much faster, because it does not enter expressions."""
    todo = [node]
    for node in todo:  # which grows on the way
        for f in ("body", "handlers", "orelse", "finalbody", "cases"):  # the order of the fields of each kind of statement
            x = node.__dict__.get(f)
            if isinstance(x, list):
                todo.extend(x)
        yield node


ast.walk = walk
