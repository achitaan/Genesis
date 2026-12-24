"""A tiny Lisp: each top-level form read from stdin is evaluated and shown.

Special forms: define, lambda, if, let (sequential), quote ('x), and, or, begin.
Values are integers, booleans (#t #f), strings, symbols and lists (Python tuples).
"""

import math
import operator
import re
import sys
from functools import reduce
from typing import NamedTuple

TOKEN = re.compile(r"""\s*(?:;[^\n]*|("(?:\\.|[^"\\\n])*")|(['()])|([^\s'();"]+)|(\S))""")
MAX_DEPTH = 150


class Symbol(str):
    __slots__ = ()


class Token(NamedTuple):
    text: str
    line: int


class Closure(NamedTuple):
    params: tuple
    body: tuple
    env: "Env"
    label: str


class Builtin(NamedTuple):
    name: str
    function: object
    min_args: int
    max_args: float


class LispError(Exception):
    pass


class Env(dict):
    """A scope: its own names, with lookups falling back to the outer scope."""

    def __init__(self, names=(), outer=None):
        super().__init__(names)
        self.outer = outer

    def __missing__(self, name):
        if self.outer is None:
            raise LispError(f"undefined name: {name}")
        return self.outer[name]


# --- reading -------------------------------------------------------------

def tokenize(line, number):
    position = 0
    tokens = []
    line = line.rstrip()
    while position < len(line):
        found = TOKEN.match(line, position)
        position = found.end()
        string, punctuation, atom, stray = found.groups()
        if stray:
            raise LispError(f"unexpected character {stray} (unclosed string?)")
        if text := string or punctuation or atom:
            tokens.append(Token(text, number))
    return tokens


def parse_atom(text):
    if text in ("#t", "#f"):
        return text == "#t"
    if text.startswith('"'):
        return re.sub(r"\\(.)", lambda m: {"n": "\n"}.get(m[1], m[1]), text[1:-1])
    if re.fullmatch(r"[+-]?[0-9]+", text):
        return int(text)
    return Symbol(text)


def parse_form(tokens, start):
    """Parse one form; return it with the index just after it.

    The index is None when the tokens end before the form does.
    """
    if start >= len(tokens):
        return None, None
    text = tokens[start].text
    if text == "'":
        quoted, after = parse_form(tokens, start + 1)
        return (Symbol("quote"), quoted), after
    if text == ")":
        raise LispError("unexpected )")
    if text != "(":
        return parse_atom(text), start + 1
    items = []
    position = start + 1
    while position < len(tokens) and tokens[position].text != ")":
        item, position = parse_form(tokens, position)
        if position is None:
            return None, None
        items.append(item)
    if position >= len(tokens):
        return None, None
    return tuple(items), position + 1


def read_forms(lines):
    """Yield (line number, form, error) for each complete form in the input."""
    pending = []
    for number, line in enumerate(lines, start=1):
        try:
            pending += tokenize(line, number)
            while pending:
                form, used = parse_form(pending, 0)
                if used is None:
                    break
                yield pending[0].line, form, None
                pending = pending[used:]
        except LispError as error:
            yield number, None, str(error)
            pending = []
    if pending:
        yield pending[0].line, None, "input ends inside this form"


# --- printing ------------------------------------------------------------

def show(value):
    if value is True:
        return "#t"
    if value is False:
        return "#f"
    if isinstance(value, Symbol):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
    if isinstance(value, Closure):
        return f"<function {value.label}>"
    if isinstance(value, Builtin):
        return f"<builtin {value.name}>"
    if isinstance(value, tuple):
        return "(" + " ".join(map(show, value)) + ")"
    return str(value)


# --- evaluation ----------------------------------------------------------

def check_params(params):
    if not isinstance(params, tuple) or not all(isinstance(p, Symbol) for p in params):
        raise LispError("parameters must be a list of names")
    if len(set(params)) != len(params):
        raise LispError("a parameter name is repeated")
    return params


def eval_define(args, env, depth):
    match args:
        case (Symbol() as name, expression):
            value = evaluate(expression, env, depth)
            if isinstance(value, Closure) and value.label == "lambda":
                value = value._replace(label=str(name))
        case ((Symbol() as name, *params), _, *_):
            value = Closure(check_params(tuple(params)), args[1:], env, str(name))
        case _:
            raise LispError("define needs a name and a value")
    env[name] = value
    return name


def eval_lambda(args, env, depth):
    if len(args) < 2:
        raise LispError("lambda needs parameters and a body")
    return Closure(check_params(args[0]), args[1:], env, "lambda")


def eval_if(args, env, depth):
    if len(args) != 3:
        raise LispError("if needs a condition and two branches")
    condition, then, otherwise = args
    chosen = otherwise if evaluate(condition, env, depth) is False else then
    return evaluate(chosen, env, depth)


def eval_let(args, env, depth):
    if len(args) < 2 or not isinstance(args[0], tuple):
        raise LispError("let needs a list of bindings and a body")
    scope = Env(outer=env)
    for binding in args[0]:
        match binding:
            case (Symbol() as name, expression):
                scope[name] = evaluate(expression, scope, depth)
            case _:
                raise LispError(f"bad let binding: {show(binding)}")
    return eval_body(args[1:], scope, depth)


def eval_quote(args, env, depth):
    if len(args) != 1:
        raise LispError("quote needs one form")
    return args[0]


def eval_and(args, env, depth):
    value = True
    for arg in args:
        value = evaluate(arg, env, depth)
        if value is False:
            break
    return value


def eval_or(args, env, depth):
    value = False
    for arg in args:
        value = evaluate(arg, env, depth)
        if value is not False:
            break
    return value


def eval_body(forms, env, depth):
    value = ()
    for form in forms:
        value = evaluate(form, env, depth)
    return value


SPECIAL_FORMS = {
    "define": eval_define,
    "lambda": eval_lambda,
    "if": eval_if,
    "let": eval_let,
    "quote": eval_quote,
    "and": eval_and,
    "or": eval_or,
    "begin": eval_body,
}


def evaluate(form, env, depth=0):
    if isinstance(form, Symbol):
        return env[form]
    if not isinstance(form, tuple):
        return form
    if not form:
        raise LispError("cannot evaluate ()")
    if depth > MAX_DEPTH:
        raise LispError("recursion is too deep")
    head = form[0]
    if isinstance(head, Symbol) and head in SPECIAL_FORMS:
        return SPECIAL_FORMS[head](form[1:], env, depth + 1)
    function, *args = [evaluate(item, env, depth + 1) for item in form]
    return apply(function, args, depth + 1)


def apply(function, args, depth=0):
    if isinstance(function, Closure):
        if len(args) != len(function.params):
            raise LispError(
                f"{function.label} takes {len(function.params)} arguments, got {len(args)}"
            )
        scope = Env(zip(function.params, args), function.env)
        return eval_body(function.body, scope, depth)
    if isinstance(function, Builtin):
        if not function.min_args <= len(args) <= function.max_args:
            raise LispError(f"wrong number of arguments for {function.name}: {len(args)}")
        if function.name in HIGHER_ORDER:
            return function.function(*args, depth)
        return function.function(*args)
    raise LispError(f"not a function: {show(function)}")


# --- builtins ------------------------------------------------------------

def need_int(value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise LispError(f"expected a number, got {show(value)}")
    return value


def need_list(value):
    if not isinstance(value, tuple) or isinstance(value, (Closure, Builtin)):
        raise LispError(f"expected a list, got {show(value)}")
    return value


def fold_ints(step):
    return lambda *args: reduce(step, map(need_int, args))


def compare(test):
    return lambda a, b: test(need_int(a), need_int(b))


def subtract(first, *rest):
    return need_int(first) - sum(map(need_int, rest)) if rest else -need_int(first)


def nonzero(operation):
    def checked(a, b):
        if need_int(b) == 0:
            raise LispError("division by zero")
        return operation(need_int(a), b)
    return checked


def car(items):
    if not need_list(items):
        raise LispError("car of an empty list")
    return items[0]


def cdr(items):
    if not need_list(items):
        raise LispError("cdr of an empty list")
    return items[1:]


def display(value):
    print(value if isinstance(value, str) else show(value))
    return ()


def map_list(function, items, depth):
    return tuple(apply(function, [item], depth) for item in need_list(items))


def filter_list(function, items, depth):
    return tuple(
        item for item in need_list(items) if apply(function, [item], depth) is not False
    )


def fold_list(function, start, items, depth):
    return reduce(lambda acc, item: apply(function, [acc, item], depth), need_list(items), start)


HIGHER_ORDER = {"map": (map_list, 2), "filter": (filter_list, 2), "fold": (fold_list, 3)}


def global_env():
    table = [
        ("+", fold_ints(operator.add), 1, math.inf),
        ("*", fold_ints(operator.mul), 1, math.inf),
        ("-", subtract, 1, math.inf),
        ("/", nonzero(operator.floordiv), 2, 2),
        ("mod", nonzero(operator.mod), 2, 2),
        ("<", compare(operator.lt), 2, 2),
        (">", compare(operator.gt), 2, 2),
        ("=", lambda a, b: type(a) is type(b) and a == b, 2, 2),
        ("not", lambda value: value is False, 1, 1),
        ("cons", lambda head, tail: (head, *need_list(tail)), 2, 2),
        ("car", car, 1, 1),
        ("cdr", cdr, 1, 1),
        ("null?", lambda value: value == (), 1, 1),
        ("list", lambda *items: items, 0, math.inf),
        ("length", lambda items: len(need_list(items)), 1, 1),
        ("append", lambda *lists: sum(map(need_list, lists), ()), 0, math.inf),
        ("display", display, 1, 1),
    ]
    table += [(name, function, n, n) for name, (function, n) in HIGHER_ORDER.items()]
    return Env({row[0]: Builtin(*row) for row in table})


def main():
    sys.setrecursionlimit(5000)
    sys.set_int_max_str_digits(0)
    env = global_env()
    for number, form, error in read_forms(sys.stdin):
        if error is None:
            try:
                value = evaluate(form, env)
            except LispError as problem:
                error = str(problem)
        if error is not None:
            print(f"line {number}: error: {error}")
        elif value != ():
            print(f"{number}> {show(value)}")


if __name__ == "__main__":
    main()
