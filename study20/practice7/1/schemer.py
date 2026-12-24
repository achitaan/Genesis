"""A small Scheme: reads a program from standard input and prints the value of
every top-level expression that is not a definition.

Tail calls run in constant space.  An error in one top-level form is reported
and evaluation carries on with the next form.
"""

import functools
import operator
import sys
from fractions import Fraction


class SchemeError(Exception):
    pass


class Symbol(str):
    """Interned identifier; strings in the program are plain str objects."""

    table = {}

    def __new__(cls, name):
        if name not in cls.table:
            cls.table[name] = super().__new__(cls, name)
        return cls.table[name]


class Pair:
    __slots__ = ("car", "cdr")

    def __init__(self, car, cdr):
        self.car = car
        self.cdr = cdr


class Nil:
    def __repr__(self):
        return "()"


NIL = Nil()
UNSPECIFIED = object()
QUOTES = {"'": Symbol("quote"), "`": Symbol("quasiquote"), ",": Symbol("unquote")}


def to_list(items, tail=NIL):
    for item in reversed(items):
        tail = Pair(item, tail)
    return tail


def from_list(value, what="form"):
    items = []
    while isinstance(value, Pair):
        items.append(value.car)
        value = value.cdr
    if value is not NIL:
        raise SchemeError(f"improper list in {what}")
    return items


# ---------------------------------------------------------------- reader

def tokenize(text):
    """Yield (token, line) pairs; string tokens keep their opening quote."""
    pos, line = 0, 1
    while pos < len(text):
        ch = text[pos]
        if ch == "\n":
            line += 1
            pos += 1
        elif ch.isspace():
            pos += 1
        elif ch == ";":
            while pos < len(text) and text[pos] != "\n":
                pos += 1
        elif ch in "()'`,":
            yield ch, line
            pos += 1
        elif ch == '"':
            start, chars = line, ['"']
            pos += 1
            while pos < len(text) and text[pos] != '"':
                if text[pos] == "\\" and pos + 1 < len(text):
                    pos += 1
                    chars.append({"n": "\n", "t": "\t"}.get(text[pos], text[pos]))
                else:
                    chars.append(text[pos])
                line += text[pos] == "\n"
                pos += 1
            if pos >= len(text):
                raise SchemeError(f"line {start}: unterminated string")
            pos += 1
            yield "".join(chars), start
        else:
            start = pos
            while pos < len(text) and not text[pos].isspace() and text[pos] not in "()'`,;\"":
                pos += 1
            yield text[start:pos], line


def atom(token):
    if token[0] == '"':
        return token[1:]
    if token in ("#t", "#f"):
        return token == "#t"
    try:
        return int(token)
    except ValueError:
        pass
    if token[-1].isdigit() and "/" in token:
        try:
            return simplify(Fraction(token))
        except (ValueError, ZeroDivisionError):
            raise SchemeError(f"bad number {token}") from None
    return Symbol(token)


def read_forms(text):
    """Yield each complete top-level datum."""
    stack = []          # each entry: [items, dotted-tail marker, line, prefix]
    for token, line in tokenize(text):
        if token == "(":
            stack.append(([], line, None))
            continue
        if token in QUOTES:
            stack.append(([], line, QUOTES[token]))
            continue
        if token == ")":
            if not stack or stack[-1][2] is not None:
                yield SchemeError(f"line {line}: unexpected )")
                stack.clear()
                continue
            datum = close_list(stack.pop()[0])
        else:
            datum = atom(token)
        while stack and stack[-1][2] is not None:
            datum = to_list([stack.pop()[2], datum])
        if stack:
            stack[-1][0].append(datum)
        else:
            yield datum
    if stack:
        yield SchemeError(f"line {stack[0][1]}: form is never closed")


def close_list(items):
    if len(items) >= 3 and items[-2] is Symbol("."):
        return to_list(items[:-2], items[-1])
    return to_list(items)


# ---------------------------------------------------------------- printer

def show(value, quoted=True):
    if value is True or value is False:
        return "#t" if value else "#f"
    if isinstance(value, Symbol):
        return str(value)
    if isinstance(value, str):
        if not quoted:
            return value
        escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
    if isinstance(value, Pair):
        parts = []
        while isinstance(value, Pair):
            parts.append(show(value.car, quoted))
            value = value.cdr
        if value is not NIL:
            parts += [".", show(value, quoted)]
        return "(" + " ".join(parts) + ")"
    if isinstance(value, Closure):
        return f"#<procedure {value.name}>"
    if callable(value):
        return "#<builtin>"
    return "#<unspecified>" if value is UNSPECIFIED else str(value)


# ---------------------------------------------------------------- evaluator

class Env(dict):
    def __init__(self, names=(), values=(), outer=None):
        super().__init__(zip(names, values))
        self.outer = outer

    def find(self, name):
        env = self
        while env is not None:
            if name in env:
                return env
            env = env.outer
        raise SchemeError(f"unbound variable {name}")


class Closure:
    def __init__(self, params, body, env, name="lambda"):
        self.names, self.rest = [], None
        while isinstance(params, Pair):
            self.names.append(params.car)
            params = params.cdr
        if params is not NIL:
            self.rest = params
        if not all(isinstance(n, Symbol) for n in self.names + [self.rest or Symbol("_")]):
            raise SchemeError("parameters must be symbols")
        if not body:
            raise SchemeError(f"{name} has an empty body")
        self.body, self.env, self.name = body, env, name

    def bind(self, args):
        wanted = len(self.names)
        if len(args) < wanted or (len(args) > wanted and self.rest is None):
            more = "at least " if self.rest is not None else ""
            raise SchemeError(f"{self.name} expects {more}{wanted} argument(s), got {len(args)}")
        env = Env(self.names, args, self.env)
        if self.rest is not None:
            env[self.rest] = to_list(args[wanted:])
        return env


def quasi(template, env):
    if not isinstance(template, Pair):
        return template
    if template.car is Symbol("unquote"):
        return evaluate(template.cdr.car, env)
    return Pair(quasi(template.car, env), quasi(template.cdr, env))


def define(args, env):
    if isinstance(args[0], Pair):
        name = args[0].car
        env[name] = Closure(args[0].cdr, args[1:], env, name)
    else:
        name, expr = args
        value = evaluate(expr, env)
        if isinstance(value, Closure) and value.name == "lambda":
            value.name = name
        env[name] = value
    return UNSPECIFIED


def split_bindings(bindings):
    pairs = [from_list(b, "binding") for b in from_list(bindings, "let")]
    if any(len(p) != 2 for p in pairs):
        raise SchemeError("each let binding needs a name and a value")
    return [p[0] for p in pairs], [p[1] for p in pairs]


def evaluate(expr, env):
    while True:
        if isinstance(expr, Symbol):
            return env.find(expr)[expr]
        if not isinstance(expr, Pair):
            if expr is NIL:
                raise SchemeError("cannot evaluate ()")
            return expr
        head, args = expr.car, from_list(expr.cdr)
        body = None
        try:
            match str(head) if isinstance(head, Symbol) else None:
                case "quote":
                    return args[0]
                case "quasiquote":
                    return quasi(args[0], env)
                case "define":
                    return define(args, env)
                case "set!":
                    env.find(args[0])[args[0]] = evaluate(args[1], env)
                    return UNSPECIFIED
                case "lambda":
                    return Closure(args[0], args[1:], env)
                case "if":
                    if evaluate(args[0], env) is not False:
                        expr = args[1]
                    elif len(args) > 2:
                        expr = args[2]
                    else:
                        return UNSPECIFIED
                    continue
                case "cond":
                    for clause in args:
                        test, *body = from_list(clause, "cond clause")
                        if test is Symbol("else") or evaluate(test, env) is not False:
                            break
                    else:
                        return UNSPECIFIED
                    body = body or [True]
                case "and" | "or" as which:
                    if not args:
                        return which == "and"
                    for item in args[:-1]:
                        value = evaluate(item, env)
                        if (value is False) == (which == "and"):
                            return value
                    expr = args[-1]
                    continue
                case "let" if isinstance(args[0], Symbol):      # named let: a loop
                    names, values = split_bindings(args[1])
                    values = [evaluate(v, env) for v in values]
                    scope = Env(outer=env)
                    loop = scope[args[0]] = Closure(to_list(names), args[2:], scope, args[0])
                    env, body = loop.bind(values), loop.body
                case "let":
                    names, values = split_bindings(args[0])
                    env = Env(names, [evaluate(v, env) for v in values], env)
                    body = args[1:]
                case "begin":
                    body = args
        except (IndexError, ValueError, AttributeError):
            raise SchemeError(f"malformed {head}: {show(expr)}") from None
        if body is None:
            func = evaluate(head, env)
            values = [evaluate(a, env) for a in args]
            if not isinstance(func, Closure):
                return call_builtin(func, values, head)
            env, body = func.bind(values), func.body
        if not body:
            return UNSPECIFIED
        for item in body[:-1]:
            evaluate(item, env)
        expr = body[-1]


def call_builtin(func, values, label):
    if not callable(func):
        raise SchemeError(f"{show(func)} is not a procedure")
    try:
        return func(*values)
    except ZeroDivisionError:
        raise SchemeError("division by zero") from None
    except (TypeError, AttributeError):
        given = " ".join(map(show, values))
        raise SchemeError(f"bad arguments to {show(label)}: {given}") from None


def apply(func, values):
    if isinstance(func, Closure):
        env = func.bind(values)
        return [evaluate(item, env) for item in func.body][-1]
    return call_builtin(func, values, Symbol("procedure"))


# ---------------------------------------------------------------- builtins

def simplify(number):
    return number.numerator if number.denominator == 1 else number


def numeric(func):
    @functools.wraps(func)
    def wrapper(*args):
        if any(isinstance(a, bool) or not isinstance(a, (int, Fraction)) for a in args):
            raise TypeError
        result = func(*args)
        return simplify(result) if isinstance(result, Fraction) else result
    return wrapper


def chain(compare):
    return numeric(lambda *xs: all(compare(a, b) for a, b in zip(xs, xs[1:])))


def subtract(first, *rest):
    return first - sum(rest) if rest else -first


def divide(first, *rest):
    if not rest:
        return Fraction(1) / first
    return functools.reduce(operator.truediv, rest, Fraction(first))


def equal(a, b):
    while isinstance(a, Pair) and isinstance(b, Pair):
        if not equal(a.car, b.car):
            return False
        a, b = a.cdr, b.cdr
    return a is b or (type(a) is type(b) and not isinstance(a, Pair) and a == b)


def append(*lists):
    result = lists[-1] if lists else NIL
    for part in reversed(lists[:-1]):
        result = to_list(from_list(part, "append"), result)
    return result


def fail(message, *irritants):
    raise SchemeError(" ".join([show(message, False), *map(show, irritants)]))


def write_out(value):
    sys.stdout.write(show(value, quoted=False))
    return UNSPECIFIED


def global_env():
    table = {
        "+": numeric(lambda *xs: sum(xs)), "*": numeric(lambda *xs: functools.reduce(operator.mul, xs, 1)),
        "-": numeric(subtract), "/": numeric(divide),
        "quotient": numeric(lambda a, b: int(Fraction(a, b))), "modulo": numeric(operator.mod),
        "=": chain(operator.eq), "<": chain(operator.lt), ">": chain(operator.gt),
        "<=": chain(operator.le), ">=": chain(operator.ge),
        "cons": Pair, "car": lambda p: p.car, "cdr": lambda p: p.cdr,
        "list": lambda *xs: to_list(xs), "append": append,
        "length": lambda xs: len(from_list(xs, "length")),
        "null?": lambda x: x is NIL, "pair?": lambda x: isinstance(x, Pair),
        "symbol?": lambda x: isinstance(x, Symbol),
        "string?": lambda x: isinstance(x, str) and not isinstance(x, Symbol),
        "number?": lambda x: isinstance(x, (int, Fraction)) and not isinstance(x, bool),
        "not": lambda x: x is False, "eq?": operator.is_, "equal?": equal,
        "map": lambda f, *ls: to_list([apply(f, list(v)) for v in zip(*map(from_list, ls))]),
        "apply": lambda f, xs: apply(f, from_list(xs, "apply")),
        "string-append": lambda *xs: "".join(xs), "string-length": len,
        "display": write_out, "newline": lambda: write_out("\n"), "error": fail,
    }
    return Env(map(Symbol, table), table.values())


def main():
    sys.setrecursionlimit(6000)
    env = global_env()
    errors = 0
    try:
        for form in read_forms(sys.stdin.read()):
            try:
                if isinstance(form, SchemeError):
                    raise form
                value = evaluate(form, env)
                if value is not UNSPECIFIED:
                    print(show(value))
            except SchemeError as exc:
                errors += 1
                print(f"error: {exc}")
            except RecursionError:
                errors += 1
                print("error: recursion too deep")
    except SchemeError as exc:      # the reader itself could not go on
        errors += 1
        print(f"error: {exc}")
    print(f"; {errors} error(s)")


if __name__ == "__main__":
    main()
