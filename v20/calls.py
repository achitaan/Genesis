"""Types, proof obligations and C++ for calls to builtins, methods and library functions."""
import ast
import builtins
import datetime
import re

import types_ as ty
from facts import INF, const_int, join
from regex import Regex
from notes import rules_out
from types_ import again, Again, EXACT, Late, NUM, P, TIMES, Refused, T, align, collapse, ctype, flow, kept, loose, merge, of, resized, unify

PURE = {"len", "int", "str", "float", "bool", "abs", "ord", "chr", "repr", "isinstance", "min", "max", "sum", "any", "all", "sorted", "range",
        "enumerate", "zip", "reversed", "list", "tuple", "set", "frozenset", "dict", "round", "divmod", "bin", "hex", "map", "format"}


def call(s, e):
    e.stars = []
    e.ordered = False
    t = call_(s, e)
    if getattr(e.func, "attr", getattr(e.func, "id", "")) in ("split", "rsplit", "splitlines", "readlines", "wrap") and t.kinds == {"list"}:
        # The runtime makes a list of text; the program may also put other things into it.
        code = e.cg

        def widened():
            el = ctype(t.p("list").e) if t.p("list").e.kinds else "Str"
            return code() if el == "Str" or ctype(t) != f"Ref<List<{el}>>" or not raw_text(e) else f"list_<{el}>({code()}, {e.lineno})"
        e.cg = widened
    if (e.keywords or e.args) and not e.ordered:
        in_order(s, e)
    held_stars(e)
    return t


def raw_text(e):
    """Whether this call is one of the runtime's own functions, not a method of the program."""
    b = getattr(getattr(e.func, "value", None), "ty", None)
    return b is None or not any(k.startswith("obj:") for k in b.kinds)


def held_stars(e):
    """The collections given with * are computed first."""
    if e.stars:
        inner, stars = e.cg, list(e.stars)
        e.cg = lambda: "({ " + " ".join(f"auto {n} = {c()};" if n else c() + ";" for n, c in stars) + f" {inner()}; }})"


def in_order(s, e):
    """Library calls place arguments where the C++ needs them. Compute them first when their order can matter."""
    fn, inner = e.func, e.cg
    receiver = [fn.value] if isinstance(fn, ast.Attribute) and not s.is_module(fn.value) and getattr(fn.value, "cg", None) else [fn] if isinstance(fn, (ast.Subscript, ast.Call)) else []
    parts = receiver + e.args + [k.value for k in e.keywords]
    e.cg = lambda: s.hoist(parts, inner)


def call_(s, e):
    fn = e.func
    e.pure = False
    if type(fn).__name__ == "Slot" and fn.id[0] == "o":
        return held_call(s, e, s.ev(fn))
    if isinstance(fn, ast.Name) and type(fn).__name__ != "Slot":
        if fn.d is None:
            if fn.id.startswith("native_"):
                return native(s, e, fn.id[7:])
            h = globals().get("b_" + fn.id)
            if h is None:
                if fn.id in s.excs and fn.id != "SystemExit" and not e.keywords and not any(isinstance(a, ast.Starred) for a in e.args):
                    # An error that is made here and raised, stored or shown later.
                    for a in e.args:
                        s.ev(a)
                    e.cg = lambda: s.seq(e.args, [s.g(a) for a in e.args], lambda *q: f"made_err({s.excs[fn.id]}, {e.lineno}, {', '.join(q)})") if len(e.args) > 1 or e.args and (getattr(e.args[0], "nar", None) or e.args[0].ty).kinds != {"str"} else f"PyErr{{{s.excs[fn.id]}, {'repr_' if fn.id == 'KeyError' else 'str_'}({s.g(e.args[0])}), {e.lineno}}}" if e.args else f"PyErr{{{s.excs[fn.id]}, Str(), {e.lineno}, -1}}"
                    return T("exc")
                if fn.id in s.excs:
                    raise Refused(e.lineno, "exception values are only supported in raise")
                raise Refused(e.lineno, f"{fn.id}() is not supported yet")
            e.pure = fn.id in PURE and all(getattr(a, "pure", True) for a in e.args)
            return h(s, e)
        v = fn.d.find().var
        if getattr(v, "module", None):
            return library(s, e, v.module)
        if getattr(v, "cls", None):
            return construct(s, e, s.classes.get(v.cls))
        f = getattr(v, "fun", None)
        if f:
            return s.call_fun(e, f, positional(s, e, f), e.keywords)
    if isinstance(fn, ast.Attribute):
        if isinstance(fn.value, ast.Name) and s.is_module(fn.value):
            return library(s, e, f"{s.modname(fn.value)}.{fn.attr}")
        if isinstance(fn.value, ast.Attribute) and isinstance(fn.value.value, ast.Name) and s.modname(fn.value.value) == "datetime":
            return library(s, e, f"datetime.{fn.value.attr}.{fn.attr}")
        if isinstance(fn.value, ast.Attribute) and ast.unparse(fn.value) in ("sys.stdin", "sys.stdout", "sys.stderr"):
            return stream(s, e, ast.unparse(fn.value), fn.attr)
        if isinstance(fn.value, ast.Name) and fn.value.d is None and fn.value.id in ("dict", "str"):
            if fn.value.id == "dict" and fn.attr == "fromkeys":
                return fromkeys(s, e)
            x = ast.copy_location(ast.Attribute(e.args[0], fn.attr, ast.Load()), e)
            e.alias = getattr(e, "alias", None) or ast.copy_location(ast.Call(x, e.args[1:], e.keywords), e)
            t = s.ev(e.alias)
            e.lazy, e.cg = s.lazy(e.alias), lambda: s.g(e.alias)
            return t
        return method(s, e)
    # A function stored in a variable, parameter or table.
    return held_call(s, e, s.ev(fn))


def held_call(s, e, t):
    fn = e.func
    r = s.dunder(e, fn, t, "__call__", e.args)
    if r:
        return r
    if t.kinds == {"cls"}:
        return class_call(s, e, t)
    if t.kinds - {"none"} == {"cls", "func"}:
        return s.whole(e, fn, t, "__call__")
    if any(k.startswith("obj:") and "__call__" in t.p(k).cls.methods for k in t.kinds):
        raise Refused(e.lineno, "calling a value that may be a function or a class is not supported yet")
    t = s.only(fn, t, {"func"}, "this call", "TypeError")
    p = t.p("func")
    star = any(isinstance(a, ast.Starred) for a in e.args)
    args = [s.elem(a.value, s.ev(a.value)) if isinstance(a, ast.Starred) else s.ev(a) for a in e.args]
    if star:
        p = loose(p)
    if not star and (e.keywords or hasattr(e, "by_name")):
        if by_name(s, e, p.fs):
            args = [s.ev(a) for a in e.args]
    if p.any:
        return loose_call(s, e, p, args, star)
    if len(args) != len(p.params) or e.keywords:
        raise Refused(e.lineno, "wrong number of arguments for this function value")
    for a, q in zip(args, p.params):
        flow(a, q)
    s.handed(e, e.args, p.fs)
    for f in p.fs:
        s.uses_of(f, True)
        s.effects(f)
        if not isinstance(f.node, ast.Lambda):
            s.sites.append((s.f, f, [c for cs in s.cover for c in cs]))
    e.cg = lambda: s.seq([fn, *e.args], [s.g(fn), *(s.gs(a, q) for a, q in zip(e.args, p.params))], lambda f, *q: f"{f}({', '.join(q)})")
    return p.ret


def by_name(s, e, fs):
    """f(x, width=3), where f is a value: the arguments go to the places that the names have in every function it may be."""
    from infer import shape

    def place(f):
        """Where each named argument goes in f, and the values of those left out before the last of them."""
        made = getattr(f.node, "called", None) or all(v.name.endswith("_") for v in f.params)
        names = [v.name.removesuffix("_") if made else v.name for v in f.params]
        low, n, rest, optional = shape(f)
        if any(k not in names[:n] for k in want):
            return None
        at = [names.index(k) for k in want]
        left = [i for i in range(e.by_name[0], max(at, default=0)) if i not in at]
        if min(at, default=0) < e.by_name[0] or any(i < low or not isinstance(optional[i - low], ast.Constant) for i in left):
            return None
        return at, [(i, optional[i - low].value) for i in left]
    if not hasattr(e, "by_name"):
        if any(k.arg is None for k in e.keywords) or not fs:
            raise Again(e, "names of parameters")
        e.by_name = len(e.args), [k.arg for k in e.keywords]
    want = e.by_name[1]
    places = [place(f) for f in fs]
    if None in places or any(repr(p) != repr(places[0]) for p in places):
        raise Again(e, "names of parameters")
    if not e.keywords:
        return False
    at, left = places[0]
    if at != sorted(at) and any(s.impure(k.value) for k in e.keywords):
        raise Refused(e.lineno, "keyword arguments for this function value are not supported in this order yet")
    rest = {i: ast.copy_location(ast.Constant(v), e) for i, v in left} | dict(zip(at, [k.value for k in e.keywords]))
    e.args, e.keywords = [*e.args, *(rest[i] for i in sorted(rest))], []
    return True


def loose_call(s, e, p, args, star):
    """Call one of several functions that may take different numbers of arguments."""
    if e.keywords:
        raise Again(e, "names of parameters")
    for a in args:
        flow(a, p.e)
    s.handed(e, e.args, p.fs)
    from infer import shape
    fits = lambda low, n, rest, _: low <= len(args) and (rest or len(args) <= n)
    fit = [f for f in p.fs if star or fits(*shape(f))]
    for f in fit:
        first = next((i for i, a in enumerate(e.args) if isinstance(a, ast.Starred)), len(args))
        for i, v in enumerate(f.params[:shape(f)[1]]):
            for a in args[i:i + 1] if i < first else args[first:]:
                flow(a if i < first else a.view(a.kinds - rules_out(f, i, a)), v.t)
    for f in p.fs:
        s.uses_of(f, True)
        s.effects(f)
        if not isinstance(f.node, ast.Lambda):
            s.sites.append((s.f, f, [c for cs in s.cover for c in cs]))
    s.ob(e, "arity", not star and len(fit) == len(p.fs), "TypeError", f"{ast.unparse(e.func)} takes these arguments")
    el = lambda: ctype(p.e)

    def cg():
        s.n += 1
        v = f"v{s.n}"
        put = " ".join(f"each({s.itcode(a.value)}, {e.lineno}, [&](auto&& x) {{ {v}.push_back(co<{el()}>(x)); return true; }});" if isinstance(a, ast.Starred) else f"{v}.push_back({s.gs(a, p.e)});" for a in e.args)
        return f"({{ auto f{v} = {s.g(e.func)}; Vec<{el()}> {v}; {put} f{v}({v}, {e.lineno}); }})"
    e.cg = cg
    return p.ret


def json_default(s, e, t, how):
    """json.dumps(x, default=how): what how makes of each type in x that JSON does not have."""
    from infer import Dead, Slot
    if not hasattr(e, "arm"):
        e.arm = {}
    todo, seen = [t], set()
    while todo:
        t = todo.pop()
        for k in sorted(t.kinds):
            if k in ("list", "tuple", "dict"):
                p = t.p(k)
                if id(p) not in seen:
                    seen.add(id(p))
                    todo += [p.vals] if k == "dict" else list(p.items or []) + list(p.shape or []) + [p.e] * (p.e is not None)
            elif k not in ("none", "bool", "int", "float", "str") and not (k.startswith("obj:") and (getattr(t.p(k).cls.node, "plain", None) or "astuple_" in t.p(k).cls.methods)):
                key = k if k.startswith("obj:") else (k, id(t.p(k)) if t.ks.get(k) is not None else 0)
                if key in seen:
                    continue
                seen.add(key)
                if key not in e.arm:
                    slot = ast.copy_location(Slot(f"o{id(e) % 9999991}_{len(e.arm)}", ast.Load()), e)
                    e.arm[key] = slot, ast.copy_location(ast.Call(again(how), [slot], []), e)
                slot, node = e.arm[key]
                slot.fixed = t.view({k})
                node.dead = node.runs = False
                try:
                    made = s.ev_open(node)
                except Dead as d:
                    node.dead = True
                    s.stops(node, d)
                    continue
                if s.lazy(node):
                    raise Refused(e.lineno, "default= that returns an iterator is not supported yet")
                todo.append(made)
    live = [(slot, node) for key, (slot, node) in e.arm.items() if key in seen]
    return lambda: ", Hooks{" + ", ".join(f"[&](const std::same_as<{ctype(slot.fixed)}> auto &{slot.id}) {{ return {s.g(node)}; }}" for slot, node in live) + "}" if live else ""


# Native functions for files.py: the kinds of the arguments, the code and what it gives.
FILES = {"fopen": (("str", "str"), "file_open({0}, {1}, {L})", "int"), "ftext": (("int", "str", "str", "str"), "file_text({0}, {1}, {2}, {3}, {L})", "str"), "flines": (("int", "str", "str", "str", "bool"), "file_lines({0}, {1}, {2}, {3}, truth({4}), {L})", "list:str"), "fbytes": (("int",), "file_bytes({0}, {L})", "list:int"),
         "fput": (("int", "str", "str", "str"), "file_put({0}, {1}, {2}, {3}, {L})", "none"), "fputb": (("int", "list"), "file_putb({0}, {1}, {L})", "none"), "fflush": ((), "file_flush()", "none"), "fclose": (("int",), "file_close({0}, {L})", "none"),
         "fseek": (("int", "int", "int", "int"), "file_seek({0}, {1}, {2}, {3}, {L})", "int"), "fcut": (("int", "int"), "file_cut({0}, {1}, {L})", "none"), "fstd": (("int",), "file_std({0})", "int"),
         "outb": (("int", "list"), "out_bytes({0}, {1})", "none"), "isatty": (("int",), "is_tty({0})", "bool"),
         "ostat": (("str", "int"), "os_stat({0}, {1}, {L})", "int"), "oslist": (("str",), "os_list({0}, {L})", "list:str"), "oscwd": ((), "os_cwd()", "str"), "ospid": ((), "os_pid()", "int"),
         "ostemp": (("str", "str", "bool"), "os_temp({0}, {1}, truth({2}), {L})", "str"), "oslink": (("str",), "os_link({0}, {L})", "str"), "ossame": (("str", "str"), "os_same({0}, {1}, {L})", "bool"),
         "osdo": (("str", "str", "str", "int"), "os_do({0}, {1}, {2}, {3}, {L})", "none"), "osenv": (("str",), "os_env<{R}>({0})", "str|none")}

# bytes as lists of numbers, for octets.py: the name of the encoding is utf-8, ascii or latin-1.
OCTETS = {"obytes": (("str", "str"), "octets_of_text({0}, {1})", "list:int"), "otext": (("list", "str"), "octets_as_text<{R}>({0}, {1})", "str|none"),
          "ofits": (("str", "str"), "octets_fit({0}, {1})", "bool"), "ofind": (("list", "list", "int", "int"), "octets_find({0}, {1}, {2}, {3})", "int")}


def native(s, e, n):
    """Functions that the rewriting stage calls."""
    L, a = e.lineno, e.args
    ts = [s.ev(x) for x in (a[:6] if n == "dumps" else a)]
    e.pure = n not in ("now", "clock", "sleep", "capture", "captured")
    text = lambda *xs: [s.only(x, x.ty, {"str"}, "text functions") for x in xs]
    if n in FILES or n in OCTETS:
        kinds, code, back = FILES.get(n) or OCTETS[n]
        if n in FILES:
            s.files, e.pure = True, False
        for x, t, k in zip(a, ts, kinds):
            s.only(x, t, {k} if k != "bool" else {"bool", "int"}, "this file function")
            if k == "list":
                flow(T("int"), t.p("list").e)
        if back.startswith("list"):
            t, p = s.fresh(e, "list")
            flow(T(back[5:]), p.e)
            resized(p)
        else:
            t = T(*back.split("|"))
        if n in FILES:
            s.ob(e, "file", False, "OSError", "the system does what is asked")
        e.cg = lambda: s.seq(a, [f"num({s.g(x)})" if k == "int" else s.g(x) for x, k in zip(a, kinds)], lambda *q: code.format(*q, L=L, R=ctype(t)))
        return t
    if n == "oserror":
        part = a[1].value
        s.files, t = True, T("int", "none") if part == "errno" else T("str", "none")
        e.cg = lambda: f"os_part<{ctype(t)}>({s.g(a[0])}, '{part[0]}', {L})"
        return t
    if n == "sleep":
        s.only(a[0], ts[0], {"int", "bool", "float"}, "time.sleep()")
        s.ob(e, "sleep", False, "ValueError", "the time to sleep is not negative")
        e.cg = lambda: f"sleep_(dbl({s.g(a[0])}), {L})"
        return T("none")
    if n == "stop":
        e.cg = lambda: f"(stop(S_({cstr_(a[0].value)}), {L}), None())"
        return T("none")
    if n in ("combining", "category", "normalize"):
        text(*a)
        s.unorm = True
        s.ob(e, "text", False, "TypeError" if n != "normalize" else "ValueError", f"{ast.unparse(e)[:50]} has valid arguments")
        e.cg = lambda: s.seq(a, [s.g(x) for x in a], lambda *q: f"un_{n}({', '.join(q)}, {L})")
        return T("int" if n == "combining" else "str")
    if n in ("told", "told_repr"):
        s.printable(ts[0], L, top=True)
        e.cg = lambda: f"told_([&] {{ return {'str_' if n == 'told' else 'repr_'}({s.bare(a[0]) if n == 'told' else s.g(a[0])}); }})"
        return T("str")
    if n in ("zoned", "inzone"):
        # A datetime, the offset in microseconds, whether the zone has a name of its own, the name.
        for x, k in zip(a, ("dtm", "int", "bool", "str")):
            s.only(x, x.ty, {k}, "time zones")
        if n == "inzone":
            s.ob(e, "range", False, "OverflowError", f"{ast.unparse(e)[:50]} is in the calendar")
        e.cg = lambda: s.seq(a, [s.g(x) for x in a], lambda *q: f"{'zoned' if n == 'zoned' else 'in_zone'}({', '.join(q)}{'' if n == 'zoned' else f', {L}'})")
        return T("dtm")
    if n in ("unzoned", "haszone", "zoneus", "zonenamed", "zonename"):
        s.only(a[0], ts[0], {"dtm"}, "time zones", "AttributeError")
        code = {"unzoned": "unzoned(x)", "haszone": "x.z != 0", "zoneus": "Int(ZONES[x.z - 1].off)", "zonenamed": "ZONES[x.z - 1].named", "zonename": "mkstr(ZONES[x.z - 1].name)"}[n]
        e.cg = lambda: f"([](const Dtm &x) {{ return {code}; }}({s.g(a[0])}))"
        return T({"unzoned": "dtm", "zoneus": "int", "zonename": "str"}.get(n, "bool"))
    if n == "declined":
        e.cg = lambda: "declined()"
        return T("bool")
    if n == "stamp":
        s.only(a[0], ts[0], {"int", "float", "bool"}, "fromtimestamp")
        s.ob(e, "date", False, "ValueError", f"{ast.unparse(a[0])} is a time in the calendar")
        e.cg = lambda: f"visit_([&](const auto &x) {{ if constexpr (is_num<D<decltype(x)>>) return of_stamp(x, {L}); else return dead<Dtm>({L}); }}, {s.g(a[0])})"
        return T("dtm")
    if n == "like":
        e.cg = lambda: f"set_like({s.g(a[0])}, {s.g(a[1])})"
        return ts[0]
    if n in ("getprec", "setprec", "getround", "setround"):
        if a:
            s.only(a[0], ts[0], {"int"} if n == "setprec" else {"str"}, "the decimal context")
        e.pure = False
        e.cg = lambda: {"getprec": "Int(PREC)", "getround": "rnd_name()"}.get(n) or f"set_{n[3:].replace('round', 'rnd')}({s.g(a[0])}, {L})"
        return T("int" if n == "getprec" else "str" if n == "getround" else "none")
    if n in ("vnorm", "sumprod"):
        for t in ts:
            if "list" in t.kinds:
                resized(t.p("list"))
    if n == "vnorm":
        e.cg = lambda: f"vnorm_list(list_<double>(cur({s.itcode(a[0])}, {L}), {L}), {L})"
        return T("float")
    if n == "sumprod":
        els = [s.elem(x, t) for x, t in zip(a, ts)]
        if any(not t.kinds & {"int", "bool", "float"} for t in els if t.kinds):
            raise Refused(L, "math.sumprod of these values is not supported yet")
        if any(t.kinds - {"int", "bool", "float"} for t in els):
            s.ob(e, "numbers", False, "TypeError", "the inputs of math.sumprod are numbers")
        real = [T(*(t.kinds & {"int", "bool", "float"} or {"int"})) for t in els]
        s.ob(e, "lengths", False, "ValueError", "the inputs of math.sumprod have the same length")
        whole = not any("float" in t.kinds for t in els)
        el = "Int" if whole else "double"
        make = lambda x, t: f"list_<{el}>(map_([](auto&& x) {{ return una<{el}>(want<{ctype(t)}>(x, {L}), [](auto y) {{ return {'num' if whole else 'dbl'}(y); }}); }}, cur({s.itcode(x)}, {L})), {L})"
        e.cg = lambda: s.seq(a, [make(x, t) for x, t in zip(a, real)], lambda p, q: f"sumprod_({p}, {q}, {L})")
        return T("int" if whole else "float")
    if n in ("loads", "loadsdec"):
        if getattr(s, "json_way", n) != n:
            raise Refused(L, "json.loads with and without parse_float in one program is not supported yet")
        s.json_way = n
        text(a[0])
        s.ob(e, "json", False, "ValueError", f"{ast.unparse(a[0])} is valid JSON")
        if not hasattr(s, "json"):
            s.json = T("none", "bool", "int", "float" if n == "loads" else "dec", "str", "list", "dict")
            s.json.ks["list"], s.json.ks["dict"] = P("list"), P("dict")
            s.json.ks["list"].e = s.json.ks["dict"].vals = s.json
            s.json.ks["dict"].open = True
            flow(T("str"), s.json.ks["dict"].k)
        strict = len(a) < 2 or a[1].value
        e.cg = lambda: f"json_loads<{ctype(s.json)}>({s.g(a[0])}, {L}{'' if strict else ', false'})"
        return s.json
    if n == "dumps":
        if s.lazy(a[0]):
            raise Refused(L, "json.dumps of an iterator is not supported")
        item, key, pad, sort, ascii_ = (x.value for x in a[1:6])
        more = json_default(s, e, a[0].ty, a[6].body) if len(a) > 6 else lambda: ""
        s.ob(e, "json", False, "TypeError", f"{ast.unparse(a[0])} can be written as JSON")
        e.cg = lambda: f"json_dumps({s.g(a[0])}, JsonOut{{S_({cstr_(item)}), S_({cstr_(key)}), {-1 if pad is None else 1}, S_({cstr_(pad or '')}), {'true' if sort else 'false'}, {'true' if ascii_ else 'false'}}}, {L}{more()})"
        return T("str")
    if n == "excarg":
        s.only(a[0], ts[0], {"exc"}, "args")
        e.cg = lambda: f"exc_arg({s.g(a[0])}, {L})"
        return T("str")
    if n == "excargs":
        s.only(a[0], ts[0], {"exc"}, "args")
        e.cg = lambda: f"err_args({s.g(a[0])})"
        return T("str")
    if n in ("copy", "deepcopy"):
        t = ts[0]
        if s.lazy(a[0]) or "iter" in t.kinds:
            raise Refused(L, f"copy.{n} of this value is not supported yet")
        if n == "copy" and len(t.kinds) == 1 and next(iter(t.kinds)).startswith("obj:"):
            e.cg = lambda: f"copy_obj({s.g(a[0])})"
            return t
        if n == "copy" and any(k.startswith("obj:") for k in t.kinds):
            raise Refused(L, "copy.copy of this value is not supported yet")
        if n == "deepcopy" or not t.kinds & {"list", "dict", "set", "deque"}:
            e.cg = lambda: f"deepcopy_({s.g(a[0])}, {L})" if n == "deepcopy" else s.g(a[0])
            if n == "copy" or len(t.kinds) == 1 and not t.kinds & {"list", "dict", "set", "deque", "tuple"}:
                return t
            # The copy shares its type with the original, though not its contents.
            return t
        if len(t.kinds) > 1:
            raise Refused(L, "copy.copy of this value is not supported yet")
        if not hasattr(e, "alias"):
            e.alias = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(a[0], "copy", ast.Load()), e), [], []), e)
        t = s.ev(e.alias)
        e.cg = lambda: s.g(e.alias)
        return t
    if n == "cls":
        e.cg = lambda: f"Cls{{S_({full_(a[0].value)})}}"
        return s.class_value(e, [a[0].value])
    if n in ("capture", "captured"):
        e.cg = lambda: f"{n}_()"
        return T("none" if n == "capture" else "str")
    if n in ("now", "clock"):
        e.cg = lambda: f"{n}_()"
        return T("float")
    if n == "bytelen":
        text(a[0])
        e.cg = lambda: f"byte_len({s.g(a[0])})"
        return T("int")
    if n == "maketrans":
        text(*a)
        s.ob(e, "len", all(isinstance(x, ast.Constant) for x in a[:2]) and len(a[0].value) == len(a[1].value), "ValueError", "the maketrans arguments have the same length")
        t, p = s.fresh(e, "dict")
        flow(T("int"), p.k), flow(T("none", "str"), p.v)
        e.cg = lambda: s.seq(a, [s.g(x) for x in a], lambda x, y, z: f"maketrans_({x}, {y}, {z}, {L})")
        return t
    if n == "chunks":
        text(a[0])
        t, p = s.fresh(e, "list")
        resized(p)
        flow(T("str"), p.e)
        e.cg = lambda: f"chunks_({s.g(a[0])}, truth({s.g(a[1])}), {L})"
        return t
    if n == "csvrow":
        s.elem(a[0], ts[0])
        s.printable(ts[0], L)
        e.cg = lambda: f"csv_row({s.g(a[0])}, {ord(a[1].value) if isinstance(a[1], ast.Constant) else f'csv_delim({s.g(a[1])}, {L})'}, S_({cstr_(a[2].value)}), {L})"
        return T("str")
    for x in a:
        s.only(x, x.ty, {"int"}, "calendar functions")
    e.cg = lambda: s.seq(a, [f"num({s.g(x)})" for x in a], lambda *q: f"{ {'weekday': 'month_day', 'monthlen': 'month_len'}[n]}({', '.join(q)})")
    return T("int")


def positional(s, e, f=None, skip=0):
    """The positional arguments of a call, with * arguments taken apart. f is the function that is called, when known."""
    out = []
    a = f.node.args if f is not None and hasattr(f.node, "args") else None
    vararg = a is not None and a.vararg
    room = len(a.posonlyargs + a.args) - skip if a is not None else None
    args = e.args
    stars = [i for i, x in enumerate(args) if isinstance(x, ast.Starred)]
    if vararg and not (stars and stars[0] < room):
        if not hasattr(e, "tail"):
            e.tail = ast.copy_location(ast.Tuple(args[room:], ast.Load()), e)
            if len(e.tail.elts) == 1 and stars:
                e.tail = ast.copy_location(ast.Call(ast.copy_location(Native("tuple", ast.Load()), e), [e.tail.elts[0].value], []), e)
        args = args[:room]
        e.more = None
    for i, x in enumerate(args):
        if not isinstance(x, ast.Starred):
            out.append((x, s.ev(x)))
            continue
        t = s.ev(x.value)
        k = next(iter(t.kinds)) if len(t.kinds) == 1 else None
        items = t.p(k).items if k == "tuple" else t.p(k).shape if k == "list" else None
        if (items is None or vararg) and a is not None:
            out += spread(s, e, f, args[i:], len(out), room, vararg, [k.arg for k in e.keywords], [k for k, _ in zip(args[:i], args)])
            return out
        if items is None:
            raise Refused(e.lineno, "* arguments need a tuple of known length")
        if s.impure(x.value) and items:
            if any(s.impure(y) for y in args[:i]) or isinstance(e.func, ast.Attribute) and s.impure(e.func.value):
                raise Refused(e.lineno, "a call inside * next to other calls is not supported yet")
            e.stars.append((f"star{id(x) % 99991}", lambda x=x: s.g(x.value)))
        out += parts_of(s, x, items, lambda q: part_code(s, q))
    if vararg:
        e.more = e.tail, s.ev(e.tail)
    return out


class Native(ast.Name):
    """The name of a builtin, also where the program uses that name for something else."""
    d = None


def parts_of(s, x, types, code):
    if not hasattr(x, "parts"):
        x.parts = []
    while len(x.parts) < len(types):
        x.parts.append(ast.copy_location(Part(f"star{id(x) % 99991}", ast.Load()), x))
    for i, (q, t) in enumerate(zip(x.parts, types)):
        q.i, q.fixed, q.star, q.ty, q.nar = i, t, x, t, None
        q.first = i == 0
        q.cg = lambda q=q: code(q)
    return list(zip(x.parts, types))


def spread(s, e, f, args, done, room, vararg, named, before):
    """f(a, *xs) where the length of xs is only known when the program runs: the items are counted, then used one by one."""
    if any(s.impure(x) for x in before) or isinstance(e.func, ast.Attribute) and s.impure(e.func.value):
        raise Refused(e.lineno, "a * argument of unknown length next to other calls is not supported yet")
    star = args[0]
    if not hasattr(star, "all"):
        star.all = ast.copy_location(ast.List(list(args), ast.Load()), star)
        if len(args) == 1:
            star.all = ast.copy_location(ast.Call(ast.copy_location(Native("list", ast.Load()), star), [star.value], []), star)
    el = s.ev(star.all).p("list")
    resized(el)
    el = el.find().e
    ps = [x.arg for x in (f.node.args.posonlyargs + f.node.args.args)][-room:][done:] if room else []
    ps = ps[:next((i for i, p in enumerate(ps) if p in named), len(ps))]
    low = f.node.args.defaults[len(f.node.args.defaults) - min(len(f.node.args.defaults), len(ps)):] if len(ps) == room - done else []
    first = len(ps) - len(low)
    if not el.kinds and first:
        from infer import Dead
        raise Dead("the * argument is always empty here")
    name = f"star{id(star) % 99991}"
    types = []
    for i, p in enumerate(ps):
        if i >= first:
            d = low[i - first]
            if not s.fixed(d):
                raise Again(d, "a computed default")
            t = star.__dict__.setdefault(f"t{i}", T())
            flow(el, t), flow(s.ev(d), t)
            types.append(t)
        else:
            types.append(el)
    top = -1 if vararg else len(ps)
    s.ob(e, "arity", False, "TypeError", f"{ast.unparse(e.func)} gets the right number of arguments")
    e.stars.append((name, lambda: s.g(star.all)))
    every = [x.arg for x in f.node.args.posonlyargs + f.node.args.args]
    home = next((c for c in s.classes.values() if any(m is f for m in c.methods.values())), None)
    own = int(home is not None)
    title = (home.node.name + "." if home else "") + re.sub(r"\$(raw|plain)\d*$", "", f.name).replace("$", ".")
    needed = every[own:len(every) - len(f.node.args.defaults)]
    clear = not f.node.args.kwonlyargs and not named and (home is None or room == len(every) - 1)
    e.stars.append(("", lambda: f"star_count({name}, {first}, {top}, {cstr_(title)}, {{{', '.join(map(cstr_, needed)) if clear else ''}}}, {len(every) - own if clear else -1}, {int(own or getattr(f.node, 'has_class', False))}, {done}, {e.lineno})"))

    def code(q):
        i = q.i
        return f"{name}->v[{i}]" if i < first else f"({name}->v.size() > {i} ? co<{ctype(types[i])}>({name}->v[{i}]) : {s.gs(low[i - first], types[i])})"
    out = parts_of(s, star, types, code)
    if vararg:
        if not hasattr(star, "rest_"):
            star.rest_ = ast.copy_location(Part(name, ast.Load()), star)
        t, p = s.fresh(star, "tuple")
        flow(el, p.e)
        r = star.rest_
        r.i, r.fixed, r.star, r.ty, r.nar, r.first = len(ps), t, star, t, None, False
        r.cg = lambda: f"star_rest<{ctype(p.e)}>({name}, {len(ps)})"
        e.more = r, t
    return out


class Part(ast.Name):
    """One item of a starred argument."""
    d = None


def part_code(s, x):
    if not s.impure(x.star.value):
        return f"at<{x.i}>({s.g(x.star.value)})"
    # The starred value is computed once, by a helper emitted around the call.
    return f"at<{x.i}>({x.id})"


def plain(s, e, n, m=None, kw=()):
    """Evaluate positional arguments, checking the count."""
    if any(isinstance(a, ast.Starred) for a in e.args):
        raise Refused(e.lineno, "* arguments are not supported here yet")
    if not n <= len(e.args) <= (n if m is None else m) or any(k.arg not in kw for k in e.keywords):
        raise Refused(e.lineno, f"these arguments of {ast.unparse(e.func)} are not supported yet")
    return [s.ev(a) for a in e.args]


def lazy(e, s, el):
    e.lazy = True
    t, p = s.fresh(e, "iter")
    flow(el, p.e)
    return t


class Free:
    """Stands in e.owned for the function whose variables an iterator still needs, when it needs none."""
    uses = ()


def holds(s, e):
    """An iterator over collections keeps them itself, so a function can return it."""
    fixed = lambda f: isinstance(f, ast.Name) and (getattr(f, "d", None) is None or (g := getattr(f.d.find().var, "fun", None)) is not None and not s.caps(g)) or isinstance(f, ast.Constant)
    given = e.args
    if isinstance(e.func, ast.Name) and e.func.id in ("map", "filter"):
        given = e.args[1:] if fixed(e.args[0]) else e.args[:1]
    e.owned = Free if all(getattr(a, "owned", False) and not s.binds(a.owned) or not s.lazy(a) and hasattr(a, "ty") and not a.ty.kinds & {"iter", "func"} for a in given if not isinstance(a, ast.Starred)) else False
    return e.ty_


def kwargs(e):
    return {k.arg: k.value for k in e.keywords}


# ----- builtins -----
def b_print(s, e):
    kw = kwargs(e)
    if set(kw) - {"sep", "end", "file", "flush"}:
        raise Refused(e.lineno, "these print arguments are not supported yet")
    err = "file" in kw and ast.unparse(kw["file"]) == "sys.stderr"
    if "file" in kw and not err and ast.unparse(kw["file"]) != "sys.stdout":
        raise Refused(e.lineno, "printing to this file is not supported yet")
    for k in ("sep", "end"):
        if k in kw:
            s.only(kw[k], s.ev(kw[k]), {"str"}, "print")
    star = [a for a in e.args if isinstance(a, ast.Starred)]
    if star and err:
        raise Refused(e.lineno, "print(*x) to sys.stderr is not supported yet")
    for a in e.args:
        x = a.value if isinstance(a, ast.Starred) else a
        t = s.ev(x)
        s.printable(t, e.lineno, top=not isinstance(a, ast.Starred))
        if isinstance(a, ast.Starred):
            x.elp = s.elem(x, t)
        elif s.lazy(x):
            raise Refused(e.lineno, "printing an iterator is not supported")

    def cg():
        sep = s.g(kw["sep"]) if "sep" in kw else 'S_(" ")'
        end = s.g(kw["end"]) if "end" in kw else 'S_("\\n")'
        if star:
            s.n += 1
            out = f"({{ Str p{s.n} = {sep}; Out o{s.n}{{p{s.n}}}; "
            o, late = f"o{s.n}", sum(s.impure(a) for a in e.args) > 0
            if late:
                # Python evaluates every argument before printing any.
                names = [f"g{s.n}_{i}" for i in range(len(e.args))]
                cs = [s.itcode(a.value) if isinstance(a, ast.Starred) else s.bare(a) for a in e.args]
                cs = [f"list_<{ctype(a.value.elp)}>({c}, {e.lineno})" if isinstance(a, ast.Starred) else c for a, c in zip(e.args, cs)]
                out += " ".join(f"auto {q} = {c};" for q, c in zip(names, cs))
                out += " ".join(f"{o}.{'all' if isinstance(a, ast.Starred) else 'one'}({q}{', ' + str(e.lineno) if isinstance(a, ast.Starred) else ''});" for a, q in zip(e.args, names))
            else:
                out += " ".join(f"{o}.all({s.itcode(a.value)}, {e.lineno});" if isinstance(a, ast.Starred) else f"{o}.one({s.bare(a)});" for a in e.args)
            return out + f" put(out_buf, {end}); None(); }})"
        return s.seq(e.args, [s.bare(a) for a in e.args], lambda *q: f"print_({', '.join([sep, end, 'true' if err else 'false', *q])})")
    e.cg = cg
    return T("none")


def b_len(s, e):
    t, = plain(s, e, 1)
    a = e.args[0]
    if s.lazy(a) and getattr(a, "is_view", None):
        a.nar = None
        e.cg = lambda: f"Int(len_({s.g(getattr(a, 'alias', a).func.value)}))"
        return T("int")
    r = s.dunder(e, a, t, "__len__", [])
    if r:
        return r
    t = s.only(a, t, {"list", "dict", "set", "deque", "tuple", "str", "range"}, "len")
    if t.kinds == {"range"}:
        e.cg = lambda: f"range_len({s.g(a)})"
    elif len(t.kinds) > 1:
        e.cg = lambda: f"std::visit([](auto&& x) {{ {'if constexpr (std::is_same_v<D<decltype(x)>, RangeCur>) return range_len(x); else ' if 'range' in t.kinds else ''}return Int(len_(x)); }}, ({s.g(a)}).v)"
    else:
        e.cg = lambda: f"Int(len_({s.g(a)}))"
    return T("int")


def b_int(s, e):
    if not e.args:
        e.cg = lambda: "Int(0)"
        return T("int")
    ts = plain(s, e, 1, 2, ("base",))
    a = e.args[0]
    if ts[0].kinds & {"obj:bytes", "obj:bytearray"}:
        raise Again(e, "a number from bytes")
    r = s.dunder(e, a, ts[0], "__int__", [])
    if r:
        return r
    t = s.only(a, ts[0], NUM | {"str"}, "int")
    base = e.args[1] if len(e.args) > 1 else kwargs(e).get("base")
    if base is not None:
        s.only(base, s.ev(base), {"int", "bool"}, "rounding")
        s.ob(e, "int", False, "ValueError", f"{ast.unparse(a)} is a number")
        e.cg = lambda: s.seq([a, base], [s.g(a), s.g(base)], lambda x, y: f"int_slow({x}, num({y}), {e.lineno})")
        return T("int")
    if "str" in t.kinds:
        s.ob(e, "int", s.decimal(a) or (isinstance(a, ast.BoolOp) and all(s.decimal(x) or const_int(x) is not None for x in a.values)), "ValueError", f"{ast.unparse(a)} is a whole number")
    elif "float" in t.kinds:
        s.ob(e, "int", False, "ValueError", f"{ast.unparse(a)} is finite")
    e.cg = lambda: f"int_({s.g(a)}, {e.lineno})"
    return T("int")


def b_str(s, e):
    if not e.args:
        e.cg = lambda: "Str()"
        return T("str")
    plain(s, e, 1)
    e.cg = lambda: f"str_({s.bare(e.args[0])})"
    return T("str")


def b_repr(s, e):
    t, = plain(s, e, 1)
    if c := s.named(t):
        if "__str__" in c.methods:
            raise Refused(e.lineno, "repr of a NamedTuple with __str__ is not supported yet")
        return b_str(s, e)
    e.cg = lambda: f"repr_({s.bare(e.args[0])})"
    return T("str")


def b_float(s, e):
    if not e.args:
        e.cg = lambda: "0.0"
        return T("float")
    t, = plain(s, e, 1)
    a = e.args[0]
    r = s.dunder(e, a, t, "__float__", [])
    if r:
        return r
    t = s.only(a, t, NUM | {"str"}, "float")
    if "str" in t.kinds:
        s.ob(e, "float", s.decimal(a), "ValueError", f"{ast.unparse(a)} is a number")
    e.cg = lambda: f"float_({s.g(a)}, {e.lineno})" if len(t.kinds) == 1 else f"una<double>({s.g(a)}, [](auto x) {{ if constexpr (std::is_same_v<decltype(x), Str>) return float_(x, {e.lineno}); else return dbl(x); }})"
    return T("float")


def b_bool(s, e):
    if not e.args:
        e.cg = lambda: "false"
        return T("bool")
    plain(s, e, 1)
    e.cg = lambda: f"truth({s.bare(e.args[0])})"
    return T("bool")


def b_abs(s, e):
    t = plain(s, e, 1)[0]
    r = s.dunder(e, e.args[0], t, "__abs__", [])
    if r:
        return r
    if t.kinds == {"delta"}:
        e.cg = lambda: f"abs_({s.g(e.args[0])})"
        return t
    t = s.only(e.args[0], t, NUM, "abs")
    r = T(*((EXACT | {"float"}) & t.kinds), *({"int"} if t.kinds & {"int", "bool"} else ()))
    e.cg = lambda: f"abs_(num({s.g(e.args[0])}))" if len(t.kinds) == 1 else f"una<{ctype(r)}>({s.g(e.args[0])}, [](auto x) {{ return abs_(num(x)); }})"
    return r


def b_hash(s, e):
    t = plain(s, e, 1)[0]
    s.hashes = True
    e.cg = lambda: f"Int(pyhash({s.g(e.args[0])}, {e.lineno}))"
    return T("int")


def b_ord(s, e):
    s.only(e.args[0], plain(s, e, 1)[0], {"str"}, "ord")
    s.ob(e, "ord", isinstance(e.args[0], ast.Subscript), "TypeError", f"{ast.unparse(e.args[0])} is one character")
    e.cg = lambda: f"ord_({s.g(e.args[0])}, {e.lineno})"
    return T("int")


def b_chr(s, e):
    s.only(e.args[0], plain(s, e, 1)[0], {"int", "bool"}, "chr")
    lo, hi = s.rng(e.args[0])
    s.ob(e, "chr", lo >= 0 and hi < 0x110000, "ValueError", f"{ast.unparse(e.args[0])} is a character code")
    e.cg = lambda: f"chr_(num({s.g(e.args[0])}), {e.lineno})"
    return T("str")


def radix(k):
    def h(s, e):
        s.only(e.args[0], plain(s, e, 1)[0], {"int", "bool"}, "this conversion")
        e.cg = lambda: f"concat(fmt_(num({s.g(e.args[0])}), S_(\"#{k}\"), {e.lineno}))"
        return T("str")
    return h


b_bin, b_hex, b_oct = radix("b"), radix("x"), radix("o")


def b_round(s, e):
    ts = plain(s, e, 1, 2, ("ndigits",))
    if e.keywords:
        e.args, e.keywords = [*e.args, e.keywords[0].value], []
        ts = [*ts, s.ev(e.args[1])]
    r = s.dunder(e, e.args[0], ts[0], "__round__", e.args[1:])
    if r:
        return r
    if len(ts) > 1 and ts[1].kinds == {"none"}:
        e.args, ts = e.args[:1], ts[:1]
    if len(ts) > 1 and "none" in ts[1].kinds:
        raise Refused(e.lineno, "round() to a number of digits that may be None is not supported yet")
    if len(ts) > 1:
        s.only(e.args[1], ts[1], {"int", "bool"}, "rounding")
    t = s.only(e.args[0], ts[0], NUM, "round")
    if t.kinds & EXACT and len(t.kinds) > 1:
        r = T(*({"int" if k == "bool" else k for k in t.kinds} if len(ts) > 1 else {"int"}))
        plain_ = "[](auto x) { if constexpr (requires { num(x); }) return num(x); else return x; }(x)"
        e.cg = lambda: s.seq(e.args, [s.g(x) for x in e.args], lambda x, *n: f"una<{ctype(r)}>({x}, [&](auto x) {{ return round_({plain_}, {'num(' + n[0] + '), ' if n else ''}{e.lineno}); }})")
        return r
    if t.kinds & EXACT:
        e.cg = lambda: f"round_({s.g(e.args[0])}, {'num(' + s.g(e.args[1]) + '), ' if len(ts) > 1 else ''}{e.lineno})"
        return T(*t.kinds) if len(ts) > 1 else T("int")
    if len(ts) == 1 and "float" in t.kinds:
        s.ob(e, "round", False, "ValueError", f"{ast.unparse(e.args[0])} is finite")
    r = T(*({"int" if k == "bool" else k for k in t.kinds} if len(ts) > 1 else {"int"}))
    if len(t.kinds) > 1:
        e.cg = lambda: s.seq(e.args, [s.g(x) for x in e.args], lambda x, *n: f"una<{ctype(r)}>({x}, [&](auto x) {{ return round_(num(x), {'num(' + n[0] + '), ' if n else ''}{e.lineno}); }})")
    else:
        e.cg = lambda: f"round_(num({s.g(e.args[0])}), {'num(' + s.g(e.args[1]) + '), ' if len(ts) > 1 else ''}{e.lineno})"
    return r


def b_pow(s, e):
    if len(e.args) == 2 and not e.keywords:
        if not hasattr(e, "power"):
            e.power = ast.copy_location(ast.BinOp(e.args[0], ast.Pow(), e.args[1]), e)
        t = s.ev(e.power)
        e.cg = e.power.cg
        return t
    ts = plain(s, e, 2, 3)
    for a, t in zip(e.args, ts):
        if not t.kinds & {"int", "bool"} and t.kinds:
            raise Refused(e.lineno, "pow() is only supported on integers")
        s.only(a, t, {"int", "bool"}, "pow()")
    s.ob(e, "pow", s.rng(e.args[1])[0] >= 0 and (len(ts) < 3 or s.rng(e.args[2])[0] > 0), "ValueError", "pow() arguments are in range")
    e.cg = lambda: s.seq(e.args, [f"num({s.g(a)})" for a in e.args], lambda *q: f"ipow{'3' if len(ts) > 2 else ''}({', '.join(q)}, {e.lineno})")
    return T("int")


def b_divmod(s, e):
    a, b = plain(s, e, 2)
    if any(k.startswith("obj:") for k in a.kinds | b.kinds):
        t = s.dunder(e, e.args[0], a, "__divmod__", [e.args[1]])
        if t is not None:
            return t
    if a.kinds == b.kinds == {"delta"}:
        s.ob(e, "zero", False, "ZeroDivisionError", f"{ast.unparse(e.args[1])} is not zero")
        e.cg = lambda: f"({{ Delta a = {s.g(e.args[0])}, b = {s.g(e.args[1])}; Tup<Int, Delta>(t_fdiv(a, b, {e.lineno}), t_mod(a, b, {e.lineno})); }})"
        return tup(s, e, [T("int"), T("delta")])
    if {"float"} in (a.kinds, b.kinds) and a.kinds | b.kinds <= {"int", "bool", "float"}:
        s.ob(e, "zero", False, "ZeroDivisionError", f"{ast.unparse(e.args[1])} is not zero")
        e.cg = lambda: s.seq(e.args, [f"dbl({s.g(x)})" for x in e.args], lambda p, q: f"divmod_({p}, {q}, {e.lineno})")
        return tup(s, e, [T("float"), T("float")])
    if (a.kinds | b.kinds) - {"int", "bool"}:
        x, y = e.args
        if s.impure(x) or s.impure(y):
            raise Again(e, "divmod of values just made")
        if not hasattr(e, "alias"):
            e.alias = ast.Tuple([ast.BinOp(x, op, y) for op in (ast.FloorDiv(), ast.Mod())], ast.Load())
            e.alias.elts[0].sign = e.alias.elts[1].sign = "divmod()"
            for n in (e.alias, *e.alias.elts):
                ast.copy_location(n, e)
        t = s.ev(e.alias)
        e.cg = lambda: s.g(e.alias)
        return t
    lo, hi = s.rng(e.args[1])
    t = s.term(e.args[1])
    s.ob(e, "zero", lo > 0 or hi < 0 or (t and ("ne0", t) in s.st.f), "ZeroDivisionError", f"{ast.unparse(e.args[1])} is not zero")
    r, p = s.fresh(e, "tuple")
    if p.items is None:
        p.items = [T("int"), T("int")]
        ty.bump()
    e.cg = lambda: f"({{ Int a = num({s.g(e.args[0])}); Int b = num({s.g(e.args[1])}); Int q = floordiv<false>(a, b, {e.lineno}); Tup<Int, Int>(q, mod<false>(a, b, {e.lineno})); }})"
    return r


def fn_code(s, key):
    return key.fcode() if key is not None else "Id()"


def key_type(s, key, el, e):
    """Type of key(item), and check that the results can be ordered."""
    if key is None or (isinstance(key, ast.Constant) and key.value is None):
        r = el
    else:
        if (isinstance(key, ast.Name) and (v := s.var_of(key)) is not None and not hasattr(v, "fun") and not getattr(v, "module", None) and not getattr(v, "cls", None) or isinstance(key, ast.Attribute) and isinstance(key.value, ast.Name) and s.var_of(key.value) is not None and not s.is_module(key.value)) and not s.impure(key) and "none" in s.ev(key).kinds:
            raise Again(e, "a key that may be None")
        r = s.apply(key, [el], e, e.args[0] if len(e.args) == 1 else None)
    s.call_lt(r)
    s.ob(e, "order", s.orderable(r, r), "TypeError", f"the items of {ast.unparse(e)[:60]} can be ordered")
    return r


def minmax(is_max):
    def h(s, e):
        kw = kwargs(e)
        if set(kw) - {"key", "default"} or not e.args or any(isinstance(a, ast.Starred) for a in e.args):
            raise Refused(e.lineno, "these min/max arguments are not supported yet")
        key = kw.get("key")
        name = "true" if is_max else "false"
        res = s.result(e)
        if len(e.args) > 1:
            ts = [s.ev(a) for a in e.args]
            for t in ts:
                flow(t, res)
            key_type(s, key, res, e)
            if len(e.args) == 2 and key is None and res.kinds <= {"int"}:
                op = "lt(b, a, 0) ? " if not is_max else "lt(a, b, 0) ? "
                e.cg = lambda: f"({{ auto a_ = {s.gs(e.args[0], res)}; auto b_ = {s.gs(e.args[1], res)}; {'lt(a_, b_, 0)' if is_max else 'lt(b_, a_, 0)'} ? b_ : a_; }})"
                return res
            e.cg = lambda: s.seq(e.args, [s.gs(a, res) for a in e.args], lambda *q: f"(*best<{name}, {ctype(res)}>(arr<{ctype(res)}>({', '.join(q)}), {fn_code(s, key)}, {e.lineno}))")
            return res
        a = e.args[0]
        el = s.elem(a, s.ev(a)) if not dead_iter(s, a) else T()
        if el.kinds:
            key_type(s, key, el, e)
            flow(el, res)
        d = kw.get("default")
        if d is not None:
            flow(s.ev(d), res)
        else:
            L = s.lenterm(a) if not s.lazy(a) else None
            s.ob(e, "empty", bool(L and s.st.range(L)[0] >= 1), "ValueError", f"{ast.unparse(a)} is not empty")
        if not el.kinds:
            if d is None:
                e.never = True
                e.cg = lambda: f"({{ only_empty({s.itcode(a)}, {e.lineno}); fail(E_Value, \"{'max' if is_max else 'min'}() iterable argument is empty\", {e.lineno}); dead<None>({e.lineno}); }})"
                return res
            e.cg = lambda: f"({{ only_empty({s.itcode(a)}, {e.lineno}); {s.gs(d, res)}; }})"
            return res
        what = f'"{"max" if is_max else "min"}() iterable argument is empty"'

        def cg():
            b = f"best<{name}, {ctype(el)}>({s.itcode(a)}, {fn_code(s, key)}, {e.lineno})"
            if d is None:
                return f"co<{ctype(res)}>(some({b}, {what}, E_Value, {e.lineno}))"
            return f"({{ auto o = {b}; o ? co<{ctype(res)}>(*o) : {s.gs(d, res)}; }})"
        e.cg = cg
        return res
    return h


def dead_iter(s, a):
    """Does iterating over a certainly give no items (as far as types show)?"""
    t = s.ev(a)
    try:
        return not s.elem(a, t).kinds
    except Refused:
        raise


b_min, b_max = minmax(False), minmax(True)


def b_sum(s, e):
    plain(s, ast.copy_location(ast.Call(e.func, e.args[1:], e.keywords), e), 0, 1, ("start",))
    a = e.args[0]
    t = s.ev(a)
    init = e.args[1] if len(e.args) > 1 else kwargs(e).get("start")
    if init is not None:
        s.ev(init)
    el = s.elem(a, t)
    if init is not None and init.ty.kinds == {"list"}:
        p = resized(init.ty.p("list"))
        if el.kinds:
            q = el.p("list")
            collapse(q)
            merge(p.e, q.e)
        e.cg = lambda: f"sum_<{ctype(init.ty)}>({s.itcode(a)}, {s.g(init)}, {e.lineno})"
        return init.ty
    if init is not None and init.ty.kinds == {"delta"} and el.kinds == {"delta"}:
        s.ob(e, "range", False, "OverflowError", "the total time is in range")
        e.cg = lambda: f"sum_delta({s.itcode(a)}, {s.g(init)}, {e.lineno})"
        return T("delta")
    if not el.kinds:
        e.cg = lambda: f"({{ only_empty({s.itcode(a)}, {e.lineno}); {s.g(init) if init is not None else 'Int(0)'}; }})"
        return init.ty if init is not None else T("int")
    bad = el.kinds - NUM
    if any(k.startswith("obj:") and {"__add__", "__radd__"} & set(el.p(k).cls.methods) for k in el.kinds) or all(k.startswith("obj:") for k in el.kinds):
        # Adding up objects calls their __add__, so the loop is written out.
        raise Again(e, "sum of members" if all(getattr(el.p(k).cls.node, "plain", None) == "int" for k in el.kinds if k.startswith("obj:")) else "sum of objects")
    if bad:
        if not el.kinds & NUM and init is None:
            # Only an empty collection has a sum.
            s.ob(e, "type", False, "TypeError", f"{ast.unparse(a)[:60]} is empty")
            e.cg = lambda: f"no_sum({s.itcode(a)}, {e.lineno})"
            return T("int")
        if not el.kinds & NUM:
            raise Refused(e.lineno, f"summing {' or '.join(sorted(bad))} values is not supported")
        s.ob(e, "type", False, "TypeError", f"every item of {ast.unparse(a)[:60]} is a number")
    start = init.ty.kinds if init is not None else {"int"}
    start = s.only(init, init.ty, NUM, "sum").kinds if init is not None else start
    kinds = (el.kinds & NUM | start) - {"bool"}
    if len(kinds - {"int"}) > 1:
        raise Again(e, "sum of a mix")
    # An empty or all-integer sum stays an integer in Python.
    r = T(*kinds, "int") if start & {"int", "bool"} or not kinds else T(*(kinds - {"int"}))
    L = s.lenterm(a) if not s.lazy(a) else None
    if len(el.kinds & NUM) == 1 and L and s.st.range(L)[0] >= 1:
        r = T(*(kinds - {"int"} or {"int"}))
    e.sumt = getattr(e, "sumt", None) or T()
    flow(r, e.sumt)
    r = e.sumt
    item = ctype(el)
    src = lambda: s.itcode(a) if not bad else f"map_([&](auto&& x) {{ return want<{ctype(el.view(NUM))}>(x, {e.lineno}); }}, cur({s.itcode(a)}, {e.lineno}))"
    def cg():
        return f"sum_<{ctype(r)}>({src()}, {s.g(init) if init is not None else 'Int(0)'}, {e.lineno})"
    e.cg = cg
    return r


def anyall(n):
    def h(s, e):
        plain(s, e, 1)
        s.elem(e.args[0], e.args[0].ty)
        e.cg = lambda: f"{n}_({s.itcode(e.args[0])}, {e.lineno})"
        return T("bool")
    return h


b_any, b_all = anyall("any"), anyall("all")


def b_sorted(s, e):
    kw = kwargs(e)
    plain(s, e, 1, 1, ("key", "reverse"))
    a = e.args[0]
    el = s.elem(a, a.ty)
    t, p = s.fresh(e, "list")
    p = resized(p)
    flow(el, p.e)
    if el.kinds:
        key_type(s, kw.get("key"), p.e, e)
    if "reverse" in kw:
        s.ev(kw["reverse"])
    e.cg = lambda: f"sorted_<{ctype(p.e)}>({s.itcode(a)}, {fn_code(s, kw.get('key')) if el.kinds else 'Id()'}, {s.truth(kw['reverse']) if 'reverse' in kw else 'false'}, {e.lineno})"
    return t


def b_reversed(s, e):
    t, = plain(s, e, 1)
    a = e.args[0]
    r = s.dunder(e, a, t, "__reversed__", [])
    if r:
        e.lazy = getattr(e.dun, "lazy", False)
        return r
    if s.lazy(a) and not getattr(a, "is_view", None):
        raise Refused(e.lineno, "reversing an iterator is not supported")
    t = s.only(a, t, {"list", "tuple", "deque", "dict", "str", "range", "iter"}, "reversed")
    el = s.elem(a, t)
    if t.kinds == {"range"}:
        e.cg = lambda: f"rev_range({s.g(a)})"
    else:
        e.cg = lambda: f"rev_<{ctype(el)}>({s.itcode(a)}, {e.lineno})"
    e.ty_ = lazy(e, s, el)
    return holds(s, e)


def b_enumerate(s, e):
    plain(s, e, 1, 2, ("start",))
    a = e.args[0]
    el = s.elem(a, a.ty)
    start = e.args[1] if len(e.args) > 1 else kwargs(e).get("start")
    if start is not None:
        s.only(start, s.ev(start), {"int", "bool"}, "enumerate")
    pair = tup(s, e, [T("int"), el])
    e.cg = lambda: f"enum_(cur({s.itcode(a)}, {e.lineno}), {'num(' + s.g(start) + ')' if start is not None else 'Int(0)'})"
    e.ty_ = lazy(e, s, pair)
    return holds(s, e)


def tup(s, e, ts, slot="pair"):
    """A tuple type owned by expression e."""
    if not hasattr(e, slot):
        t = T()
        p = P("tuple")
        p.items = [T() for _ in ts]
        t.ks["tuple"] = p
        setattr(e, slot, t)
        ty.bump()
    t = getattr(e, slot)
    items = t.p("tuple").items
    if items is not None:
        for a, b in zip(ts, items):
            flow(a, b)
        if not all(a.kinds for a in ts):
            return T()
    return t


def b_zip(s, e):
    if e.keywords and [k.arg for k in e.keywords] != ["strict"]:
        raise Refused(e.lineno, "these zip arguments are not supported yet")
    strict = e.keywords and e.keywords[0].value
    if strict and not (isinstance(strict, ast.Constant) and isinstance(strict.value, bool)):
        raise Refused(e.lineno, "zip(strict=...) is only supported with True or False")
    strict = strict and strict.value and len(e.args) > 1
    if strict and any(isinstance(a, ast.Starred) for a in e.args):
        raise Refused(e.lineno, "zip(*x, strict=True) is not supported yet")
    if len(e.args) == 1 and isinstance(e.args[0], ast.Starred):
        a = e.args[0].value
        row = s.elem(a, s.ev(a))
        if not hasattr(e, "row"):
            e.row = ast.copy_location(Row("row", ast.Load()), e)
            e.out, q = s.fresh(e, "tuple")
        e.row.cg, e.row.nar = (lambda: "y"), None
        if row.kinds:
            flow(s.elem(e.row, row), e.out.p("tuple").e)
        el = e.out.p("tuple").e
        e.cg = lambda: f"star_zip<{ctype(el)}>({s.itcode(a)}, {e.lineno})"
        return lazy(e, s, e.out if el.kinds else T())
    els = [s.elem(a, s.ev(a)) for a in e.args]
    pair = tup(s, e, els)
    e.cg = lambda: s.seq(e.args, [f"cur({s.itcode(a)}, {e.lineno})" for a in e.args], lambda *q: f"zip_({', '.join(q)})")
    if strict:
        inner = e.cg
        e.cg = lambda: f"zip_strict({inner()}, {e.lineno})"
    e.ty_ = lazy(e, s, pair)
    return holds(s, e)


class Row(ast.Name):
    d = None


def b_map(s, e):
    if len(e.args) != 2:
        raise Refused(e.lineno, "map() is only supported with one sequence")
    a = e.args[1]
    el = s.elem(a, s.ev(a))
    if not el.kinds:
        e.cg = lambda: f"({{ only_empty({s.itcode(a)}, {e.lineno}); mk<List<None>>(); }})"
        return lazy(e, s, T())
    r = s.apply(e.args[0], [el], e, a)
    e.cg = lambda: f"map_({kept(e.args[0].fcode())}, cur({s.itcode(a)}, {e.lineno}))"
    e.ty_ = lazy(e, s, r)
    return holds(s, e)


def b_filter(s, e):
    a = e.args[1]
    el = s.elem(a, s.ev(a))
    f = e.args[0]
    none = isinstance(f, ast.Constant) and f.value is None
    if not none and el.kinds:
        s.apply(f, [el], e, a)
    out = el
    if none and "none" in el.kinds:
        e.kept = getattr(e, "kept", None) or T()
        flow(el.view(el.kinds - {"none"}), e.kept)
        out = e.kept
    if not el.kinds:
        e.cg = lambda: f"({{ only_empty({s.itcode(a)}, {e.lineno}); mk<List<None>>(); }})"
        return lazy(e, s, T())
    test = lambda: "truth(x)" if none else f"truth({f.fcode()}(x))"
    e.cg = lambda: f"gen<{ctype(out)}>(cur({s.itcode(a)}, {e.lineno}), " + kept(f"[&](auto&& x) -> std::optional<{ctype(out)}> {{ if (!{test()}) return {{}}; return co<{ctype(out)}>(x); }}") + ")"
    e.ty_ = lazy(e, s, out)
    return holds(s, e)


def b_range(s, e):
    for a, t in zip(e.args, plain(s, e, 1, 3)):
        s.only(a, t, {"int", "bool"}, "range")
    if len(e.args) == 3:
        lo, hi = s.rng(e.args[2])
        s.ob(e, "step", lo > 0 or hi < 0, "ValueError", f"{ast.unparse(e.args[2])} is not zero")

    def cg():
        c = [f"num({s.g(a)})" for a in e.args]
        c = ["Int(0)"] * (len(c) == 1) + c
        c += ["Int(1)"] * (3 - len(c))
        return s.seq(e.args, c, lambda *q: f"range_({', '.join(q)}, {e.lineno})") if len(e.args) == 3 else f"range_({', '.join(c)}, {e.lineno})"
    e.cg = cg
    return T("range")


def make(kind, cfn):
    def h(s, e):
        t, p = s.fresh(e, kind)
        if not e.args:
            if kind == "tuple" and p.items is None and not p.e.kinds:
                p.items = []
            p.n = 0 if not hasattr(e, "sized") and kind == "list" else p.n
            e.sized = True
            e.cg = lambda: f"mk<{ctype(t)[4:-1]}>()" if kind != "tuple" else f"{ctype(t)}{{}}"
            return t
        plain(s, e, 1)
        a = e.args[0]
        el = s.elem(a, a.ty)
        if kind == "list":
            p = resized(p)
        flow(el, p.e)
        e.cg = lambda: f"{cfn}<{ctype(p.e)}>({s.itcode(a)}, {e.lineno})"
        if s.final and kind == "list" and not s.lazy(a):
            pass
        return t
    return h


b_list, b_tuple, b_set = make("list", "list_"), make("tuple", "tuple_"), make("set", "set_")


def b_frozenset(s, e):
    t = b_set(s, e)
    inner = e.cg
    e.cg = lambda: f"({{ auto f = {inner()}; f->mode = 4; f; }})"
    return t


def pairs(s, e, a, k, v):
    """Flow the pairs of iterable a into key and value types."""
    if any(k.startswith("obj:") and {"keys", "__getitem__"} <= set(s.ev(a).p(k).cls.methods) for k in s.ev(a).kinds):
        raise Again(a, "a dict from an object")
    s.stored(a, s.ev(a))
    el = s.elem(a, a.ty)
    if not el.kinds:
        return
    if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and not e.keywords and el.kinds <= {"tuple", "list", "str"} and (el.kinds != {"tuple"} or el.p("tuple").items is None):
        raise Again(e, "pairs of any length")
    if len(el.kinds) != 1 or not el.kinds <= {"tuple", "list"}:
        if "dict" in a.ty.kinds and len(a.ty.kinds) > 1 and isinstance(e, ast.Call) and len(e.args) == 1 and not e.keywords:
            raise Again(e, "a dict or pairs")
        raise Refused(e.lineno, "building a dict from these items is not supported yet")
    p = el.p(next(iter(el.kinds)))
    items = p.items if p.kind == "tuple" else p.shape
    if items is None or len(items) != 2:
        raise Refused(e.lineno, "building a dict needs pairs")
    flow(items[0], k), flow(items[1], v)


def b_dict(s, e):
    t, p = s.fresh(e, "dict")
    if len(e.args) > 1 or any(k.arg is None for k in e.keywords):
        raise Refused(e.lineno, "these dict arguments are not supported yet")
    if len(e.args) == 1 and not e.keywords and "dict" in (q := s.ev(e.args[0])).kinds and q.kinds - {"dict", "none"}:
        return s.whole(e, e.args[0], q, "dict")  # a dictionary, or pairs
    for a in e.args:
        q = s.ev(a)
        if "dict" in q.kinds and q.kinds <= {"dict", "none"}:
            q = s.only(a, q, {"dict"}, "dict()")
            flow(q.p("dict").k, p.k), flow(q.p("dict").v, p.v)
        else:
            pairs(s, e, a, p.k, p.v)
    for k in e.keywords:
        flow(T("str"), p.k), flow(s.ev(k.value), p.v)

    def cg():
        c = f"dict_<{ctype(p.k)}, {ctype(p.v)}>({s.itcode(e.args[0])}, {e.lineno})" if e.args else f"mk<{ctype(t)[4:-1]}>()"
        if e.keywords:
            c = f"({{ auto r = {c}; " + " ".join(f"r->set(co<{ctype(p.k)}>(S_(\"{k.arg}\")), {s.gs(k.value, p.v)});" for k in e.keywords) + " r; })"
        return c
    e.cg = cg
    return t


def fromkeys(s, e):
    ts = plain(s, e, 1, 2)
    t, p = s.fresh(e, "dict")
    flow(s.elem(e.args[0], ts[0]), p.k), flow(ts[1] if len(ts) > 1 else T("none"), p.v)
    e.cg = lambda: f"({{ auto r = mk<{ctype(t)[4:-1]}>(); auto v = {s.gs(e.args[1], p.v) if len(ts) > 1 else 'co<' + ctype(p.v) + '>(None())'}; each({s.itcode(e.args[0])}, {e.lineno}, [&](auto&& k) {{ r->set(co<{ctype(p.k)}>(k), v); return true; }}); r; }})"
    return t


def b_iter(s, e):
    plain(s, e, 1)
    a = e.args[0]
    el = s.elem(a, a.ty)
    e.cg = lambda: f"cur({s.itcode(a)}, {e.lineno})"
    e.ty_ = lazy(e, s, el)
    return holds(s, e)


def b_next(s, e):
    ts = plain(s, e, 1, 2)
    a = e.args[0]
    if len(ts) == 1:
        t = s.dunder(e, a, ts[0], "__next__", [])
        if t is not None:
            return t
    elif all(k.startswith("obj:") for k in ts[0].kinds) and ts[0].kinds:
        raise Again(e, "a default for the next item")
    if ts[0].kinds != {"iter"}:
        raise Refused(e.lineno, "next() needs an iterator")
    el = ts[0].p("iter").e
    res = s.result(e)
    flow(el, res)
    if len(ts) > 1:
        flow(ts[1], res)
    else:
        src = a.args[0] if isinstance(a, ast.Call) and isinstance(a.func, ast.Name) and a.func.id == "iter" and a.func.d is None else None
        L = s.lenterm(src) if src is not None and not s.lazy(src) else None
        s.ob(e, "next", bool(L and s.st.range(L)[0] >= 1), "StopIteration", f"{ast.unparse(a)} has another item")
    if not el.kinds:
        if len(ts) == 1:
            e.never = True
        e.cg = lambda: f"({{ only_empty({s.g(a)}, {e.lineno}); {s.gs(e.args[1], res) if len(ts) > 1 else f'fail(E_StopIter, {chr(34) * 2}, {e.lineno}); dead<None>({e.lineno})'}; }})"
        return res

    def cg():
        n = f"next_<{ctype(el)}>({s.g(a)}, {e.lineno})"
        if len(ts) == 1:
            return f"some({n}, \"\", E_StopIter, {e.lineno})"
        return f"({{ auto o = {n}; o ? co<{ctype(res)}>(*o) : {s.gs(e.args[1], res)}; }})"
    e.cg = cg
    return res


BUILTIN_KINDS = {"complex": {"complex"}, "date$": {"date", "dtm"}, "datetime$": {"dtm"}, "timedelta$": {"delta"}, "Decimal": {"dec"}, "Fraction": {"frac"}, "int": {"int", "bool"}, "str": {"str"}, "bool": {"bool"}, "float": {"float"}, "list": {"list"}, "tuple": {"tuple"}, "dict": {"dict"}, "set": {"set"}}


def b_type(s, e):
    t, = plain(s, e, 1)
    if t.kinds & {"iter", "func", "pat", "match", "range", "cls"} or "tuple" in t.kinds and t.p("tuple").names:
        raise Refused(e.lineno, "the type of this value is not supported yet")
    e.cg = lambda: f"Cls{{fullname_({s.g(e.args[0])})}}"
    return s.class_value(e, [k[4:] if k.startswith("obj:") else {"none": "NoneType", "dec": "Decimal", "frac": "Fraction"}.get(k, k) for k in t.kinds])


def accepts(c, e):
    """Whether the constructor of c takes the arguments of this call."""
    init = c.methods.get("__init__")
    if init is None and not c.data:
        return not e.args and not e.keywords
    if init is not None:
        a = init.node.args
        ps, low, only = [p.arg for p in a.args[1:]], len(a.defaults), dict(zip([p.arg for p in a.kwonlyargs], a.kw_defaults))
        more, anything = a.vararg is not None, a.kwarg is not None
    else:
        ps = [n for n, _ in c.order if n not in c.hide["init"]]
        only, more, anything = {n: d for n, d in c.order if n in c.kwonly}, False, False
        ps = [n for n in ps if n not in only]
        low = sum(d is not None for n, d in c.order if n in ps)
    given = ps[:len(e.args)] + [k.arg for k in e.keywords]
    return (more or len(e.args) <= len(ps)) and len(set(given)) == len(given) and (anything or set(given) <= {*ps, *only}) and set(ps[:len(ps) - low]) <= set(given) and all(d is not None or p in given for p, d in only.items())


def class_call(s, e, t):
    """Call a class that is only known when the program runs."""
    names = sorted(n for n in t.p("cls").fs)
    e.made = getattr(e, "made", {})
    e.ordered = True  # each class computes its own copy of the arguments
    res = s.result(e)
    for a in [*e.args, *(k.value for k in e.keywords)]:
        s.ev(a.value if isinstance(a, ast.Starred) else a)
    for n in names:
        if n in BUILTIN_KINDS and "b_" + n in globals():
            if n not in e.made:
                e.made[n] = ast.copy_location(ast.Call(ast.copy_location(ast.Name(n, ast.Load()), e), again(e.args), again(e.keywords)), e)
                e.made[n].func.d = None
            flow(s.ev(e.made[n]), res)
            continue
        find = next((f for f in s.r.funs.values() if f.name == n + "$by_value"), None)
        if find is not None and len(e.args) == 1 and not e.keywords and not isinstance(e.args[0], ast.Starred):
            # An enumeration gives the member with this value.
            if n not in e.made:
                e.made[n] = ast.copy_location(ast.Call(e.func, again(e.args), []), e)
            flow(s.call_fun(e.made[n], find, positional(s, e.made[n], find), []), res)
            continue
        if n not in s.classes or find is not None:
            raise Refused(e.lineno, f"calling the class {n} through a variable is not supported yet")
        if any(isinstance(a, ast.Starred) for a in e.args):
            if "__init__" not in s.classes[n].methods:
                raise Refused(e.lineno, "* arguments for a class held in a variable are not supported yet")
        elif not accepts(s.classes[n], e):
            s.ob(e, f"arity {n}", False, "TypeError", f"{n} takes these arguments")
            e.made[n] = None
            continue
        if n not in e.made:
            e.made[n] = ast.copy_location(ast.Call(e.func, again(e.args), again(e.keywords)), e)
        e.made[n].stars = []
        flow(construct(s, e.made[n], s.classes[n]), res)
        held_stars(e.made[n])

    def cg():
        out = f"dead<{ctype(res)}>({e.lineno})"
        for n in reversed(names):
            if e.made[n] is None:
                out = f"(eq(c.name, S_({full_(n)})) ? (fail(E_Type, \"{n}.__init__() got the wrong arguments\", {e.lineno}), dead<{ctype(res)}>({e.lineno})) : {out})"
                continue
            out = f"(eq(c.name, S_({full_(n)})) ? co<{ctype(res)}>({e.made[n].cg()}) : {out})"
        return f"({{ Cls c = {s.g(e.func)}; {out}; }})"
    e.cg = cg
    return res


def has_attribute(s, e):
    """hasattr(x, "name") with a constant name: the class of x gives the answer."""
    x, key = e.args[:2]
    t = s.ev(x)
    if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
        raise Refused(e.lineno, "hasattr with a name that the program computes is not supported yet")
    if t.kinds == {"func"} and not key.value.startswith("__"):
        raise Again(e, f"note:{key.value}")
    if any(not k.startswith("obj:") and k not in PLAIN_TYPES for k in t.kinds):
        raise Refused(e.lineno, "hasattr of this value is not supported yet")

    def has(k):
        if not k.startswith("obj:"):
            return hasattr(PLAIN_TYPES[k], key.value)
        c = t.p(k).cls
        if "__getattr__" in c.methods or key.value.startswith("__"):
            raise Refused(e.lineno, "hasattr is not supported here yet")
        return key.value in {*c.sure, *c.fields, *c.methods, *c.props, *s.module.class_attributes.get(c.name.split("$")[0], ())}
    def known(slot):
        k = s.arm_kind
        yes = has(k)
        if yes and k.startswith("obj:") and key.value in getattr(t.p(k).cls.node, "late", ()):
            from infer import IsSet
            return IsSet(ast.copy_location(Native(key.value, ast.Load()), e), [slot], [])
        return ast.Constant(yes)
    return s.arms(e, x, t, known)


PLAIN_TYPES = {"int": int, "bool": bool, "float": float, "str": str, "list": list, "dict": dict, "set": set, "none": type(None)}


def b_hasattr(s, e):
    if len(e.args) != 2 or e.keywords:
        raise Refused(e.lineno, "hasattr() takes a value and a name")
    return has_attribute(s, e)


def b_isinstance(s, e):
    x = e.args[0]
    t = s.ev(x)
    k = e.args[1]
    nothing = lambda n: isinstance(n, ast.Constant) and n.value is None or isinstance(n, ast.Call) and ast.unparse(n) in ("type(None)", "native_type(None)") or isinstance(n, ast.Name) and n.id == "NoneType"
    names = ["NoneType" if nothing(n) else n.id for n in (k.elts if isinstance(k, ast.Tuple) else [k]) if isinstance(n, ast.Name) or nothing(n)]
    if isinstance(k, ast.Tuple) and len(names) < len(k.elts):
        raise Refused(e.lineno, "this isinstance check is not supported yet")
    known = BUILTIN_KINDS | {"NoneType": {"none"}, "frozenset": {"set"}}
    if names and all(n in s.excs for n in names) and "exc" in t.kinds:
        e.isin, e.by_value = {"exc"}, True
        e.cg = lambda: f"([](const auto& x) {{ return is_exc(x, {{{', '.join(s.excs[n] for n in names)}}}); }})({s.g(x)})"
        return T("bool")
    if len(names) == 1 and names[0] not in known and names[0] not in s.classes and k.d is not None or isinstance(k, (ast.Subscript, ast.Attribute, ast.Call)) and "NoneType" not in names:
        # The class is only known when the program runs.
        u = s.only(k, s.ev(k), {"cls", "tuple"}, "isinstance")
        found = lambda: sorted(set().union(*(v.p("cls").fs for v in ([u] if "cls" in u.kinds else []) + (u.p("tuple").items or [u.p("tuple").e] if "tuple" in u.kinds else []) if "cls" in v.kinds)))
        if "tuple" in u.kinds and any(v.kinds - {"cls"} for v in u.p("tuple").items or [u.p("tuple").e]):
            raise Refused(e.lineno, "this isinstance check is not supported yet")
        subs = lambda: {c: set(t.kinds) if c == "object" else {"obj:" + n for n in s.module.subs.get(c, [c])} if c in s.classes else known.get(c, {"?"}) for c in found()}
        e.isin, e.by_value = set().union(*subs().values()), True

        def cg():
            parts = []
            for c, ks in subs().items():
                cs = [ctype(x.ty.view({q})) for q in sorted(x.ty.kinds & ks)] + (["bool"] if "bool" in x.ty.kinds & ks else [])
                if cs:
                    parts.append(f"(eq(c.name, S_({full_(c)})) && isk<D<decltype(x)>, {', '.join(cs)}>(x))")
            return f"([&](const auto& x, const auto& k) -> bool {{ return any_class(k, [&](const Cls& c) -> bool {{ return {' || '.join(parts) or 'false'}; }}); }})({s.g(x)}, {s.g(k)})"
        e.cg = cg
        return T("bool")
    if any(s.classes[n].named for n in names if n in s.classes) and "tuple" in t.kinds:
        have = t.p("tuple").names
        if not have or have.owner is None or "tuple" in names:
            raise Refused(e.lineno, "isinstance with a NamedTuple among other tuples is not supported yet")
        names = ["tuple" if n == have.owner.name else n for n in names]
    if not names or any(n not in known and n not in s.classes for n in names):
        raise Refused(e.lineno, "this isinstance check is not supported yet")
    e.isin = set().union(*(known.get(n) or ({"set"} if n == "frozenset" else {"obj:" + n}) for n in names))
    one = {"set", "frozenset"} & set(names)
    if len(one) == 1 and "set" in t.kinds:
        # Whether a set is frozen is part of the value, not of its type here, unless the program only makes one of the two.
        if not hasattr(s.module, "set_kinds"):
            s.module.set_kinds = {"frozenset" for n in ast.walk(s.module) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "frozenset"} | {"set" for n in ast.walk(s.module) if isinstance(n, (ast.Set, ast.SetComp)) or isinstance(n, ast.Name) and n.id == "set" and not isinstance(n.ctx, ast.Store) or isinstance(n, ast.Attribute) and n.attr in ("keys", "items")}
        if s.module.set_kinds <= one:
            pass
        elif not s.module.set_kinds & one:
            e.isin -= {"set"}
        else:
            e.by_value = True

            def cg():
                cs = [ctype(x.ty.view({q})) for q in sorted(x.ty.kinds & e.isin - {"set"})] + (["bool"] if "bool" in x.ty.kinds & e.isin else [])
                return f"([&](const auto& q) {{ return {f'isof<{chr(44).join(cs)}>(q) || ' if cs else ''}frozen_is<{'true' if 'frozenset' in one else 'false'}>(q); }})({s.g(x)})"
            e.cg = cg
            return T("bool")
    e.isin |= {k for k in t.kinds if k.startswith("obj:") and getattr(t.p(k).cls.node, "plain", None) in names}
    if "tuple" in names:
        e.isin |= {k for k in t.kinds if k.startswith("obj:") and "astuple_" in t.p(k).cls.methods}
    if getattr(e, "exact", False) and "bool" not in names:
        e.isin -= {"bool"}

    def cg():
        cs = [ctype(x.ty.view({q})) for q in x.ty.kinds & e.isin]
        cs += ["bool"] if "bool" in x.ty.kinds & e.isin else []
        if not cs:
            return f"((void){s.g(x)}, false)"
        return f"isof<{', '.join(cs)}>({s.g(x)})"
    e.cg = cg
    return T("bool")


def b_input(s, e):
    for a in e.args:
        s.ev(a)
    s.ob(e, "eof", False, "EOFError", "there is another input line")
    e.cg = lambda: (f"(write_(str_({s.g(e.args[0])})), input_({e.lineno}))" if e.args else f"input_({e.lineno})")
    return T("str")


def b_id(s, e):
    plain(s, e, 1)
    e.cg = lambda: f"id_({s.g(e.args[0])}, {e.lineno})"
    return T("int")


def b_callable(s, e):
    t, = plain(s, e, 1)
    can = {k for k in t.kinds if k in ("func", "cls") or k.startswith("obj:") and "__call__" in t.p(k).cls.methods}
    x = e.args[0]
    if not can or can == t.kinds:
        e.cg = lambda: f"((void){s.g(x)}, {'true' if can else 'false'})"
    else:
        e.cg = lambda: f"([](const auto& x) {{ return isk<D<decltype(x)>, {', '.join(ctype(t.view({k})) for k in sorted(can))}>(x); }})({s.g(x)})"
    return T("bool")


def b_getattr(s, e):
    """getattr(x, "name", default), where only some of the types of x have the attribute."""
    if len(e.args) != 3 or e.keywords or not isinstance(e.args[1], ast.Constant) or not isinstance(e.args[1].value, str):
        raise Refused(e.lineno, "getattr() with this name is not supported yet")
    x, name, d = e.args[0], e.args[1].value, e.args[2]
    t = s.ev(x)
    s.ev(d)
    if t.kinds == {"func"} and not name.startswith("__") and isinstance(x, ast.Name):
        raise Again(e, f"note:{name}")
    has = {k for k in t.kinds if k.startswith("obj:") and (name in t.p(k).cls.sure or name in t.p(k).cls.fields or name in t.p(k).cls.props)}
    if t.kinds - has - {"none"} and any(k == "exc" and name in ("args", "msg", "code", "value", "errno", "name", "strerror", "filename", "with_traceback", "add_note", "lineno", "offset", "text", "reason", "obj", "start", "end", "doc", "pos", "colno", "pattern") or k != "exc" and k in real_ and hasattr(real_[k], name) or not k.startswith("obj:") and k != "exc" and k not in real_ or k.startswith("obj:") and name in t.p(k).cls.methods for k in t.kinds - has - {"none"}):
        raise Refused(e.lineno, "getattr() on these types is not supported yet")
    late = any(name in getattr(t.p(k).cls.node, "late", ()) for k in has)
    if late and (s.impure(x) or t.kinds != has or s.impure(d)):
        raise Refused(e.lineno, "getattr() for an attribute that may be missing is not supported yet")
    if any(k.startswith("obj:") and name in s.module.class_attributes.get(k[4:].split("$")[0], ()) for k in t.kinds - has):
        raise Refused(e.lineno, "getattr() for an attribute of the class is not supported yet")
    kinds = (sorted(has), len(has) == len(t.kinds))
    if getattr(e, "which", None) != kinds:
        e.which = kinds
        read = lambda y: ast.copy_location(ast.Attribute(y, name, ast.Load()), e)
        if not has:
            e.alias = d
        elif late:
            test = ast.copy_location(ast.Call(ast.copy_location(Native("hasattr", ast.Load()), e), [x, e.args[1]], []), e)
            e.alias = ast.copy_location(ast.IfExp(test, read(again(x)), d), e)
        elif len(has) == len(t.kinds):
            e.alias = read(x)
        elif t.kinds == has | {"none"} and not s.impure(x) and not s.impure(d) and not s.fails(d):
            test = ast.copy_location(ast.Compare(x, [ast.IsNot()], [ast.copy_location(ast.Constant(None), e)]), e)
            e.alias = ast.copy_location(ast.IfExp(test, read(again(x)), d), e)
        elif isinstance(x, ast.Name) and not s.impure(d):
            names = [k[4:] for k in sorted(has)]
            who = ast.copy_location(ast.Tuple([ast.copy_location(ast.Name(n, ast.Load()), e) for n in names], ast.Load()), e)
            for n in who.elts:
                n.d = None
            test = ast.copy_location(ast.Call(ast.copy_location(Native("isinstance", ast.Load()), e), [again(x), who], []), e)
            e.alias = ast.copy_location(ast.IfExp(test, read(again(x)), d), e)
        else:
            e.alias = None
    if e.alias is None:
        raise Refused(e.lineno, "getattr() on these types is not supported yet")
    r = s.ev(e.alias)
    e.cg = lambda: s.g(e.alias) if has or not s.impure(x) else f"({{ (void){s.g(x)}; {s.g(d)}; }})"
    return r


def b_issubclass(s, e):
    names = [x.id if isinstance(x, ast.Name) else None for x in [e.args[0], *(e.args[1].elts if isinstance(e.args[1], ast.Tuple) else e.args[1:])]]
    if not all(n in s.classes or n in s.excs for n in names):
        raise Refused(e.lineno, "issubclass() is only supported on classes of the program")

    def under(a, b):
        return a == b or a in s.module.subs.get(b, ()) or a in s.parent and under(s.parent[a], b)
    yes = any(under(names[0], b) for b in names[1:])
    e.pure, e.cg = True, lambda: "true" if yes else "false"
    return T("bool")


def b_format(s, e):
    if not hasattr(e, "js"):
        e.js = ast.copy_location(ast.JoinedStr([ast.FormattedValue(e.args[0], -1, ast.JoinedStr([e.args[1] if isinstance(e.args[1], ast.Constant) else ast.FormattedValue(e.args[1], -1, None)] if len(e.args) > 1 else []))]), e)
    t = s.ev(e.js)
    e.cg = lambda: s.g(e.js)
    return t


def stop(s, e):
    for a in e.args:
        flow(s.ev(a), s.exits)
    if not e.args:
        flow(T("none"), s.exits)
    e.never = True
    e.cg = lambda: f"exit_({s.g(e.args[0]) if e.args else 'None()'}, {e.lineno})"
    return T("none")


b_exit = b_quit = stop


# ----- streams -----
def stream(s, e, name, m):
    ts = plain(s, e, 0, 1)
    if name == "sys.stdin" and m in ("$read", "$reconfigure"):
        s.f.effects.add((STDIN, "any"))
        e.cg = lambda: f"(stdin_.bad = {e.args[0].value}, {'read_(' + str(e.lineno) + ')' if m == '$read' else 'None()'})"
        return T("str" if m == "$read" else "none")
    if name == "sys.stdin" and not ts:
        s.f.effects.add((STDIN, "any"))
        if m == "read":
            e.cg = lambda: f"read_({e.lineno})"
            return T("str")
        if m == "readline":
            e.cg = lambda: f"readline_({e.lineno})"
            return T("str")
        if m == "readlines":
            t, p = s.fresh(e, "list")
            resized(p)
            flow(T("str"), p.e)
            e.cg = lambda: f"list_<Str>(StdinCur{{{e.lineno}, Str()}}, {e.lineno})"
            return t
    if name in ("sys.stdout", "sys.stderr") and m == "write" and ts:
        s.only(e.args[0], ts[0], {"str"}, "write")
        e.cg = lambda: f"write_({s.g(e.args[0])})" if name == "sys.stdout" else f"(print_(Str(), Str(), true, {s.g(e.args[0])}), Int(0))"
        return T("int")
    if name in ("sys.stdout", "sys.stderr") and m == "flush":
        e.cg = lambda: "(flush_out(), None())"
        return T("none")
    raise Refused(e.lineno, f"{name}.{m} is not supported yet")


STDIN = P("file")


# ----- library functions -----
def reaches(t, busy=()):
    """Whether a value of type t can hold an object of a user class."""
    t = t.find()
    if t in busy:
        return False
    parts = [x for p in t.ks.values() if p is not None for x in [p.find().e, p.find().k, p.find().vals, *(p.find().items or ()), *(p.find().shape or ())] if x is not None]
    return any(k.startswith("obj:") for k in t.kinds) or any(reaches(x, busy + (t,)) for x in parts)


def still(t, busy=()):
    """Whether the objects in a value of type t are only members of enumerations and named tuples of such values."""
    t = t.find()
    if t in busy:
        return True
    for k in t.kinds:
        if k.startswith("obj:"):
            c = t.p(k).cls
            if not (getattr(c.node, "enum", None) or getattr(c.node, "plain", None) or "astuple_" in c.methods and all(still(x, busy + (t,)) for x in c.fields.values())):
                return False
        elif t.ks[k] is not None:
            p = t.p(k)
            if not all(still(x, busy + (t,)) for x in [p.e, p.k, p.vals, *(p.items or ()), *(p.shape or ())] if x is not None):
                return False
    return True


def taken_apart(s, L, x, t, named, busy=()):
    """Python text for dataclasses.asdict or astuple of x, which has type t."""
    t = t.find()
    if t in busy:
        raise Refused(L, "dataclasses.asdict of a class that contains itself is not supported yet")
    busy += (t,)
    v = f"v{len(busy)}_"
    down = lambda x, t: taken_apart(s, L, x, t, named, busy)
    if len(t.kinds - {"none"}) != 1:
        if reaches(t):
            raise Refused(L, "dataclasses.asdict with a field of several types is not supported yet")
        return x
    k = next(iter(t.kinds - {"none"}))
    if k.startswith("obj:"):
        c = t.p(k).cls
        if not c.data or c.named or "astuple_" in c.methods:
            if not still(t):
                raise Refused(L, "dataclasses.asdict with other objects is not supported yet")
            return x
        parts = [(n, down(f"{x}.{n}", c.fields[n])) for n, _ in c.order if n.removesuffix("_kept") + "_make" not in c.methods and n not in getattr(c.node, "init_vars", ())]
        code = "{" + ", ".join(f"{n!r}: {y}" for n, y in parts) + "}" if named else "(" + "".join(f"{y}, " for _, y in parts) + ")"
    elif k not in ("list", "tuple", "dict", "set", "deque"):
        return x
    else:
        p = t.p(k)
        if k == "tuple" and p.items is not None:
            code = "(" + "".join(down(f"{x}[{i}]", y) + ", " for i, y in enumerate(p.items)) + ")" if reaches(t) and not p.names else x
        elif k == "tuple":
            code = f"tuple([{down(v, p.e)} for {v} in {x}])"
        elif k == "list":
            code = f"[{down(v, p.e)} for {v} in {x}]"
        elif k == "dict" and still(p.k) and not p.modes:
            code = f"{{k{v}: {down(v, p.vals)} for k{v}, {v} in {x}.items()}}"
        elif still(t):
            code = f"native_deepcopy({x})" if not reaches(t) else f"{k}({x})"
        else:
            raise Refused(L, "dataclasses.asdict with these nested objects is not supported yet")
    return f"(None if {x} is None else {code})" if "none" in t.kinds else code


def library(s, e, m):
    L = e.lineno
    if m == "sys.exit":
        return stop(s, e)
    if m == "dataclasses.is_dataclass" and len(e.args) == 1:
        x = e.args[0]
        if isinstance(x, ast.Name) and x.d is not None and getattr(x.d.find().var, "cls", None) in s.classes:
            sure = {bool(s.classes[x.d.find().var.cls].data)}
            e.cg = lambda: "true" if True in sure else "false"
            return T("bool")
        t = s.ev(x)
        sure = {k.startswith("obj:") and bool(t.p(k).cls.data and not t.p(k).cls.named and "astuple_" not in t.p(k).cls.methods) for k in t.kinds}
        if len(sure) != 1 or "cls" in t.kinds:
            raise Refused(L, "is_dataclass of a value of several types is not supported yet")
        e.cg = lambda: f"((void){s.g(x)}, {'true' if True in sure else 'false'})"
        return T("bool")
    if m in ("dataclasses.replace", "dataclasses.asdict", "dataclasses.astuple"):
        x = e.args[0]
        t = s.ev(x)
        objs = {k for k in t.kinds if k.startswith("obj:")}
        if t.kinds and not objs:
            from infer import Dead
            raise Dead(f"{m.split('.')[1]}() should be called on dataclass instances")
        if objs != t.kinds:
            t = s.only(x, t, objs, m, "TypeError")
        if len(objs) == 1 and m.endswith("replace") and [k.arg for k in e.keywords] == [None]:
            raise Again(e, f"replace by name:{','.join(n for n, _ in t.p(next(iter(objs))).cls.order)}")
        if len(objs) > 1 and m.endswith("replace"):
            return s.arms(e, x, t, lambda y: ast.Call(e.func, [y, *e.args[1:]], e.keywords))
        if len(t.kinds) == len(objs) == 1 and not m.endswith("replace") and any(reaches(y) for y in t.p(next(iter(objs))).cls.fields.values()):
            raise Late(e, lambda: Again(e, "written out:" + taken_apart(s, L, "_", x.ty, m.endswith("asdict"))))
        if len(t.kinds) != 1 or not next(iter(t.kinds)).startswith("obj:") or s.impure(x):
            if len(t.kinds) == 1 and next(iter(t.kinds)).startswith("obj:"):
                raise Again(e, "a function of a value just made")
            raise Refused(L, f"{m} is only supported on a variable of one dataclass, not {ast.unparse(x)}: {'/'.join(sorted(t.kinds))}")
        c = t.p(next(iter(t.kinds))).cls
        if m.endswith("replace") and any(k.arg not in c.fields for k in e.keywords):
            from infer import Dead
            raise Dead(f"{c.name} has no such field")
        if not hasattr(e, "alias"):
            get = lambda n: ast.Attribute(x, n, ast.Load())
            kw = {k.arg: k.value for k in e.keywords}
            def inner(n):
                if m.endswith("replace"):
                    return get(n)
                f = ast.Name("native_deepcopy", ast.Load())
                f.d = None
                return ast.Call(f, [get(n)], []) if c.fields[n].kinds & {"list", "dict", "set", "deque"} else get(n)
            names = [n for n, _ in c.order if n.removesuffix("_kept") + "_make" not in c.methods and n not in getattr(c.node, "init_vars", ())]
            f = ast.Name(c.name, ast.Load())
            f.d = None
            e.alias = ast.Call(f, [], [ast.keyword(n, y) for n, y in kw.items()] + [ast.keyword(n, get(n)) for n in names if n not in kw and n not in c.hide["init"]]) if m.endswith("replace") else ast.Dict([ast.Constant(n) for n in names], [inner(n) for n in names]) if m.endswith("asdict") else ast.Tuple([inner(n) for n in names], ast.Load())
            for q in ast.walk(e.alias):
                if not hasattr(q, "lineno"):
                    q.lineno, q.col_offset = L, 0
        if m.endswith("replace"):
            t = construct(s, e.alias, c)
            e.cg = lambda: e.alias.cg()
            return t
        t = s.ev(e.alias)
        e.cg = lambda: s.g(e.alias)
        return t
    if m == "sys.setrecursionlimit":
        s.only(e.args[0], plain(s, e, 1)[0], {"int"}, "setrecursionlimit")
        e.cg = lambda: f"set_limit({s.g(e.args[0])}, {L})"
        return T("none")
    if m == "collections.deque":
        kw = kwargs(e)
        plain(s, e, 0, 2, ("maxlen",))
        cap = e.args[1] if len(e.args) > 1 else kw.get("maxlen")
        if cap is not None:
            s.only(cap, s.ev(cap), {"int"}, "maxlen")
        t, p = s.fresh(e, "deque")
        if e.args:
            flow(s.elem(e.args[0], e.args[0].ty), p.e)
        e.cg = lambda: f"deque_<{ctype(p.e)}>({s.itcode(e.args[0]) if e.args else 'mk<List<' + ctype(p.e) + '>>()'}, {'OI(' + s.g(cap) + ')' if cap is not None else 'OI()'}, {L})"
        return t
    if m == "collections.defaultdict":
        if not e.args or len(e.args) > 2:
            raise Refused(L, "defaultdict without arguments is not supported yet")
        start = None
        if len(e.args) == 2 or e.keywords:
            # What dict() makes of the other arguments, with a default.
            if not hasattr(e, "start"):
                e.start = ast.copy_location(ast.Call(ast.copy_location(ast.Name("dict", ast.Load()), e), e.args[1:], e.keywords), e)
                e.start.func.d = None
            t = s.ev(e.start)
            p, start = t.p("dict"), e.start
        else:
            t, p = s.fresh(e, "dict")
        f = e.args[0]
        if "default" not in p.modes:
            p.modes.add("default")
            ty.bump()
        if isinstance(f, ast.Lambda):
            flow(s.apply(f, [], e), p.v)
            make_ = lambda: f"co<{ctype(p.v)}>({f.fcode()}())"
        else:
            known = isinstance(f, ast.Name) and (f.d is None and f.id in ("int", "list", "set", "dict", "str", "float") or f.d is not None and (hasattr(f.d.find().var, "module") or hasattr(f.d.find().var, "cls")))
            if not known:
                raise Refused(L, "this defaultdict factory is not supported yet")
            if not hasattr(e, "seed"):
                e.seed = ast.copy_location(ast.Call(f, [], []), e)
            if f.id == "float":
                flow(T("float"), p.v)
                make_ = lambda: f"co<{ctype(p.v)}>(0.0)"
            else:
                flow(s.ev(e.seed), p.v)
                make_ = lambda: s.gs(e.seed, p.v)
        e.cg = lambda: f"({{ auto r = {s.g(start) if start is not None else 'mk<' + ctype(t)[4:-1] + '>()'}; r->mode = 1; r->make = [=]() -> {ctype(p.v)} {{ return {make_()}; }}; r; }})"
        return t
    if m == "collections.OrderedDict":
        t = b_dict(s, e)
        p = t.p("dict")
        if "ordered" not in p.modes:
            p.modes.add("ordered")
            ty.bump()
        inner = e.cg
        e.cg = lambda: f"({{ auto o = {inner()}; o->mode = 3; o; }})"
        return t
    if m.startswith("datetime."):
        return time_call(s, e, m[9:])
    if m == "io.StringIO":
        kw = kwargs(e)
        s.only(e.args[0], plain(s, e, 1, 1, ("newline",))[0], {"str"}, m)
        nl = kw["newline"].value if isinstance(kw.get("newline"), ast.Constant) else "\n" if "newline" not in kw else 0
        if nl not in ("", "\n"):
            raise Refused(L, "this newline option is not supported yet")
        e.cg = lambda: f"LinesCur{{{s.g(e.args[0])}, {'true' if nl == '' else 'false'}}}"
        return lazy(e, s, T("str"))
    if m in ("csv.reader", "csv.DictReader"):
        kw = kwargs(e)
        el = s.elem(e.args[0], plain(s, e, 1, 1, ("delimiter", "skipinitialspace", "strict"))[0])
        skip, strict = kw.get("skipinitialspace", ast.Constant(False)), kw.get("strict", ast.Constant(False))
        if not isinstance(skip, ast.Constant) or not isinstance(strict, ast.Constant):
            raise Refused(L, f"this use of {m} is not supported yet")
        d = kw.get("delimiter", ast.Constant(","))
        fixed = isinstance(d, ast.Constant)
        if el.kinds != {"str"} or fixed and (not isinstance(d.value, str) or len(d.value) != 1 or not d.value.isascii()):
            raise Refused(L, f"this use of {m} is not supported yet")
        if not fixed:
            s.only(d, s.ev(d), {"str"}, m)
        src = lambda: f"cur({s.itcode(e.args[0])}, {L}), {ord(d.value) if fixed else f'csv_delim({s.g(d)}, {L})'}, {'true' if skip.value else 'false'}, {L}, {'true' if strict.value else 'false'}"
        if m == "csv.reader":
            if not hasattr(e, "row"):
                e.row = of("list", P("list"))
            flow(T("str"), e.row.p("list").e)
            e.cg = lambda: f"csv_({src()})"
        else:
            if not hasattr(e, "row"):
                e.row = of("dict", P("dict"))
            flow(T("str"), e.row.p("dict").k), flow(T("str", "none"), e.row.p("dict").v)
            e.cg = lambda: f"csv_dict<{ctype(e.row.p('dict').v)}>({src()}, {'true' if getattr(e, 'fixed', False) else 'false'})"
        return lazy(e, s, e.row)
    if m == "collections.Counter":
        t, p = s.fresh(e, "dict")
        if "counter" not in p.modes:
            p.modes.add("counter")
            ty.bump()
        flow(T("int"), p.v)
        plain(s, e, 0, 1)
        if e.args:
            if e.args[0].ty.kinds == {"dict"}:
                q = e.args[0].ty.p("dict")
                counts(q, p, L)
                flow(q.k, p.k)
                e.cg = lambda: f"counter_from<{ctype(p.k)}, {ctype(p.v)}>({s.g(e.args[0])}, {L})"
                return t
            flow(s.elem(e.args[0], e.args[0].ty), p.k)
        e.cg = lambda: f"counter_<{ctype(p.k)}, {ctype(p.v)}>({s.itcode(e.args[0]) if e.args else 'mk<List<' + ctype(p.k) + '>>()'}, {L})"
        return t
    mod, _, n = m.partition(".")
    if mod == "re":
        return rx_call(s, e, n)
    if mod == "statistics":
        return statistic(s, e, n)
    if m == "decimal.Decimal":
        t = s.only(e.args[0], plain(s, e, 0, 1)[0], NUM | {"str"}, m) if e.args else None
        if t is None:
            e.cg = lambda: "Dec{}"
            return T("dec")
        if "frac" in t.kinds:
            raise Refused(L, "Decimal() of this value is not supported yet")
        if "str" in t.kinds:
            c = isinstance(e.args[0], ast.Constant) and re.fullmatch(r"-?\d+(\.\d+)?", e.args[0].value, re.ASCII)
            s.ob(e, "decimal", c or s.decimal(e.args[0]), "InvalidOperation", f"{ast.unparse(e.args[0])} is a number")
        e.cg = lambda: f"dec_({s.g(e.args[0])}, {L})" if len(t.kinds) == 1 else f"una<Dec>({s.g(e.args[0])}, [](auto y) {{ return dec_(y, {L}); }})"
        return T("dec")
    if m == "fractions.Fraction":
        ts = plain(s, e, 0, 2)
        for a, t in zip(e.args, ts):
            s.only(a, t, NUM | {"str"} if len(ts) == 1 else NUM - {"float", "dec"}, m)
            if len(t.kinds) > 1:
                return s.whole(e, a, t, "Fraction")
        if len(ts) == 2:
            lo, hi = s.rng(e.args[1])
            s.ob(e, "zero", ts[1].kinds == {"int"} and (lo > 0 or hi < 0), "ZeroDivisionError", f"{ast.unparse(e.args[1])} is not zero")
            e.cg = lambda: s.seq(e.args, [s.g(a) for a in e.args], lambda x, y: f"frac2_({x}, {y}, {L})")
        elif ts:
            if "str" in ts[0].kinds:
                s.ob(e, "fraction", s.decimal(e.args[0]), "ValueError", f"{ast.unparse(e.args[0])} is a number")
            elif "float" in ts[0].kinds:
                s.ob(e, "fraction", False, "ValueError", f"{ast.unparse(e.args[0])} is finite")
            e.cg = lambda: f"frac_({s.g(e.args[0])}, {L})"
        else:
            e.cg = lambda: "Frac{}"
        return T("frac")
    if mod == "heapq" and n in ("nlargest", "nsmallest"):
        # The same result as sorting, which is also how the library describes it.
        if len(e.args) != 2 or set(kwargs(e)) - {"key"}:
            raise Refused(L, f"these arguments of {n} are not supported yet")
        if not hasattr(e, "alias"):
            kws = list(e.keywords) + ([ast.keyword("reverse", ast.copy_location(ast.Constant(True), e))] if n == "nlargest" else [])
            f = ast.copy_location(ast.Name("sorted", ast.Load()), e)
            f.d = None
            e.alias = ast.copy_location(ast.Call(f, [e.args[1]], kws), e)
        k = s.only(e.args[0], s.ev(e.args[0]), {"int"}, n)
        t = s.ev(e.alias)
        e.cg = lambda: s.seq(e.args, [s.g(e.args[0]), s.g(e.alias)], lambda x, y: f"slice({y}, OI(), OI(best_of({x})), OI(), {L})")
        return t
    if mod == "heapq" and n in ("heappush", "heappop", "heapify", "heappushpop", "heapreplace"):
        ts = plain(s, e, 1 if n in ("heappop", "heapify") else 2)
        h = e.args[0]
        p = resized(s.only(h, ts[0], {"list"}, n).p("list"))
        if len(ts) > 1:
            flow(ts[1], p.e)
        s.call_lt(p.e)
        if p.e.kinds:
            s.ob(e, "order", s.orderable(p.e, p.e), "TypeError", f"the items of {ast.unparse(h)} can be ordered")
        if n in ("heappop", "heapreplace"):
            x = s.lenterm(h)
            s.ob(e, "empty", bool(x and s.st.range(x)[0] >= 1), "IndexError", f"{ast.unparse(h)} is not empty")
        s.mutate(p, "grow" if n == "heappush" else "any")
        e.cg = lambda: s.seq(e.args, [s.g(h)] + [s.gs(a, p.e) for a in e.args[1:]], lambda *q: f"{n}({', '.join(q)}, {L})")
        return T("none") if n in ("heappush", "heapify") else p.e
    if mod == "bisect":
        a, b = plain(s, e, 2)
        p = collapse(s.only(e.args[0], a, {"list"}, n).p("list"))
        align(b, p.e)
        s.call_lt(p.e)
        s.ob(e, "order", s.orderable(b, p.e), "TypeError", "the values can be ordered")
        fn = {"bisect": "bisect_right", "insort_right": "insort"}.get(n, n)
        if fn == "insort":
            p = resized(p)
            flow(b, p.e)
            s.mutate(p, "grow")
        elif fn not in ("bisect_left", "bisect_right"):
            raise Refused(L, f"{m} is not supported yet")
        e.cg = lambda: s.seq(e.args, [s.g(x) for x in e.args], lambda x, y: f"{fn}({x}, {y}, {L})")
        return T("none") if fn == "insort" else T("int")
    if m == "math.fsum":
        a = e.args[0]
        el = s.elem(a, plain(s, e, 1)[0])
        if el.kinds - {"int", "bool", "float"} <= {"none", "str"} and el.kinds & {"int", "bool", "float"} and el.kinds - {"int", "bool", "float"}:
            s.ob(e, "numbers", False, "TypeError", f"{ast.unparse(a)[:60]} has only numbers")
        real = el.kinds & {"int", "bool", "float"} if el.kinds - {"int", "bool", "float"} <= {"none", "str"} else el.kinds
        num_ = lambda: f"want<{ctype(el.view(real))}>(x, {L}, E_Type, \"must be real number\")" if real and real != el.kinds else "x"
        e.cg = lambda: f"fsum_(list_<double>(map_([](auto&& x) {{ return una<double>({num_()}, [](auto y) {{ return dbl(y); }}); }}, cur({s.itcode(a)}, {L})), {L}), {L})" if el.kinds else "0.0"
        return T("float")
    if m == "math.prod" and len(e.args) == 1 and not e.keywords:
        a = e.args[0]
        el = s.elem(a, plain(s, e, 1)[0])
        if el.kinds and el.kinds - {"int", "bool"}:
            raise Again(e, "a product of any numbers")
        if not el.kinds:
            e.cg = lambda: "Int(1)"
            return T("int")
        e.cg = lambda: f"({{ Int p(1); each({s.itcode(a)}, {L}, [&](auto&& x) {{ p = mul(p, num(x)); return true; }}); p; }})"
        return T("int")
    if mod == "math":
        ts = plain(s, e, 1, 2)
        ints = all(t.kinds <= {"int", "bool"} for t in ts)
        num = lambda: ", ".join(f"num({s.g(a)})" for a in e.args)
        whole = n in ("isqrt", "factorial", "comb", "perm", "lcm", "gcd") and not any(t.kinds & EXACT for t in ts)
        for a, t in zip(e.args, ts):
            s.only(a, t, *(({"int", "bool"}, "this conversion") if whole else (NUM, m)))
        if n in ("isqrt", "factorial", "comb", "perm", "lcm", "gcd") and not ints and not any(t.kinds & EXACT for t in ts):
            ts = [s.only(a, t, {"int", "bool"}, "this conversion") for a, t in zip(e.args, ts)]
            ints = True
        if n == "isqrt" and ints:
            s.ob(e, "neg", s.rng(e.args[0])[0] >= 0, "ValueError", f"{ast.unparse(e.args[0])} is not negative")
            e.cg = lambda: f"isqrt_({num()}, {L})"
            return T("int")
        if n == "log" and len(ts) == 2:
            n = "logb"
        if n in MATH and len(ts) == MATH[n][0]:
            s.ob(e, "math", False, "ValueError", f"the arguments of {ast.unparse(e)[:60]} are in range")
            code = MATH[n][1]
            e.cg = lambda: s.seq(e.args, [f"una<double>({s.g(a)}, [](auto y) {{ return dbl(y); }})" for a in e.args], lambda *q: f"({{ double x = {q[0]}{', y = ' + q[1] if len(q) > 1 else ''}; {code.replace('LINE', str(L))}; }})")
            return T("bool" if n.startswith("is") else "float")
        if n in ("factorial", "comb", "perm", "lcm") and ints and len(ts) == (1 if n == "factorial" else 2):
            if n != "lcm":
                s.ob(e, "neg", all(s.rng(a)[0] >= 0 for a in e.args), "ValueError", f"the arguments of {ast.unparse(e)[:60]} are not negative")
            e.cg = lambda: s.seq(e.args, [f"num({s.g(a)})" for a in e.args], lambda *q: f"m_{n}({', '.join(q)}, {L})")
            return T("int")
        if n == "trunc" and ts[0].kinds == {"float"}:
            s.ob(e, "math", False, "ValueError", f"{ast.unparse(e.args[0])} is finite")
            e.cg = lambda: f"int_({s.g(e.args[0])}, {L})"
            return T("int")
        if ts[0].kinds & EXACT:
            if n == "trunc" and ts[0].kinds <= NUM:
                e.whole_part = getattr(e, "whole_part", None) or ast.copy_location(ast.Call(ast.copy_location(Native("int", ast.Load()), e), e.args, []), e)
                t = s.ev(e.whole_part)
                e.cg = lambda: s.g(e.whole_part)
                return t
            if n in ("floor", "ceil") and ts[0].kinds & NUM and len(ts[0].kinds) > 1:
                if ts[0].kinds - NUM:
                    s.only(e.args[0], ts[0], ts[0].kinds & NUM, f"math.{n}()", "TypeError")
                s.ob(e, "math", False, "ValueError", f"{ast.unparse(e.args[0])} is in range for {n}")
                e.cg = lambda: f"una<Int>({s.g(e.args[0])}, [&](auto y) {{ if constexpr (std::is_same_v<decltype(y), Dec> || std::is_same_v<decltype(y), Frac>) return m_{n}(y, {L}); else if constexpr (std::is_same_v<decltype(y), double>) return int_(std::{n}(y), {L}); else return num(y); }})"
                return T("int")
            if n not in ("floor", "ceil") and all(t.kinds <= NUM for t in ts) and n not in ("gcd", "lcm", "factorial", "comb", "perm", "isqrt", "trunc", "prod", "fsum"):
                # These work on the nearest float.
                e.floats = getattr(e, "floats", None) or ast.copy_location(ast.Call(e.func, [ast.copy_location(ast.Call(ast.copy_location(Native("float", ast.Load()), e), [a], []), e) for a in e.args], []), e)
                t = s.ev(e.floats)
                e.cg = lambda: s.g(e.floats)
                return t
            if n not in ("floor", "ceil") or len(ts[0].kinds) > 1:
                raise Refused(L, f"{m} is not supported on decimals and fractions yet")
            e.cg = lambda: f"m_{n}({s.g(e.args[0])}, {L})"
            return T("int")
        if n == "gcd" and ints and len(ts) == 2:
            e.cg = lambda: f"gcd_({num()})"
            return T("int")
        if n in ("floor", "ceil", "sqrt") and len(ts) == 1:
            s.ob(e, "math", ints and n != "sqrt", "ValueError", f"{ast.unparse(e.args[0])} is in range for {n}")
            x = f"dbl({{}})"
            if n == "sqrt":
                e.cg = lambda: f"({{ double x = una<double>({s.g(e.args[0])}, [](auto y) {{ return dbl(y); }}); if (x < 0) fail(E_Value, \"math domain error\", {L}); std::sqrt(x); }})"
                return T("float")
            e.cg = lambda: s.g(e.args[0]) if ints else f"int_(std::{n}(una<double>({s.g(e.args[0])}, [](auto y) {{ return dbl(y); }})), {L})"
            return T("int")
    raise Refused(L, f"{m} is not supported yet")


# ----- classes -----
def asks_for(f, d):
    """Whether the __eq__ method f names class d, and so expects its objects."""
    names = {n.id for n in ast.walk(f.node) if isinstance(n, ast.Name)}
    return bool(names & getattr(d.node, "family", {d.name}) | names & {d.name})


def akin(c, d):
    """Whether one of the classes is derived from the other."""
    return c.name in getattr(d.node, "family", ()) or d.name in getattr(c.node, "family", ())


def guarded(f):
    """Whether the __eq__ method f tests the class of the other object."""
    return any(isinstance(n, ast.Name) and n.id in ("isinstance", "type") or isinstance(n, ast.Attribute) and n.attr == "__class__" for n in ast.walk(f.node))


def blank(s, e):
    """C.__new__(C): an object whose fields are all missing until something sets them."""
    t = s.ev(e.args[0])
    names = t.p("cls").fs if t.kinds == {"cls"} else ()
    c = s.classes.get(next(iter(names))) if len(names) == 1 else None
    if c is None or c.named or c.data or not getattr(c.node, "blank", False) or ast.unparse(e.func.value) != ast.unparse(e.args[0]):
        raise Refused(e.lineno, "this use of __new__ is not supported yet")
    e.blank = True
    return construct(s, e, c)


def construct(s, e, c):
    if c is None:
        raise Refused(e.lineno, "exception values are only supported in raise")
    e.pure = False
    e.ordered = True
    if c.named:
        values = positional(s, e)
        given = dict(zip([n for n, _ in c.order], values))
        given.update({k.arg: (k.value, s.ev(k.value)) for k in e.keywords})
        for n, d in c.order:
            if n not in given and d is not None:
                if not s.fixed(d):
                    raise Again(d, "a computed default")
                given[n] = d, s.ev(d)
        if len(e.args) > len(c.order) or set(given) != {n for n, _ in c.order}:
            raise Refused(e.lineno, f"{c.name} needs a value for each field")
        given = {n: given[n] for n, _ in c.order}
        t, p = s.fresh(e, "tuple")
        if p.items is None:
            p.items, p.names = [T() for _ in c.order], ty.Names((n for n, _ in c.order), c)
            ty.bump()
        f = c.methods.get("__str__")
        if f:
            f.live = True
            flow(t, f.params[0].t)
            s.uses_of(f)
        if not c.order:
            raise Refused(e.lineno, "an empty NamedTuple is not supported")
        es = [given[n][0] for n, _ in c.order]
        for x, q in zip(es, p.items):
            flow(x.ty, q)
        e.cg = lambda: s.seq(es, [s.gs(x, q) for x, q in zip(es, p.items)], lambda *q: f"{ctype(t)}({', '.join(q)})", written(e, values))
        return t
    t = of("obj:" + c.name, c.p)
    for m in ("__eq__", "__hash__", "__str__", "__repr__", "__bool__", "__len__"):
        f = c.methods.get(m)
        if f and (m != "__len__" or "__bool__" not in c.methods):
            f.live = True
            for v in f.params:
                flow(t, v.t)
            if m == "__eq__":
                # Objects of related classes can meet inside a collection, where no comparison is written.
                mine = getattr(c.node, "family", {c.name})
                f.made = t
                for d in s.classes.values():
                    g = d.methods.get("__eq__")
                    # An __eq__ that names another class expects its objects.
                    if d is not c and c.p is not d.p and d.p is not None and not mine & getattr(d.node, "family", {d.name}):
                        if asks_for(f, d):
                            flow(of("obj:" + d.name, d.p), f.params[1].t)
                        if g and asks_for(g, c):
                            flow(t, g.params[1].t)
                    if d is not c and g and getattr(g, "made", None) is not None and mine & getattr(d.node, "family", {d.name}):
                        flow(t, g.params[1].t), flow(g.made, f.params[1].t)
            s.uses_of(f, mark=False)
    init = c.methods.get("__init__") if not getattr(e, "blank", False) else None
    s.used_classes = getattr(s, "used_classes", set()) | {c.name}
    if init:
        s.call_fun(e, init, [(None, t)] + positional(s, e, init, 1), e.keywords, lambda: "self")
        inner = e.cg
        e.cg = lambda: f"({{ auto self = mk<O_{c.name}>(); {inner()}; self; }})"
        return t
    if not c.data:
        if (e.args or e.keywords) and not getattr(e, "blank", False):
            raise Refused(e.lineno, f"{c.name} takes no arguments")
        e.cg = lambda: f"mk<O_{c.name}>()"
        return t
    taken = [n for n, _ in c.order if n not in c.hide["init"]]
    if len(e.args) == 1 and isinstance(e.args[0], ast.Starred) and not e.keywords and not c.kwonly:
        given = s.ev(e.args[0].value)
        k = next(iter(given.kinds)) if len(given.kinds) == 1 else None
        if (given.p(k).items if k == "tuple" else given.p(k).shape if k == "list" else None) is None:
            need = [n for n, d in c.order if n in taken and d is None]
            raise Again(e, f"starred fields:{len(need)}:{len(taken)}")
    values = positional(s, e)
    taken = [n for n in taken if n not in c.kwonly]
    if len(values) > len(taken):
        raise Refused(e.lineno, f"{c.name} takes {len(taken)} values but {len(values)} were given")
    given = dict(zip(taken, values))
    for k in e.keywords:
        if k.arg not in c.fields or k.arg in given or k.arg in c.hide["init"]:
            raise Refused(e.lineno, f"unexpected argument {k.arg} for {c.name}")
        given[k.arg] = (k.value, s.ev(k.value))
    for n, d in c.order:
        if n not in given:
            if n in c.hide["init"] and isinstance(d, ast.Call) and not d.keywords and later(c, n):
                continue
            if n in c.hide["init"] and isinstance(d, ast.Call) and not d.keywords:
                raise Refused(e.lineno, "a field with init=False needs a default value")
            d = default(s, e, n, d)
            if d is None:
                raise Refused(e.lineno, f"{c.name} needs a value for {n}")
            given[n] = (d, s.ev(d))
        flow(given[n][1], c.fields[n])
    order = [n for n, _ in c.order if n in given]
    es = [given[n][0] for n in order]
    post = c.methods.get("__post_init__")
    if post:
        if not hasattr(e, "post"):
            e.post = ast.copy_location(ast.Call(e.func, [], []), e)
        s.call_fun(e.post, post, [(None, t)], [], lambda: "self")
    e.cg = lambda: s.seq(es, [s.gs(x, c.fields[n]) for x, n in zip(es, order)], lambda *q: f"({{ auto self = mk<O_{c.name}>(); " + " ".join(f"self->m_{n} = {x};" for x, n in zip(q, order)) + (f" {e.post.cg()};" if post else "") + " self; })", written(e, values))
    return t


def written(e, values):
    """The arguments of a call in the order they are written, which can differ from the order of the fields."""
    return [*(x for x, _ in values), *(k.value for k in e.keywords)]


def later(c, n):
    """Whether __post_init__ sets field n before anything can read it."""
    post = c.methods.get("__post_init__")
    for b in post.node.body if post else ():
        if isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant):
            continue
        if not isinstance(b, ast.Assign) or any(isinstance(x, ast.Call) for x in ast.walk(b)):
            return False
        if any(isinstance(x, ast.Attribute) and x.attr == n and isinstance(x.ctx, ast.Load) for x in ast.walk(b)):
            return False
        if any(isinstance(x, ast.Attribute) and x.attr == n for x in b.targets):
            return True
    return False


def default(s, e, n, d):
    """The expression that gives a dataclass field its default value in this call."""
    e.defs = getattr(e, "defs", {})
    if n in e.defs or d is None:
        return e.defs.get(n)
    if isinstance(d, ast.Call) and isinstance(d.func, (ast.Name, ast.Attribute)) and ast.unparse(d.func).split(".")[-1] == "field":
        kw = kwargs(d)
        f = kw.get("default_factory")
        if set(kw) not in ({"default"}, {"default_factory"}):
            raise Refused(e.lineno, "these field options are not supported yet")
        name = f.id if isinstance(f, ast.Name) else None
        d = kw.get("default") or {"list": ast.List([], ast.Load()), "dict": ast.Dict([], []), "set": ast.Call(ast.Name("set", ast.Load()), [], []), "tuple": ast.Tuple([], ast.Load()), "int": ast.Constant(0), "str": ast.Constant(""), "float": ast.Constant(0.0), "bool": ast.Constant(False)}.get(name) or getattr(f, "body", None)
        if d is None and f is not None and s.modname(f if isinstance(f, ast.Name) else f.value) == ("collections." + f.id if isinstance(f, ast.Name) else "collections"):
            d = ast.Call(f, [], [])
        if d is None and isinstance(f, ast.Name) and getattr(f, "d", None) is not None:
            d = ast.copy_location(ast.Call(f, [], []), f)  # a class or function of the program
    if d is None or any(isinstance(x, ast.Name) and getattr(x, "d", None) is not None and x.d.find().var.owner is not s.main for x in ast.walk(d)):
        raise Refused(e.lineno, f"the default value of {n} is not supported yet")
    # Each call needs its own copy, since every object gets a new list or dict.
    def clone(x):
        if isinstance(x, list):
            return [clone(y) for y in x]
        if not isinstance(x, ast.AST):
            return x
        y = type(x)(**{f: clone(v) for f, v in ast.iter_fields(x)})
        if isinstance(x, ast.expr):
            ast.copy_location(y, e)
        if isinstance(x, ast.Name):
            y.d = getattr(x, "d", None)
        return y
    d = clone(d)
    e.defs[n] = d
    return d


# ----- numbers and regular expressions from the library -----
MATH = {"lgamma": (1, 'if (x <= 0 && x == std::floor(x) && !std::isinf(x)) fail(E_Value, "math domain error", LINE); std::lgamma(x)'),
        "gamma": (1, 'if (x == -HUGE_VAL || (x <= 0 && x == std::floor(x))) fail(E_Value, "math domain error", LINE); double r = std::tgamma(x); if (std::isinf(r) && !std::isinf(x)) fail(E_Overflow, "math range error", LINE); r'),
        "erf": (1, "std::erf(x)"), "erfc": (1, "std::erfc(x)"),
        "log1p": (1, 'if (x <= -1) fail(E_Value, "math domain error", LINE); std::log1p(x)'), "expm1": (1, '({ double y = std::expm1(x); if (std::isinf(y) && !std::isinf(x)) fail(E_Overflow, "math range error", LINE); y; })'),
        "log": (1, 'if (x <= 0) fail(E_Value, "math domain error", LINE); std::log(x)'), "log2": (1, 'if (x <= 0) fail(E_Value, "math domain error", LINE); std::log2(x)'),
        "log10": (1, 'if (x <= 0) fail(E_Value, "math domain error", LINE); std::log10(x)'), "exp": (1, 'double r = std::exp(x); if (std::isinf(r) && !std::isinf(x)) fail(E_Overflow, "math range error", LINE); r'),
        "sin": (1, 'if (std::isinf(x)) fail(E_Value, "math domain error", LINE); std::sin(x)'), "cos": (1, 'if (std::isinf(x)) fail(E_Value, "math domain error", LINE); std::cos(x)'),
        "tan": (1, 'if (std::isinf(x)) fail(E_Value, "math domain error", LINE); std::tan(x)'), "atan": (1, "std::atan(x)"), "atan2": (2, "std::atan2(x, y)"), "hypot": (2, "hypot_(x, y)"),
        "fabs": (1, "std::fabs(x)"), "radians": (1, "x * (M_PI / 180.0)"), "degrees": (1, "x * (180.0 / M_PI)"),
        "logb": (2, 'if (x <= 0 || y <= 0) fail(E_Value, "math domain error", LINE); if (y == 1) fail(E_ZeroDiv, "division by zero", LINE); std::log(x) / std::log(y)'),
        "asin": (1, 'if (!(x >= -1 && x <= 1) && !std::isnan(x)) fail(E_Value, "math domain error", LINE); std::asin(x)'), "acos": (1, 'if (!(x >= -1 && x <= 1) && !std::isnan(x)) fail(E_Value, "math domain error", LINE); std::acos(x)'),
        "copysign": (2, "std::copysign(x, y)"), "nextafter": (2, "std::nextafter(x, y)"), "fmod": (2, 'if (y == 0 || std::isinf(x)) fail(E_Value, "math domain error", LINE); std::fmod(x, y)'), "cbrt": (1, "std::cbrt(x)"),
        "isnan": (1, "(bool)std::isnan(x)"), "isinf": (1, "(bool)std::isinf(x)"), "isfinite": (1, "(bool)std::isfinite(x)")}


def statistic(s, e, n):
    L = e.lineno
    if n not in ("mean", "fmean", "median", "median_low", "median_high", "pstdev", "stdev", "pvariance", "variance", "mode"):
        raise Refused(L, f"statistics.{n} is not supported yet")
    a = e.args[0] if e.args else None
    el = s.elem(a, plain(s, e, 1)[0])
    k = el.kinds
    if not k:
        el = k = {"int"}
        el = T("int")
    x = lambda: f"list_<{ctype(el)}>({s.itcode(a)}, {L})"
    if n != "mode" and k - NUM and k & NUM and not any(x.startswith("obj:") for x in k):
        # Something that is not a number stops the function, as in Python.
        full, el = el, T(*(k & NUM))
        k = el.kinds
        s.ob(e, "numbers", False, "TypeError", f"{ast.unparse(a)[:60]} has only numbers")
        x = lambda: f"list_<{ctype(el)}>(map_([](auto&& x) {{ return want<{ctype(el)}>(x, {L}, E_Type, \"can't convert this type to numerator/denominator\"); }}, cur({s.itcode(a)}, {L})), {L})"
    known = s.lenterm(a) if not s.lazy(a) else None
    need = 2 if n in ("stdev", "variance") else 1
    s.ob(e, "empty", bool(known and s.st.range(known)[0] >= need), "StatisticsError", f"{ast.unparse(a)[:60]} has at least {need} item{'s' * (need > 1)}")
    if n == "mode":
        e.cg = lambda: f"st_mode({x()}, {L})"
        return el
    if k - NUM or len(k - {"int", "bool"}) > 1:
        raise Refused(L, f"statistics.{n} is not supported on these values")
    exact = k & EXACT
    r = T(*exact) if exact else T("float") if "float" in k else T("int", "float")
    if n.startswith("median"):
        if n != "median":
            r = el
        elif len(k) > 1:
            r = T(*k)
        e.cg = lambda: f"st_median<{ctype(r)}>({x()}, {dict(median=0, median_low=-1, median_high=1)[n]}, {L})"
        return r
    if n == "mean":
        e.cg = lambda: f"st_mean<{ctype(r)}>({x()}, {L})"
        return r
    if n == "fmean":
        e.cg = lambda: f"({{ auto l = list_<double>(map_([](auto&& x) {{ return una<double>(x, [](auto y) {{ return dbl(y); }}); }}, cur({x()}, {L})), {L}); if (l->v.empty()) st_fail(\"fmean requires at least one data point\", {L}); fsum_(l, {L}) / (double)l->v.size(); }})"
        return T("float")
    if "dec" in k:
        raise Refused(L, f"statistics.{n} is not supported on decimals yet")
    pop = n[0] == "p"
    what = f'"{n} requires at least {"one data point" if pop else "two data points"}"' if n != "stdev" else '"stdev requires at least two data points"'
    var = lambda: f"st_var({x()}, {'true' if pop else 'false'}, {what}, {L})"
    if n.endswith("stdev"):
        e.cg = lambda: f"sqrt_q({var()})"
        return T("float")
    e.cg = lambda: f"fromq_<{ctype(r)}>({var()}, {L})"
    return r


SAFE = (ast.Expression, ast.Constant, ast.Name, ast.Load, ast.Store, ast.BinOp, ast.Add, ast.Mod, ast.BitOr, ast.JoinedStr, ast.FormattedValue, ast.Tuple, ast.List, ast.Dict,
        ast.GeneratorExp, ast.ListComp, ast.comprehension, ast.Attribute, ast.Call, ast.Subscript, ast.UnaryOp, ast.USub)


READING = {"join", "items", "keys", "values", "get", "index", "count", "copy"}
CHANGING = {"append", "extend", "insert", "add", "update", "remove", "discard", "pop", "popitem", "clear", "sort", "reverse", "setdefault"}


def changing(s):
    """Names of lists and dictionaries that the program may change: used in any way that is not surely only reading."""
    if not hasattr(s, "changing_names"):
        s.changing_names, reads = set(), set()
        own = {n.name for n in ast.walk(s.module) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        for n in ast.walk(s.module):
            name = lambda x: isinstance(x, ast.Name) and reads.add(id(x))
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Attribute) and n.func.attr in READING:
                    name(n.func.value)
                if isinstance(n.func, ast.Attribute) and n.func.attr in ("join", "escape", "extend", "update") or isinstance(n.func, ast.Name) and n.func.id in dir(builtins) and n.func.id not in own and n.func.id != "iter":
                    for a in n.args:
                        name(a)
            elif isinstance(n, (ast.For, ast.comprehension)):
                name(n.iter)
            elif isinstance(n, (ast.If, ast.While, ast.IfExp)):
                name(n.test)
            elif isinstance(n, ast.Compare):
                for x in (n.left, *n.comparators):
                    name(x)
            elif isinstance(n, (ast.BinOp, ast.Starred)):
                for x in ast.iter_child_nodes(n):
                    name(x)
            elif isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load):
                name(n.value)
        for n in ast.walk(s.module):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in reads:
                s.changing_names.add(n.id)
            elif isinstance(n, ast.Subscript) and not isinstance(n.ctx, ast.Load) and isinstance(n.value, ast.Name):
                s.changing_names.add(n.value.id)
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in CHANGING:
                s.changing_names |= {x.id for x in ast.walk(n.func.value) if isinstance(x, ast.Name)}
    return s.changing_names


def constant(s, x, busy=()):
    """The value of an expression built only from constants, or None."""
    try:
        x = ast.parse(ast.unparse(x), mode="eval")
    except SyntaxError:
        return None  # the compiler's own names
    env, bound = {"__builtins__": {}, "map": map}, {n.id for n in ast.walk(x) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    alias = [a.asname or a.name for i in s.module.body if isinstance(i, ast.Import) for a in i.names if a.name == "re"]
    for n in ast.walk(x):
        if not isinstance(n, SAFE) or isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id == "map" or isinstance(n.func, ast.Attribute) and n.func.attr in ("join", "items", "keys", "values", "escape")):
            return None
        if isinstance(n, ast.Attribute) and not (isinstance(n.value, ast.Name) and n.value.id in alias and (n.attr in re.RegexFlag.__members__ or n.attr == "escape") or n.attr in ("join", "items", "keys", "values")):
            return None
        if isinstance(n, ast.Name) and n.id not in bound and n.id not in env:
            if n.id in alias:
                env[n.id] = re
            elif n.id in s.consts and n.id not in busy:
                env[n.id] = constant(s, s.consts[n.id], busy + (n.id,))
                if env[n.id] is None or isinstance(env[n.id], (list, dict, set)) and n.id in changing(s):
                    return None
            else:
                return None
    try:
        return eval(compile(x, "pattern", "eval"), env)
    except Exception:
        return None


def spans(s):
    """Text in the program that may be used as a pattern, apart from what is plain text."""
    if not hasattr(s, "maybe"):
        s.maybe, notes = {}, {id(n.value) for n in ast.walk(s.module) if isinstance(n, ast.Expr)}
        for n in ast.walk(s.module):
            if not isinstance(n, (ast.Constant, ast.BinOp, ast.JoinedStr, ast.Call)) or id(n) in notes or isinstance(n, ast.Constant) and not isinstance(n.value, str):
                continue
            if isinstance(n, ast.Call) and not (isinstance(n.func, ast.Attribute) and n.func.attr in ("join", "escape")):
                continue
            text = constant(s, n)
            if isinstance(text, str) and set(text) & set("\\.^$*+?{}[]|()") and len(text) < 400:
                s.maybe.setdefault(text, n.lineno)
    return s.maybe


def looped(s):
    """Names that a loop or a comprehension gives their values."""
    if not hasattr(s, "loop_names"):
        s.loop_names = {n.id for x in ast.walk(s.module) if isinstance(x, (ast.For, ast.comprehension)) for n in ast.walk(x.target) if isinstance(n, ast.Name)}
    return s.loop_names


def pieces_of(s, x):
    """The parts of a pattern that is put together: known text, or None for a part that is only known at run time."""
    if isinstance(x, ast.Name):
        found = [n for n in ast.walk(s.module) if isinstance(n, (ast.Name, ast.arg)) and (n.id if isinstance(n, ast.Name) else n.arg) == x.id and not (isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load))]
        value = next((n.value for n in ast.walk(s.module) if isinstance(n, ast.Assign) and n.targets == found), None)
        if value is None or any(isinstance(n, ast.Name) and n.id == x.id for n in ast.walk(value)):
            return [None]
        x = value
    if isinstance(x, ast.JoinedStr):
        return [y for v in x.values for y in ([v.value] if isinstance(v, ast.Constant) else [None])] or [None]
    if isinstance(x, ast.BinOp) and isinstance(x.op, ast.Add):
        return pieces_of(s, x.left) + pieces_of(s, x.right)
    text = constant(s, x)
    return [text if isinstance(text, str) else None]


def rx_value(s, e, pat, flags):
    """A pattern object built from constant text, or from text that the program picks at run time."""
    if not hasattr(e, "rxp"):
        text = constant(s, pat)
        f = constant(s, flags) if flags is not None else 0
        e.picked, e.flag_bits = None, int(f or 0)
        if f is None:
            raise Refused(e.lineno, "a regular expression must be constant text")
        if isinstance(text, str):
            texts = [text]
        else:
            # One of the texts in the program, or a text that is only known at run time.
            parts = pieces_of(s, pat)
            head, tail = parts[0] or "", parts[-1] or ""
            texts, e.picked = ["$plain", *(t for t in spans(s) if t.startswith(head) and t.endswith(tail))], {}
            if len(parts) > 1 and parts.count(None) == 1 and not any("(" in p for p in parts if p) and {n.id for n in ast.walk(pat) if isinstance(n, ast.Name)} <= looped(s):  # p + "$", where p is a text in a table
                texts += [t for t in ("".join(t if p is None else p for p in parts) for t in spans(s)) if t not in texts]
            if isinstance(pat, ast.Call) and isinstance(pat.func, ast.Attribute) and pat.func.attr in ("join", "escape", "format", "replace"):
                texts = ["$plain"]  # made here, so it is none of the texts in the program
            like = "".join("a" if p is None else p for p in parts) if any(parts) else ""
        rxp = P("pat")
        for text in texts:
            key = text, int(f)
            if text == "$plain" and like:
                # The groups that the known parts of the text have. The program checks their number when it runs.
                try:
                    r = Regex(like, int(f), e.lineno)
                    r.sure, r.digits, r.always_last = set(), set(), False
                    key = "$plain" + like, int(f)
                    s.rx.setdefault(key, r)
                except Refused:
                    pass
            if key not in s.rx:
                try:
                    s.rx[key] = Regex(text if text != "$plain" else "", int(f), e.lineno)
                except Refused as r:
                    if e.picked is None:
                        if "is not valid" in r.msg:
                            # Python finds out when the program runs.
                            e.picked = {}
                            s.rx.setdefault(("$plain", int(f)), Regex("", int(f), e.lineno))
                            e.picked["$plain"] = s.rx["$plain", int(f)]
                            rxp.fs.add(s.rx["$plain", int(f)])
                            break
                        raise
                    continue
            if e.picked is not None:
                e.picked[text] = s.rx[key]
            rxp.fs.add(s.rx[key])
        e.rxp = rxp
        ty.bump()
    return of("pat", e.rxp)


def rx_info(p, line, groups=True):
    """What is certain for every pattern that p may be."""
    rs = list(p.find().fs)
    if groups and len({(r.groups, tuple(sorted(r.names.items()))) for r in rs}) != 1:
        raise Refused(line, "this name can hold regular expressions with different groups, which is not supported yet")
    for r in rs if groups else ():
        r.tied = True  # the program depends on how many groups there are
    return rs[0], set.intersection(*(r.sure for r in rs)), set.intersection(*(r.digits for r in rs)), all(r.always_last for r in rs)


def rx_pick(s, e, pat):
    """The compiled form of the text that pat has at run time."""
    L = e.lineno
    table = ", ".join(f"{{std::string({cstr_(t)}, {len(t.encode())}), &rx{r.id}}}" for t, r in e.picked.items() if t != "$plain")
    groups = {r.groups for r in e.picked.values()} if any(getattr(r, "tied", False) for r in e.picked.values()) else ()
    return f"({{ static const std::unordered_map<std::string, RxP> known{{{table}}}; rx_pick({s.g(pat)}, known, {'true' if '$plain' in e.picked else 'false'}, {groups.pop() if len(groups) == 1 else -1}, {e.flag_bits}, {L}); }})"


def compiled(s, e):
    """re.compile(text, flags)."""
    t = rx_value(s, e, e.args[0], e.flags)
    e.own = getattr(e, "own", None) or next(iter(e.rxp.fs))
    if e.picked is not None:
        s.only(e.args[0], s.ev(e.args[0]), {"str"}, "a regular expression")
        s.ob(e, "pattern", False, "re.error", f"{ast.unparse(e.args[0])[:60]} is a valid pattern")
    e.cg = lambda: f"RxP(&rx{e.own.id})" if e.picked is None else rx_pick(s, e, e.args[0])
    return t


def rx_call(s, e, n):
    kw = kwargs(e)
    if n == "escape":
        raise Again(e, "escaping text")
    flags = kw.pop("flags", None) or (e.args.pop() if n == "compile" and len(e.args) == 2 and not hasattr(e, "flags") else None)
    e.flags = getattr(e, "flags", None) or flags
    e.keywords = [k for k in e.keywords if k.arg != "flags"]
    if not e.args or any(isinstance(a, ast.Starred) for a in e.args):
        raise Refused(e.lineno, "these arguments are not supported yet")
    if n == "compile":
        return compiled(s, e)
    if n in ("match", "search", "fullmatch", "findall", "finditer") and len(e.args) == 3:
        e.flags = e.args.pop()
    if not hasattr(e, "alias"):
        c = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(ast.copy_location(ast.Name("re", ast.Load()), e), "compile", ast.Load()), e), [e.args[0]], []), e)
        c.__class__ = Compiled
        c.flags = e.flags
        e.alias = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(c, n, ast.Load()), e), e.args[1:], e.keywords), e)
    t = s.ev(e.alias)
    e.lazy, e.cg = s.lazy(e.alias), lambda: s.g(e.alias)
    return t


class Compiled(ast.Call):
    """re.compile(...) implied by re.match(...) and similar calls."""


def match_type(s, e, p):
    t, m = s.fresh(e, "match")
    if not p.fs <= m.fs:
        m.fs |= p.fs
        ty.bump()
    return t


def m_pat(s, e, b, m, L):
    x, p = e.func.value, b.p("pat")
    r, sure, _, _ = rx_info(p, L, m in ("findall", "split") or m in ("sub", "subn") and any(isinstance(a, ast.Constant) and "\\" in str(a.value) for a in [*e.args[:1], *(k.value for k in e.keywords if k.arg == "repl")]))
    names = {"sub": ["repl", "string", "count"], "subn": ["repl", "string", "count"], "split": ["string", "maxsplit"]}.get(m, ["string", "pos", "endpos"])
    args = dict(zip(names, e.args))
    if len(e.args) > len(names) or any(k.arg not in names or k.arg in args for k in e.keywords):
        raise Refused(L, f"these arguments of {m} are not supported yet")
    args.update(kwargs(e))
    if "endpos" in args:
        # As if the text ended there.
        if any(isinstance(n, ast.Attribute) and n.attr in ("string", "endpos") for n in ast.walk(s.module)):
            raise Refused(L, f"these arguments of {m} are not supported yet")
        if not hasattr(e, "ends"):
            at = lambda n: ast.copy_location(n, e)
            e.ends = at(ast.Subscript(args["string"], at(ast.Slice(None, at(ast.Call(at(Native("max", ast.Load())), [args["endpos"], at(ast.Constant(0))], [])), None)), ast.Load()))
        args["string"] = e.ends
        del args["endpos"]
    text, repl = args.get("string"), args.get("repl")
    if text is None or m in ("sub", "subn") and repl is None:
        raise Refused(L, f"these arguments of {m} are not supported yet")
    const = isinstance(repl, ast.Constant)
    for k, a in args.items():
        if k == "repl":
            continue
        s.only(a, s.ev(a), {"str"} if k == "string" else {"int", "bool"}, f".{m}()")
    num_ = next((args[k] for k in ("pos", "count", "maxsplit") if k in args), None)
    es = [x, text] + ([num_] if num_ is not None else [])
    two = lambda f: s.seq(es, [s.g(y) for y in es], f)
    if m in ("match", "fullmatch", "search"):
        res = s.result(e)
        flow(T("none"), res), flow(match_type(s, e, p), res)
        tail = "" if m == "search" else ", true" if m == "fullmatch" else ", false"
        e.cg = lambda: two(lambda q, t, n=None: f"rx_{'search' if m == 'search' else 'match'}({q}, {t}, {f'OI(num({n}))' if n else 'OI()'}{tail})")
        return res
    if m == "finditer":
        e.cg = lambda: two(lambda q, t, n=None: f"rx_iter({q}, {t}{f', OI(num({n}))' if n else ''})")
        return lazy(e, s, match_type(s, e, p))
    if m == "findall":
        t, q = s.fresh(e, "list")
        q = resized(q)
        flow(T("str") if r.groups < 2 else tup(s, e, [T("str")] * r.groups), q.e)
        plain = "Str" if r.groups < 2 else f"Tup<{', '.join(['Str'] * r.groups)}>"
        more = lambda n: f", OI(num({n}))" if n else ""
        e.cg = lambda: two(lambda a, b, n=None: f"rx_all<{plain}>({a}, {b}{more(n)})" if ctype(q.e) == plain else f"list_<{ctype(q.e)}>(rx_all<{plain}>({a}, {b}{more(n)}), {L})")
        return t
    if m == "split":
        t, q = s.fresh(e, "list")
        q = resized(q)
        flow(T("str") if len(sure) == r.groups else T("str", "none"), q.e)
        plain = ctype(T("str") if len(sure) == r.groups else T("str", "none"))
        e.cg = lambda: two(lambda a, b, n="Int(0)": f"rx_split<{plain}>({a}, {b}, num({n}))" if ctype(q.e) == plain else f"list_<{ctype(q.e)}>(rx_split<{plain}>({a}, {b}, num({n})), {L})")
        return t
    done = T("str")
    if m == "subn":
        done = tup(s, e, [T("str"), T("int")])
    if not const and not isinstance(repl, ast.Lambda) and not (isinstance(repl, ast.Name) and getattr(repl.d and repl.d.find().var, "fun", None) is not None) and s.ev(repl).kinds == {"func"}:
        # A function that the program chooses while it runs.
        from infer import Slot
        if not hasattr(e, "chosen"):
            f, c = (ast.copy_location(Slot(f"w{id(e) % 9999991}_{x}", ast.Load()), e) for x in "fc")
            e.chosen = ast.copy_location(ast.Call(f, [c], []), e)
        f, c = e.chosen.func, e.chosen.args[0]
        f.fixed, c.fixed = s.ev(repl), match_type(s, e, p)
        out = s.ev(e.chosen)
        if out.kinds and "str" not in out.kinds:
            raise Refused(L, "a replacement function must return text")
        put = lambda: f"put(o, {s.g(e.chosen)});" if out.kinds == {"str"} else f"put(o, want<Str>({s.g(e.chosen)}, {L}, E_Type));"
        es = [x, repl, text] + ([num_] if num_ is not None else [])
        e.cg = lambda: s.seq(es, [s.g(y) for y in es], lambda a, w, b, n="Int(0)": f"({{ auto {f.id} = {w}; rx_{m}({a}, {b}, num({n}), [&](std::string& o, RxCur& c) {{ auto {c.id} = c.get(); {put()} }}); }})")
        return done
    if not const and not isinstance(repl, ast.Lambda) and not (isinstance(repl, ast.Name) and getattr(repl.d and repl.d.find().var, "fun", None) is not None) and s.ev(repl).kinds == {"str"}:
        es = [x, repl, text] + ([num_] if num_ is not None else [])
        e.cg = lambda: s.seq(es, [s.g(y) for y in es], lambda a, w, b, n="Int(0)": f"({{ auto rx = {a}; RxText w(rx, {w}, {L}); rx_{m}(rx, {b}, num({n}), [&](std::string& o, RxCur& c) {{ w.put(o, c); }}); }})")
        return done
    if const:
        parts = r.template(repl.value) if isinstance(repl.value, str) else r.no("such a replacement")
        code = lambda: " ".join(f"rx_put(o, c, {q});" if isinstance(q, int) else f"put(o, T_({cstr_(q)}));" for q in parts if q != "")
    else:
        if repl.__class__.__name__ not in ("Lambda", "Name"):
            raise Refused(L, "the replacement must be constant text or a function")
        if isinstance(repl, ast.Name) and getattr(repl.d and repl.d.find().var, "fun", None) is None:
            raise Refused(L, "the replacement must be constant text or a function")
        from infer import Dead
        try:
            out = s.apply(repl, [match_type(s, e, p)], e)
        except Dead:
            if s.final:
                raise
            e.cg = lambda: "Str()"
            return done  # it may call this function again, whose type is not known yet
        if "str" not in out.kinds:
            raise Refused(L, "a replacement function must return text")
        code = lambda: f"put(o, {'' if out.kinds == {'str'} else 'want<Str>'}({repl.fcode()}(c.get()){'' if out.kinds == {'str'} else f', {L}, E_Type'}));"
    e.cg = lambda: two(lambda a, b, n="Int(0)": f"rx_{m}({a}, {b}, num({n}), [&](std::string& o, RxCur& c) {{ {code()} }})")
    return done


def cstr_(x):
    from infer import cstr
    return cstr(x)


def full_(name):
    from infer import class_text
    return class_text(name)



def whole_only(e):
    """m[0], m.group() or m.group(0)."""
    a = [e.slice] if isinstance(e, ast.Subscript) else e.args
    return not a or len(a) == 1 and isinstance(a[0], ast.Constant) and a[0].value == 0


def group_index(s, r, a, line):
    v = a.value if isinstance(a, ast.Constant) else None
    i = {n: k for k, n in r.names.items()}.get(v) if isinstance(v, str) else v
    if type(i) is not int or not 0 <= i <= r.groups:
        raise Refused(line, "a group must be a constant number or name that the pattern has")
    return i


def group(s, e, b, args):
    """m[1] and m.group(1, "name")."""
    if len(args) > 1 and (not all(isinstance(a, ast.Constant) for a in args) or len({(r.groups, tuple(sorted(r.names.items()))) for r in b.p("match").fs}) > 1):
        # Each group is looked up when the program runs.
        for a in args:
            s.ev(a)
        s.ob(e, "group", False, "IndexError", f"{ast.unparse(e)} names groups of the pattern")
        t = tup(s, e, [T("none", "str") for _ in args])
        one = ctype(T("none", "str"))
        e.cg = lambda: s.seq([e.func.value, *args], [s.g(e.func.value), *map(s.g, args)], lambda m, *q: f"({{ auto m = {m}; {ctype(t)}{{{', '.join(f'rx_grp<{one}>(m, rx_which(m, {k}, {e.lineno}))' for k in q)}}}; }})")
        return t
    mixed = len(args) == 1 and len({(r.groups, tuple(sorted(r.names.items()))) for r in b.p("match").fs}) > 1 and not whole_only(e)
    r, sure, digits, _ = rx_info(b.p("match"), e.lineno, not whole_only(e) and not mixed)
    if len(args) == 1 and not isinstance(args[0], ast.Constant) or mixed:
        # The name or number is only known at run time.
        k = s.ev(args[0])
        x = e.value if isinstance(e, ast.Subscript) else e.func.value
        s.ob(e, "group", False, "IndexError", f"{ast.unparse(args[0])} is a group of the pattern")
        every = not mixed and r.groups and len(sure) >= r.groups
        if mixed and isinstance(args[0], ast.Constant):
            key = args[0].value
            at = lambda r: next((k for k, n in r.names.items() if n == key), None) if isinstance(key, str) else key if key <= r.groups else None
            every = all(r.pattern for r in b.p("match").fs) and any(at(r) for r in b.p("match").fs) and all(at(r) is None or at(r) == 0 or at(r) in r.sure for r in b.p("match").fs)
        t = T("str") if every else T("none", "str")
        e.pure = True
        e.cg = lambda: f"({{ auto m = {s.g(x)}; rx_grp<{ctype(t)}>(m, rx_which(m, {s.g(args[0])}, {e.lineno})); }})"
        return t
    idx = [group_index(s, r, a, e.lineno) for a in args] or [0]
    ts = [T("str") if i == 0 or i in sure else T("none", "str") for i in idx]
    x = e.value if isinstance(e, ast.Subscript) else e.func.value
    e.pure = True
    if len(idx) == 1:
        e.digits = idx[0] in digits and ts[0].kinds == {"str"}
        e.cg = lambda: f"rx_grp<{ctype(ts[0])}>({s.g(x)}, {idx[0]})"
        return ts[0]
    t = tup(s, e, ts)
    e.cg = lambda: f"({{ auto m = {s.g(x)}; {ctype(t)}({', '.join(f'rx_grp<{ctype(q)}>(m, {i})' for i, q in zip(idx, ts))}); }})"
    return t


def m_match(s, e, b, m, L):
    x = e.func.value
    if m == "expand":
        t, = plain(s, e, 1)
        s.only(e.args[0], t, {"str"}, "a replacement")
        s.ob(e, "pattern", False, "re.error", f"{ast.unparse(e.args[0])} is a valid replacement")
        e.cg = lambda: f"rx_expand({s.g(x)}, {s.g(e.args[0])}, {L})"
        return T("str")
    if m in ("groups", "groupdict") and [k.arg for k in e.keywords] == ["default"] and not e.args:
        e.args, e.keywords = [e.keywords[0].value], []
    if m == "groups" and not e.args and not e.keywords and len({r.groups for r in b.p("match").fs}) > 1:
        # The number of groups depends on the pattern.
        t, p = s.fresh(e, "tuple")
        ty.collapse(p)
        flow(T("str") if all(len(r.sure) == r.groups for r in b.p("match").fs) else T("none", "str"), p.e)
        e.cg = lambda: f"rx_groups<{ctype(p.e)}>({s.g(x)})"
        return t
    several = len({(r.groups, tuple(sorted(r.names.items()))) for r in b.p("match").fs}) > 1
    if m in ("start", "end", "span") and len(e.args) == 1 and not e.keywords and (several and not whole_only(e) or not isinstance(e.args[0], ast.Constant)):
        s.ob(e, "group", False, "IndexError", f"{ast.unparse(e.args[0])} is a group of the pattern")
        which = lambda: f"auto m = {s.g(x)}; int i = 2 * rx_which(m, {s.g(e.args[0])}, {L});"
        s.ev(e.args[0])
        if m != "span":
            e.cg = lambda: f"({{ {which()} rx_off(m, i{' + 1' if m == 'end' else ''}); }})"
            return T("int")
        t = tup(s, e, [T("int"), T("int")])
        e.cg = lambda: f"({{ {which()} Tup<Int, Int>(rx_off(m, i), rx_off(m, i + 1)); }})"
        return t
    if m == "groupdict" and several and not e.args and not e.keywords:
        t, p = s.fresh(e, "dict")
        flow(T("str"), p.k), flow(T("none", "str"), p.v)
        e.cg = lambda: f"rx_dict<{ctype(t)}, {ctype(p.v)}>({s.g(x)})"
        return t
    r, sure, _, _ = rx_info(b.p("match"), L, m != "group" and not (m in ("start", "end", "span") and whole_only(e)))
    if e.keywords:
        raise Refused(L, "these arguments are not supported yet")
    if m == "group":
        return group(s, e, b, e.args)
    e.pure = True
    if m in ("start", "end", "span"):
        i = group_index(s, r, e.args[0], L) if e.args else 0
        if m != "span":
            e.cg = lambda: f"rx_off({s.g(x)}, {2 * i + (m == 'end')})"
            return T("int")
        t = tup(s, e, [T("int"), T("int")])
        e.cg = lambda: f"({{ auto m = {s.g(x)}; Tup<Int, Int>(rx_off(m, {2 * i}), rx_off(m, {2 * i + 1})); }})"
        return t
    other = e.args[0] if e.args else None
    if other is not None and not (m == "groups" and isinstance(other, ast.Constant) and isinstance(other.value, str)):
        raise Refused(L, "a default for missing groups is not supported yet")
    ts = [T("str") if i in sure else T("none", "str") for i in range(1, r.groups + 1)]
    if m == "groups":
        if not ts:
            raise Refused(L, "groups() on a pattern without groups is not supported yet")
        if other is not None:
            t = tup(s, e, [T("str")] * r.groups)
            maybe = ctype(T("none", "str"))
            e.cg = lambda: f"({{ auto m = {s.g(x)}; {ctype(t)}({', '.join(f'({{ auto g = rx_grp<{maybe}>(m, {i + 1}); isk<{maybe}, None>(g) ? S_({cstr_(other.value)}) : want<Str>(g, {L}); }})' for i in range(r.groups))}); }})"
            return t
        t = tup(s, e, ts)
        e.cg = lambda: f"({{ auto m = {s.g(x)}; {ctype(t)}({', '.join(f'rx_grp<{ctype(q)}>(m, {i + 1})' for i, q in enumerate(ts))}); }})"
        return t
    t, p = s.fresh(e, "dict")
    flow(T("str"), p.k)
    for i in r.names:
        flow(ts[i - 1], p.v)
    e.cg = lambda: f"({{ auto m = {s.g(x)}; auto r = mk<{ctype(t)[4:-1]}>(); " + " ".join(f"r->set(S_({cstr_(k)}), co<{ctype(p.v)}>(rx_grp<{ctype(ts[i - 1])}>(m, {i})));" for i, k in r.names.items()) + " r; })"
    return t


def rx_attr(s, e, b):
    b = s.only(e.value, b, {"match", "pat"}, f".{e.attr}", "AttributeError")
    if b.kinds == {"match"}:
        r, _, _, always = rx_info(b.p("match"), e.lineno, False)
        if e.attr == "lastgroup":
            t = T("str") if always else T("none", "str")
            e.cg = lambda: f"rx_last<{ctype(t)}>({s.g(e.value)})"
            return t
        if e.attr == "lastindex":
            e.cg = lambda: f"rx_lastindex({s.g(e.value)})"
            return T("none", "int")
        if e.attr == "re":
            t, p = s.fresh(e, "pat")
            p.fs |= b.p("match").fs
            e.cg = lambda: f"{s.g(e.value)}->rx"
            return t
        if e.attr == "string":
            e.cg = lambda: f"{s.g(e.value)}->s"
            return T("str")
    if b.kinds == {"pat"} and e.attr == "pattern":
        e.cg = lambda: f"([](RxP r) {{ return Str(r->text, strlen(r->text)); }}({s.g(e.value)}))"
        return T("str")
    if b.kinds == {"pat"} and e.attr == "groups":
        e.cg = lambda: f"Int({s.g(e.value)}->ng)"
        return T("int")
    raise Refused(e.lineno, f"{e.attr} is not supported on regular expressions yet")


def m_dec(s, e, b, m, L):
    x, ts = e.func.value, plain(s, e, 0, 2, ("rounding",))
    if m in ("copy_sign", "compare", "max", "min") and len(e.args) == 1 and not e.keywords:
        y = e.args[0]
        s.only(y, ts[0], {"dec"} if m == "copy_sign" else {"dec", "int"}, m)
        code = {"copy_sign": "a.neg = b.neg; a", "compare": "int c = cmp_dec(a, b); Dec{Int(c ? 1 : 0), 0, c < 0}"}.get(m)
        if code is None:
            raise Refused(L, f"Decimal.{m} is not supported yet")
        e.cg = lambda: s.seq([x, y], [s.g(x), f"dec_({s.g(y)})"], lambda p, q: f"({{ Dec a = {p}; Dec b = {q}; {code}; }})")
        return T("dec")
    m = "to_integral_value" if m in ("to_integral", "to_integral_exact") else m
    if m in ("quantize", "to_integral_value"):
        q = e.args[0] if m == "quantize" and e.args else None
        r = kwargs(e).get("rounding") or (e.args[1] if len(e.args) > 1 else None)
        if (m == "quantize") != (q is not None):
            raise Refused(L, f"these arguments of {m} are not supported yet")
        if r is not None:
            s.only(r, s.ev(r), {"str"}, m)
        if q is not None:
            if s.only(q, ts[0], {"dec"}, m).kinds != {"dec"}:
                raise Refused(L, "quantize needs a Decimal")
            s.ob(e, "quantize", False, "InvalidOperation", f"{ast.unparse(e)[:60]} fits in 28 digits")
        es = [x] + ([q] if q is not None else []) + ([r] if r is not None else [])
        e.cg = lambda: s.seq(es, [s.g(y) for y in es], lambda *v: f"{'quantize_' if q is not None else 'to_integral'}({', '.join(v)}{'' if r is not None else ', CTXR'}, {L})")
        return T("dec")
    if m == "scaleb" and len(e.args) == 1 and not e.keywords:
        s.only(e.args[0], ts[0], {"int", "bool"}, m)
        s.ob(e, "quantize", False, "InvalidOperation", f"{ast.unparse(e)[:60]} is in range")
        e.cg = lambda: s.seq([x, e.args[0]], [s.g(x), f"num({s.g(e.args[0])})"], lambda p, q: f"({{ Dec a = {p}; Int b = {q}; if (cmp(b, Int(-900000)) < 0 || cmp(b, Int(900000)) > 0) stop(\"scaleb with such a large argument is not supported by the experiment\", {L}); o_mul(a, Dec{{Int(1), b.i()}}, {L}); }})")
        return T("dec")
    if e.args or e.keywords:
        raise Refused(L, f"these arguments of {m} are not supported yet")
    if m in ("is_finite", "is_nan", "is_infinite"):
        e.cg = lambda: f"(({s.g(x)}).e {dict(is_finite='< INF_E', is_nan='== NAN_E', is_infinite='== INF_E')[m]})"
        return T("bool")
    if m == "is_signed":
        e.cg = lambda: f"([](const Dec& d) {{ return d.neg || cmp(d.c, Int(0)) < 0; }}({s.g(x)}))"
        return T("bool")
    if m == "sqrt":
        s.ob(e, "sqrt", False, "InvalidOperation", f"{ast.unparse(x)} is not negative")
        e.cg = lambda: f"d_sqrt({s.g(x)}, {L})"
        return T("dec")
    if m == "adjusted":
        e.cg = lambda: f"([](const Dec& d) {{ fin(d, 0); return d.c.v ? Int(d.e + digits_(d.c) - 1) : Int(d.e); }}({s.g(x)}))"
        return T("int")
    if m == "is_zero":
        e.cg = lambda: f"(!truth({s.g(x)}))"
        return T("bool")
    e.cg = lambda: f"normalize_({s.g(x)}, {L})" if m == "normalize" else f"({{ Dec d = {s.g(x)}; d.neg = false; d; }})"
    return T("dec")


def time_call(s, e, n):
    L, kw = e.lineno, kwargs(e)
    fields = {"date": ["year", "month", "day"], "datetime": ["year", "month", "day", "hour", "minute", "second", "microsecond"],
              "timedelta": ["days", "seconds", "microseconds", "milliseconds", "minutes", "hours", "weeks"]}
    if n in fields:
        ts = plain(s, e, 0 if n == "timedelta" else min(3, len(e.args)), len(fields[n]), fields[n])
        given = dict(zip(fields[n], e.args)) | kw
        if n != "timedelta" and not {"year", "month", "day"} <= set(given):
            raise Refused(L, f"{n} needs a year, month and day")
        for x in given.values():
            t = s.ev(x)
            s.only(x, t, {"int", "bool", "float"} if n == "timedelta" else {"int", "bool"}, n)
        s.ob(e, "date", False, "OverflowError" if n == "timedelta" else "ValueError", f"{ast.unparse(e)[:60]} is a valid {n}")
        names = [f for f in given]
        fn = {"date": "date_", "datetime": "dtm_", "timedelta": "delta_"}[n]

        def out(*q):
            q = dict(zip(names, q))
            return f"{fn}({', '.join(q.get(f, 'Int(0)') for f in fields[n])}, {L})"
        if any("float" in x.ty.kinds for x in given.values()):
            fn = "delta_parts"
        e.cg = lambda: s.seq(list(given.values()), [s.g(x) if fn == "delta_parts" else f"num({s.g(x)})" for x in given.values()], out)
        return T({"date": "date", "datetime": "dtm", "timedelta": "delta"}[n])
    if n == "date.fromisoformat":
        s.only(e.args[0], plain(s, e, 1)[0], {"str"}, n)
        s.ob(e, "date", False, "ValueError", f"{ast.unparse(e.args[0])} is a date")
        e.cg = lambda: f"date_iso({s.g(e.args[0])}, {L})"
        return T("date")
    if n == "date.fromordinal":
        s.only(e.args[0], plain(s, e, 1)[0], {"int"}, n)
        s.ob(e, "date", False, "ValueError", f"{ast.unparse(e.args[0])} is in the calendar")
        e.cg = lambda: f"from_ordinal({s.g(e.args[0])}, {L})"
        return T("date")
    if n == "datetime.strptime":
        s.only(e.args[0], plain(s, e, 2)[0], {"str"}, n)
        f = constant(s, e.args[1])
        if f is None:
            s.only(e.args[1], s.ev(e.args[1]), {"str"}, n)
            s.ob(e, "date", False, "ValueError", f"{ast.unparse(e.args[0])} matches the format")
            e.cg = lambda: s.seq(e.args, [s.g(e.args[0]), s.g(e.args[1])], lambda x, y: f"strptime_({x}, {y}, {L})")
            return T("dtm")
        if not isinstance(f, str) or set(re.findall("%(.?)", f)) - set("YmdyHMSfbBaAIpjzZ%"):
            raise Refused(L, "this date format is not supported yet")
        s.ob(e, "date", False, "ValueError", f"{ast.unparse(e.args[0])} matches {f!r}")
        e.cg = lambda: f"strptime_({s.g(e.args[0])}, S_({cstr_(f)}), {L})"
        return T("dtm")
    raise Refused(L, f"datetime.{n} is not supported yet")


def time_attr(s, e, b):
    k = {"days": {"delta"}, "seconds": {"delta"}, "microseconds": {"delta"}, "year": {"date", "dtm"}, "month": {"date", "dtm"}, "day": {"date", "dtm"}}.get(e.attr, {"dtm"} if e.attr in ("hour", "minute", "second", "microsecond") else set())
    good = b.kinds & k
    if len(good) != 1:
        raise Refused(e.lineno, f"{e.attr} is not supported on this value yet")
    s.only(e.value, b, good, f".{e.attr}", "AttributeError")
    code = {"days": "x.d", "seconds": "x.us / 1000000", "microseconds": "x.us % 1000000", "year": "ymd(x.d).y", "month": "ymd(x.d).m", "day": "ymd(x.d).d",
            "hour": "x.us / 3600000000L", "minute": "x.us / 60000000 % 60", "second": "x.us / 1000000 % 60", "microsecond": "x.us % 1000000"}[e.attr]
    e.cg = lambda: f"({{ auto x = {s.g(e.value)}; Int({code}); }})"
    return T("int")


def m_date(s, e, b, m, L):
    x = e.func.value
    if m == "replace":
        fields = ("year", "month", "day", *(("hour", "minute", "second", "microsecond") if "dtm" in b.kinds else ()))
        plain(s, e, 0, len(fields), fields)
        kw = dict(zip(fields, e.args)) | kwargs(e)
        for v in kw.values():
            s.only(v, s.ev(v), {"int"}, "replace")
        s.ob(e, "date", False, "ValueError", "the new date is valid")
        names = list(kw)
        e.cg = lambda: s.seq([x, *kw.values()], [s.g(x), *(s.g(v) for v in kw.values())], lambda p, *q: f"replace_({p}, {', '.join('OI(' + dict(zip(names, q))[k] + ')' if k in names else 'OI()' for k in fields)}, {L})")
        return b.view({next(iter(b.kinds & {"date", "dtm"}))})
    if m == "isocalendar":
        plain(s, e, 0)
        t = tup(s, e, [T("int")] * 3)
        if t.p("tuple").names is None:
            t.p("tuple").names = ty.Names(("year", "week", "weekday"))
        e.cg = lambda: f"isocal(({s.g(x)}).d)"
        return t
    if m == "isoformat" and (e.args or e.keywords) and b.kinds == {"dtm"}:
        ts = plain(s, e, 0, 2, ("sep", "timespec"))
        given = dict(zip(("sep", "timespec"), e.args)) | kwargs(e)
        for v in given.values():
            s.only(v, s.ev(v), {"str"}, m)
        s.ob(e, "format", all(isinstance(v, ast.Constant) for v in given.values()) and len(getattr(given.get("sep"), "value", "T")) == 1 and getattr(given.get("timespec"), "value", "auto") in ("auto", "hours", "minutes", "seconds", "milliseconds", "microseconds"), "ValueError", "the way to write the time is known")
        e.cg = lambda: s.seq([x, *given.values()], [s.g(x), *(s.g(v) for v in given.values())], lambda p, *q: (lambda w: f"isoformat_({p}, {w.get('sep', 'S_(\"T\")')}, {w.get('timespec', 'S_(\"auto\")')}, {L})")(dict(zip(given, q))))
        return T("str")
    ts = plain(s, e, 1 if m == "strftime" else 0)
    e.pure = True
    if m == "strftime":
        s.only(e.args[0], ts[0], {"str"}, m)
        s.ob(e, "format", isinstance(e.args[0], ast.Constant) and not set(re.findall("%(.?)", e.args[0].value)) - set("YmdyHIMSfpAaBbjFTzZeCwuUWVGXRDxrchnt%"), "ValueError", "the format is supported")
        e.cg = lambda: s.seq([x, e.args[0]], [s.g(x), s.g(e.args[0])], lambda p, q: f"strftime_({p}, {q}, {L})")
        return T("str")
    if m == "isoformat":
        e.cg = lambda: f"isoformat_({s.g(x)})"
        return T("str")
    if m == "date":
        e.cg = lambda: f"Date{{({s.g(x)}).d}}"
        return T("date")
    e.cg = lambda: {"weekday": f"weekday_(({s.g(x)}).d)", "isoweekday": f"add(weekday_(({s.g(x)}).d), Int(1))", "toordinal": f"Int(({s.g(x)}).d)"}[m]
    return T("int")


m_dtm = m_date


def m_delta(s, e, b, m, L):
    plain(s, e, 0)
    e.pure = True
    e.cg = lambda: f"total_seconds({s.g(e.func.value)})"
    return T("float")


def m_int(s, e, b, m, L):
    plain(s, e, 0)
    e.pure = True
    if m == "bit_length":
        e.cg = lambda: f"bit_length(num({s.g(e.func.value)}))"
        return T("int")
    e.cg = lambda: f"pop_count(num({s.g(e.func.value)}))"
    return T("int")


def m_float(s, e, b, m, L):
    plain(s, e, 0)
    e.pure = True
    e.cg = lambda: f"({{ double x = {s.g(e.func.value)}; std::isfinite(x) && x == std::floor(x); }})"
    return T("bool")


# ----- methods -----
real_ = {"int": int, "str": str, "bool": bool, "float": float, "list": list, "dict": dict, "set": set, "tuple": tuple, "range": range, "date": datetime.date, "dtm": datetime.datetime, "delta": datetime.timedelta}
other_ = {"func": lambda: 0, "iter": (x for x in ()), "exc": BaseException(), "match": __import__("re").match("", ""), "pat": re.compile("")}


def method(s, e):
    fn = e.func
    b, m, L = s.ev(fn.value), fn.attr, e.lineno
    if m == "__new__" and b.kinds == {"cls"} and len(e.args) == 1 and not e.keywords:
        return blank(s, e)
    if m == "__getitem__" and len(e.args) == 1 and not any(k.startswith("obj:") for k in b.kinds):
        if not hasattr(e, "alias"):
            e.alias = ast.copy_location(ast.Subscript(fn.value, e.args[0], ast.Load()), e)
        t = s.ev(e.alias)
        e.cg = lambda: s.g(e.alias)
        return t
    if m in ("keys", "values", "items") and not e.args:
        # An object of a class based on dict: take the view of the dictionary inside.
        for k in b.kinds:
            data = getattr(b.p(k).cls.node, "storage", None) if k.startswith("obj:") else None
            if data and m not in b.p(k).cls.methods:
                if b.kinds != {k}:
                    raise Refused(L, f".{m}() on one of several types is not supported yet")
                if not hasattr(e, "alias"):
                    e.alias = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(ast.copy_location(ast.Attribute(fn.value, data, ast.Load()), e), m, ast.Load()), e), [], []), e)
                t = s.ev(e.alias)
                e.lazy, e.is_view, e.is_keys = s.lazy(e.alias), getattr(e.alias, "is_view", False), getattr(e.alias, "is_keys", False)
                e.cg = lambda: s.g(e.alias)
                return t
    # A method that was written out for one type before more types were known.
    mixed = any(h[0] == "a method of several types" and h[1:4] == ty.place(e)[:3] for h in s.module.hints)
    own = {"str": STR, "list": LIST, "range": {"index", "count"}, "tuple": {"index", "count"} if len(b.kinds) > 1 or mixed else (), "deque": DEQUE, "dict": DICT, "set": SET, "pat": PAT, "match": MATCH, "dec": DEC, "date": DATE, "dtm": DATE | {"date"}, "delta": {"total_seconds"}, "int": {"bit_length", "bit_count"}, "float": {"is_integer"}}
    if m == "pop" and len(e.args) == 2 and "dict" in b.kinds:
        own = {"dict": DICT}  # only a dictionary takes a value for a missing key
    if len(b.kinds - {"none"}) > 1 and all(k.startswith("obj:") for k in b.kinds - {"none"}):
        b = s.only(fn.value, b, b.kinds - {"none"}, f".{m}()", "AttributeError")
        e.ordered = True  # each case computes its own copy of the arguments
        return s.arms(e, fn.value, b, lambda x: ast.Call(ast.copy_location(ast.Attribute(x, m, ast.Load()), e), again(e.args), again(e.keywords)))
    if "tuple" in b.kinds and any(c.named and m in c.methods for c in s.classes.values()):
        names = b.p("tuple").names
        if b.p("tuple").lost or b.kinds - {"tuple", "none"}:
            raise Refused(L, f".{m}() of a value that may be a named tuple or something else is not supported yet")
        if "none" in b.kinds and names and names.owner and m in names.owner.methods:
            b = s.only(fn.value, b, {"tuple"}, f".{m}()", "AttributeError")
    names = b.p("tuple").names if b.kinds == {"tuple"} else None
    if names and names.owner is not None:
        c = names.owner
        if m in c.methods:
            return s.call_fun(e, c.methods[m], [(fn.value, b)] + positional(s, e, c.methods[m], 1), e.keywords)
        if m in ("_replace", "_asdict") and not e.args and s.impure(fn.value):
            raise Again(e, "a method of a value just made")
        if m in ("_replace", "_asdict") and not e.args:
            if not hasattr(e, "alias"):
                get = lambda n: ast.Attribute(fn.value, n, ast.Load())
                kw = {k.arg: k.value for k in e.keywords}
                if set(kw) == {None} and m == "_replace":
                    raise Again(e, f"replace by name:{','.join(names)}")
                if set(kw) - set(names):
                    raise Refused(L, "_replace with an unknown field")
                e.alias = ast.Dict([ast.Constant(n) for n in names], [get(n) for n in names]) if m == "_asdict" else ast.Call(ast.Name(c.name, ast.Load()), [], [ast.keyword(n, x) for n, x in kw.items()] + [ast.keyword(n, get(n)) for n in names if n not in kw])
                for x in ast.walk(e.alias):
                    if not hasattr(x, "lineno"):
                        x.lineno, x.col_offset = L, 0
            t = construct(s, e.alias, c) if m == "_replace" else s.ev(e.alias)
            e.cg = lambda: (e.alias.cg() if m == "_replace" else s.g(e.alias))
            return t
    if b.kinds - {"none"} == {"tuple"} and m in (b.p("tuple").names or ()):
        return held_call(s, e, s.ev(fn))
    for k in b.kinds if len(b.kinds - {"none"}) == 1 else ():
        if k.startswith("obj:") and m not in b.p(k).cls.methods and m in b.p(k).cls.sure:
            # A function stored in a field.
            return held_call(s, e, s.ev(fn))
    if m == "send" and "iter" in b.kinds and all(k in ("iter", "none") or k.startswith("obj:Generator_") for k in b.kinds):
        raise Again(e, "send() on any generator")
    objs = {k for k in b.kinds if k.startswith("obj:")}
    if objs and "iter" in b.kinds and m in ("close", "throw"):
        raise Refused(L, f".{m}() of a value that may be a generator or something else is not supported yet")
    if len(objs) > 1 and not any(m in own.get(k, ()) for k in b.kinds):
        b = s.only(fn.value, b, objs, f".{m}()", "AttributeError")
        e.ordered = True  # each case computes its own copy of the arguments
        return s.arms(e, fn.value, b, lambda x: ast.Call(ast.copy_location(ast.Attribute(x, m, ast.Load()), e), again(e.args), again(e.keywords)))
    good = {k for k in b.kinds if m in own.get(k, ()) or k.startswith("obj:") and m in b.p(k).cls.methods}
    if b.kinds == {"cls"} and not e.keywords and (f := next((f for f in s.r.funs.values() if f.name == f"class_call_{m}_"), None)):
        return s.call_fun(e, f, [(fn.value, b)] + positional(s, e, f, 1), [])
    from methods import METHODS
    can = [k for k in b.kinds if k in real_ and hasattr(real_[k], m)] if len(b.kinds) > 1 else [*b.kinds]
    kind = can[0] if len(can) == 1 else ""
    if b.kinds == {"iter"} and m in ("read", "readline", "readlines") and not e.args and not e.keywords and b.p("iter").e.kinds == {"str"} and any(isinstance(n, ast.Attribute) and n.attr == "stdin" for n in ast.walk(s.module)):
        # sys.stdin that was passed on gives its remaining lines.
        if not hasattr(e, "alias"):
            x = {"read": lambda: ast.Call(ast.Attribute(ast.Constant(""), "join", ast.Load()), [fn.value], []), "readlines": lambda: ast.Call(ast.Name("list", ast.Load()), [fn.value], []), "readline": lambda: ast.Call(ast.Name("next", ast.Load()), [fn.value, ast.Constant("")], [])}[m]()
            for n in ast.walk(x):
                if n is not fn.value and "lineno" in n._attributes and not hasattr(n, "lineno"):
                    ast.copy_location(n, e)
                if isinstance(n, ast.Name) and not hasattr(n, "d"):
                    n.d = None
            e.alias = x
        t = s.ev(e.alias)
        e.lazy, e.cg = False, lambda: s.g(e.alias)
        return t
    if kind == "str" and m == "encode" and not mixed:
        raise Again(e, "method:str.encode")
    if kind == "str" and m in ("strip", "lstrip", "rstrip") and len(e.args) == 1 and isinstance(e.args[0], ast.Constant) and e.args[0].value is None:
        e.args = []
    most = {"str.replace": 2, "str.startswith": 1, "str.endswith": 1, "str.find": 2, "str.index": 2, "str.rfind": 1, "str.rindex": 1, "str.count": 1, "str.rsplit": 9, "list.index": 1}.get(f"{kind}.{m}", 0)
    if f"{kind}.{m}" in METHODS and len(e.args) + len(e.keywords) > most - (not good) or kind == "str" and m == "rsplit" and len(e.args) == 2 and isinstance(e.args[0], ast.Constant) and e.args[0].value is None:
        if mixed and kind == "tuple":
            return m_tuple(s, e, b, m, L)
        if mixed:
            raise Refused(L, f".{m}() with these arguments on one of several types is not supported yet")
        raise Again(e, f"method:{kind}.{m}")
    if kind == "set" and m in ("union", "intersection", "difference") and len(e.args) != 1 and not e.keywords:
        raise Again(e, "a set method with several arguments")
    if not good:
        from infer import Dead
        if not b.kinds - {"none"}:
            d = Dead(f"{ast.unparse(fn.value)} is always None here")
            d.says = (fn.value, "AttributeError", f"'@' object has no attribute '{m}'") if hasattr(fn.value, "cg") else None
            raise d
        real = real_
        if all((m not in b.p(k).cls.sure and m not in b.p(k).cls.fields or not b.p(k).cls.fields.get(m, T("func")).kinds & {"func"}) if k.startswith("obj:") else k in real and not hasattr(real[k], m) for k in b.kinds - {"none"}):
            s.plain_member(fn.value, b)
            d = Dead(f"{ast.unparse(fn.value)} has no method {m}")
            d.says = (fn.value, "AttributeError", f"'@' object has no attribute '{m}'") if hasattr(fn.value, "cg") else None
            raise d
        raise Refused(L, f"{'/'.join(sorted(b.kinds))} has no supported method {m}")
    if s.lazy(fn.value):
        raise Refused(L, "methods on iterators are not supported")
    two = m == "pop" and len(e.args) == 2 and good == {"dict"} and "list" in b.kinds
    if any(k in real_ and any(m in vars(c) for c in real_[k].__mro__[:-1]) for k in b.kinds - good - ({"list"} if two else set())) or any(k == "cls" or k in other_ and hasattr(other_[k], m) for k in b.kinds - good):
        if b.kinds == {"bool", "int"} and m in ("bit_length", "bit_count"):
            return m_int(s, e, b, m, L)
        raise Refused(L, f".{m}() on {' or '.join(sorted(b.kinds))} is not supported yet")
    b = s.only(fn.value, b, good, f".{m}()", "AttributeError")
    if two:
        fn.value.nar_exc, fn.value.nar_msg = "-1", "pop() with two arguments on what may not be a dictionary is not supported here by the experiment"
    if len(good) > 1:
        e.ordered = True  # each case computes its own copy of the arguments
        return s.arms(e, fn.value, b, lambda x: ast.Call(ast.copy_location(ast.Attribute(x, m, ast.Load()), e), again(e.args), again(e.keywords)))
    k = next(iter(good))
    if k.startswith("obj:"):
        f = b.p(k).cls.methods[m]
        return s.call_fun(e, f, [(fn.value, b)] + positional(s, e, f, 1), e.keywords)
    return globals()["m_" + k](s, e, b, m, L)


PAT = {"match", "fullmatch", "search", "findall", "finditer", "sub", "subn", "split"}
MATCH = {"group", "groups", "start", "end", "span", "groupdict", "expand"}
DATE = {"replace", "isocalendar", "isoformat", "weekday", "isoweekday", "toordinal", "strftime"}
DEC = {"scaleb", "is_signed", "is_finite", "is_nan", "is_infinite", "quantize", "to_integral_value", "normalize", "copy_abs", "is_zero", "sqrt", "adjusted", "compare", "copy_sign", "to_integral", "to_integral_exact"}
STR = {"split", "rsplit", "join", "splitlines", "partition", "rpartition", "format", "isdigit", "isdecimal", "isnumeric", "isalpha", "isalnum", "isspace", "isascii",
       "isupper", "islower", "startswith", "endswith", "strip", "lstrip", "rstrip", "upper", "lower", "capitalize", "title", "replace", "removeprefix",
       "removesuffix", "ljust", "rjust", "center", "zfill", "find", "rfind", "index", "rindex", "count", "swapcase", "casefold", "expandtabs", "isidentifier", "translate"}
LIST = {"append", "extend", "insert", "pop", "remove", "index", "count", "reverse", "sort", "clear", "copy"}
DEQUE = {"append", "appendleft", "extend", "pop", "popleft", "remove", "clear", "copy", "rotate", "extendleft", "reverse", "count", "index"}
DICT = {"total", "elements", "subtract", "get", "setdefault", "pop", "popitem", "keys", "values", "items", "update", "clear", "copy", "most_common", "move_to_end"}
SET = {"add", "discard", "remove", "pop", "update", "clear", "copy", "union", "intersection", "difference", "symmetric_difference", "issubset", "issuperset", "isdisjoint", "difference_update"}


def m_tuple(s, e, b, m, L):
    """index and count on what may also be another type; methods.py has them for a value that is always a tuple."""
    if not hasattr(e, "alias"):
        new = lambda n: ast.copy_location(n, e)
        e.alias = new(ast.Call(new(ast.Attribute(new(ast.Call(new(ast.Name("list", ast.Load())), [e.func.value], [])), m, ast.Load())), e.args, e.keywords))
        e.alias.func.value.func.d = None
    t = s.ev(e.alias)
    e.cg = lambda: s.g(e.alias)
    return t


def m_range(s, e, b, m, L):
    a, = plain(s, e, 1)
    if m == "index":
        s.ob(e, "found", False, "ValueError", f"{ast.unparse(e.args[0])} is in {ast.unparse(e.func.value)}")
    e.cg = lambda: f"m_{m}({s.g(e.func.value)}, {s.g(e.args[0])}, {L})"
    return T("int")


def m_str(s, e, b, m, L):
    fn = e.func
    if m == "format":
        return str_format(s, e)
    ts = plain(s, e, 0, 3, ("maxsplit", "sep", "keepends") if m in ("split", "rsplit") else ())
    e.pure = True
    args, kw = list(e.args), kwargs(e)
    for v in kw.values():
        s.ev(v)

    def simple(name, want=None):
        want = want or ["str"] * len(args)
        for a, w in zip(args, want):
            s.only(a, a.ty, {w, "bool"} if w == "int" else {w}, f".{m}()" if m != "replace" or a is args[0] else ".replace() 2")
        e.cg = lambda: s.seq([fn.value, *args], [s.g(fn.value)] + [f"num({s.g(a)})" if w == "int" else s.g(a) for a, w in zip(args, want)], lambda *q: f"{name}({', '.join(q)}, {L})")
    if m in ("split", "rsplit"):
        t, p = s.fresh(e, "list")
        resized(p)
        flow(T("str"), p.e)
        sep = args[0] if args else kw.get("sep")
        lim = args[1] if len(args) > 1 else kw.get("maxsplit")
        none = sep is None or sep.ty.kinds == {"none"}
        if lim is not None:
            s.only(lim, lim.ty, {"int"}, "maxsplit")
        if none:
            if m == "rsplit" and lim is not None:
                raise Refused(L, "rsplit on whitespace with a limit is not supported yet")
            e.cg = lambda: f"m_split({s.g(fn.value)}, {L})" if lim is None else s.seq([fn.value, lim], [s.g(fn.value), s.g(lim)], lambda x, y: f"m_split({x}, None(), {y}, {L})")
        else:
            free = "none" in sep.ty.kinds and m == "split"
            s.only(sep, sep.ty, {"str", "none"} if free else {"str"}, ".split()")
            s.ob(e, "sep", isinstance(sep, ast.Constant) and bool(sep.value), "ValueError", f"{ast.unparse(sep)} is not empty")
            e.cg = lambda: s.seq([fn.value, sep] + [lim] * (lim is not None), [s.g(q) for q in (fn.value, sep, lim) if q is not None], lambda x, y, z="Int(-1)": f"m_{m}({x}, {y}, {z}, {L})" if not free else f"split_any({x}, {y}, {z}, {'true' if lim is not None else 'false'}, {L})")
            if s.final:
                s.after = None
        return t
    if m == "splitlines":
        keep = args[0] if args else kw.get("keepends")
        if keep is not None and not isinstance(keep, ast.Constant):
            raise Refused(L, "splitlines needs a constant argument")
        t, p = s.fresh(e, "list")
        resized(p)
        flow(T("str"), p.e)
        e.cg = lambda: f"splitlines_keep({s.g(fn.value)})" if keep is not None and keep.value else f"m_splitlines({s.g(fn.value)}, {L})"
        return t
    if m in ("partition", "rpartition"):
        t = tup(s, e, [T("str")] * 3)
        simple("m_" + m)
        s.ob(e, "sep", isinstance(args[0], ast.Constant) and bool(args[0].value), "ValueError", f"{ast.unparse(args[0])} is not empty")
        return t
    if m == "join":
        a = args[0]
        el = s.elem(a, s.only(a, a.ty, {"list", "tuple", "deque", "dict", "set", "str", "range", "iter", "obj"}, ".join()"))
        if el.kinds - {"str"}:
            if not el.kinds & {"str"}:
                if len(el.kinds) == 1 and (k := next(iter(el.kinds))).startswith("obj:") and getattr(el.p(k).cls.node, "plain", None) == "str":
                    raise Again(a, "members of an enumeration that are text")
                raise Refused(L, f"join() needs text, not {'/'.join(sorted(el.kinds))}")
            s.ob(e, "type", False, "TypeError", f"every item of {ast.unparse(a)[:60]} is text")
        e.cg = lambda: s.seq([fn.value, a], [s.g(fn.value), s.itcode(a)], lambda x, y: f"m_join({x}, {y}, {L})")
        e.pure = not s.impure(a)
        return T("str")
    if m == "translate":
        t = s.only(args[0], args[0].ty, {"dict"}, "translate")
        flow(T("int"), t.p("dict").k)
        e.cg = lambda: s.seq([fn.value, args[0]], [s.g(fn.value), s.g(args[0])], lambda x, y: f"m_translate({x}, {y}, {L})")
        return T("str")
    from infer import STR_BOOL, STR_INT, STR_STR
    if m in STR_BOOL:
        if m in ("startswith", "endswith") and args[0].ty.kinds == {"tuple"}:
            e.cg = lambda: s.seq([fn.value, args[0]], [s.g(fn.value), s.g(args[0])], lambda x, y: f"m_{m}({x}, {y}, {L})")
        else:
            simple("m_" + m)
        return T("bool")
    if m in STR_STR:
        simple("m_" + m, {"ljust": ["int", "str"], "rjust": ["int", "str"], "center": ["int", "str"], "zfill": ["int"], "expandtabs": ["int"]}.get(m))
        return T("str")
    simple("m_" + m, ["str", "int"])
    if m in ("index", "rindex"):
        x, c = s.term(args[0]), s.term(fn.value)
        s.ob(e, "found", False, "ValueError", f"{ast.unparse(args[0])} occurs in {ast.unparse(fn.value)}")
    return T("int")


def str_format(s, e):
    """'{} {:>5}'.format(a, b) becomes an f-string."""
    import _string
    import string
    fn = e.func
    if not isinstance(fn.value, ast.Constant):
        raise Again(e, "a template known at run time")
    if not hasattr(e, "js"):
        vals, i, kw = [], 0, kwargs(e)
        for text, name, spec, conv in string.Formatter().parse(fn.value.value):
            if text:
                vals.append(ast.Constant(text))
            if name is None:
                continue
            def given(name):
                nonlocal i
                first, rest = _string.formatter_field_name_split(name)
                rest = list(rest)
                if rest:
                    # {0.name} and {0[1]}
                    x = given(str(first))
                    for is_attr, key in rest:
                        x = ast.copy_location(ast.Attribute(x, key, ast.Load()) if is_attr else ast.Subscript(x, ast.copy_location(ast.Constant(key), e), ast.Load()), e)
                    return x
                if name == "":
                    i += 1
                    if i > len(e.args) or any(isinstance(a, ast.Starred) for a in e.args):
                        raise Again(e, "a template known at run time")
                    return e.args[i - 1]
                if name.isdigit() and any(isinstance(a, ast.Starred) for a in e.args[:int(name) + 1]) or not name.isdigit() and None in kw:
                    raise Again(e, "a template known at run time")
                if name.isdigit() and int(name) >= len(e.args) or not name.isdigit() and name not in kw:
                    raise Refused(e.lineno, "this format template asks for a value that is not given")
                return e.args[int(name)] if name.isdigit() else kw[name]
            x = given(name)
            parts = []
            for text, inner, own, how in string.Formatter().parse(spec or ""):
                if text:
                    parts.append(ast.Constant(text))
                if own or how:
                    raise Refused(e.lineno, "this format template is not supported yet")
                if inner is not None:
                    parts.append(ast.FormattedValue(given(inner), -1, None))
            vals.append(ast.FormattedValue(x, ord(conv) if conv else -1, ast.JoinedStr(parts) if parts else None))
        e.js = ast.copy_location(ast.JoinedStr(vals), e)
        e.js.at_once = True  # all values are computed before the first turns into text
    t = s.ev(e.js)
    e.cg = lambda: s.g(e.js)
    return t


def nonempty(s, x):
    L = s.lenterm(x)
    return bool(L and s.st.range(L)[0] >= 1)


def shrink_fact(s, x, p, lo):
    """After removing one item the length is at least lo - 1."""
    L = s.lenterm(x)
    if L and lo - 1 > 0:
        s.st.add("0", L, -(lo - 1))


def m_list(s, e, b, m, L):
    fn = e.func
    x = fn.value
    e.pure = m in ("index", "count", "copy")
    if m == "sort":
        kw = kwargs(e)
        plain(s, e, 0, 0, ("key", "reverse"))
        p = collapse(b.p("list"))
        if p.e.kinds:
            key_type(s, kw.get("key"), p.e, e)
        if "reverse" in kw:
            s.ev(kw["reverse"])
        s.mutate(p, "set")
        e.cg = lambda: f"m_sort({s.g(x)}, {fn_code(s, kw.get('key')) if p.e.kinds else 'Id()'}, {s.truth(kw['reverse']) if 'reverse' in kw else 'false'}, {L})"
        return T("none")
    ts = plain(s, e, 0, 2)
    p = b.p("list")
    if m == "copy":
        t, r = s.fresh(e, "list")
        if p.shape is not None:
            if r.shape is None and not r.e.kinds:
                r.shape, r.n = [T() for _ in p.shape], len(p.shape)
                ty.bump()
            unify_shape(p, r)
        else:
            merge(collapse(r).e, p.e)
            resized(r)
        e.cg = lambda: f"m_copy({s.g(x)}, {L})"
        return t
    if m in ("append", "extend", "insert", "pop", "remove", "clear"):
        p = resized(p)
    else:
        p = collapse(p)
    two = lambda f, *cs: s.seq([x, *e.args], [s.g(x), *cs], lambda *q: f"{f}({', '.join(q)}, {L})")
    if m == "append":
        flow(ts[0], p.e)
        lo = s.st.range(s.lenterm(x))[0] if s.lenterm(x) else 0
        s.mutate(p, "grow")
        if s.lenterm(x):
            s.st.add("0", s.lenterm(x), -(lo + 1))
        e.cg = lambda: two("m_append", s.gs(e.args[0], p.e))
        return T("none")
    if m == "extend":
        flow(s.elem(e.args[0], ts[0]), p.e)
        s.mutate(p, "grow")
        e.cg = lambda: two("m_extend", s.itcode(e.args[0]))
        return T("none")
    if m == "insert":
        s.only(e.args[0], ts[0], {"int"}, "insert")
        flow(ts[1], p.e)
        s.mutate(p, "grow")
        e.cg = lambda: two("m_insert", s.g(e.args[0]), s.gs(e.args[1], p.e))
        return T("none")
    if m == "pop":
        lt = s.lenterm(x)
        lo = s.st.range(lt)[0] if lt else 0
        if ts:
            s.only(e.args[0], ts[0], {"int", "bool"}, "pop")
            s.ob(e, "index", s.in_range(x, e.args[0]), "IndexError", f"{ast.unparse(e.args[0])} is a valid index of {ast.unparse(x)}")
        else:
            s.ob(e, "index", lo >= 1, "IndexError", f"{ast.unparse(x)} is not empty")
        s.mutate(p, "any")
        shrink_fact(s, x, p, lo)
        e.cg = lambda: two(f"m_pop<{s.ok(e, 'index')}>", *(f"num({s.g(a)})" for a in e.args))
        return p.e
    if m in ("remove", "index", "count"):
        align(ts[0], p.e)
        if m != "count":
            k, c = s.term(e.args[0]), s.cont(x)
            s.ob(e, "found", k and c and ("in", k, c) in s.st.f, "ValueError", f"{ast.unparse(e.args[0])} is in {ast.unparse(x)}")
        if m == "remove":
            s.mutate(p, "any")
        if len(ts) > 1:
            raise Refused(L, "index() with a start is not supported yet")
        e.cg = lambda: two("m_" + m, s.g(e.args[0]))
        return T("none") if m == "remove" else T("int")
    s.mutate(p, "any" if m == "clear" else "set")
    e.cg = lambda: f"m_{m}({s.g(x)}, {L})"
    return T("none")


def unify_shape(p, r):
    p, r = p.find(), r.find()
    if r.shape is not None and len(r.shape) == len(p.shape):
        for a, b in zip(p.shape, r.shape):
            merge(a, b)
    else:
        merge(collapse(p).e, collapse(r).e)


def m_deque(s, e, b, m, L):
    ts = plain(s, e, 0, 1)
    x, p = e.func.value, b.p("deque")
    two = lambda f, *cs: s.seq([x, *e.args], [s.g(x), *cs], lambda *q: f"{f}({', '.join(q)}, {L})")
    if m in ("append", "appendleft"):
        flow(ts[0], p.e)
        # A bounded deque may drop an item, so its length facts do not survive.
        s.mutate(p, "grow")
        e.cg = lambda: two("m_" + m, s.gs(e.args[0], p.e))
        return T("none")
    if m == "extend":
        flow(s.elem(e.args[0], ts[0]), p.e)
        s.mutate(p, "grow")
        e.cg = lambda: two("m_extend", s.itcode(e.args[0]))
        return T("none")
    if m in ("pop", "popleft"):
        if ts:
            raise Refused(L, "deque.pop takes no arguments")
        lt = s.lenterm(x)
        lo = s.st.range(lt)[0] if lt else 0
        s.ob(e, "index", lo >= 1, "IndexError", f"{ast.unparse(x)} is not empty")
        s.mutate(p, "any")
        shrink_fact(s, x, p, lo)
        e.cg = lambda: f"m_{m}<{s.ok(e, 'index')}>({s.g(x)}, {L})"
        return p.e
    if m == "extendleft":
        flow(s.elem(e.args[0], ts[0]), p.e)
        s.mutate(p, "any")
        e.cg = lambda: two("m_extendleft", s.itcode(e.args[0]))
        return T("none")
    if m in ("rotate", "reverse"):
        for a in e.args:
            s.only(a, a.ty, {"int"}, m)
        s.mutate(p, "set")
        e.cg = lambda: two("m_" + m, *[s.g(a) for a in e.args])
        return T("none")
    if m in ("count", "index"):
        align(ts[0], p.e)
        if m == "index":
            s.ob(e, "found", False, "ValueError", f"{ast.unparse(e.args[0])} is in {ast.unparse(x)}")
        e.cg = lambda: two("m_" + m, s.g(e.args[0]))
        return T("int")
    if m == "remove":
        align(ts[0], p.e)
        k, c = s.term(e.args[0]), s.cont(x)
        s.ob(e, "found", k and c and ("in", k, c) in s.st.f, "ValueError", f"{ast.unparse(e.args[0])} is in {ast.unparse(x)}")
        s.mutate(p, "any")
        e.cg = lambda: two("m_remove", s.g(e.args[0]))
        return T("none")
    if m == "copy":
        t, r = s.fresh(e, "deque")
        merge(r.e, p.e)
        e.cg = lambda: f"m_copy({s.g(x)}, {L})"
        return t
    s.mutate(p, "any")
    e.cg = lambda: f"m_clear({s.g(x)}, {L})"
    return T("none")


def counts(q, p, L):
    """The values of the dictionary q become counts of the Counter p."""
    if q.vals.kinds - NUM:
        raise Refused(L, "a Counter whose counts are not numbers is not supported yet")
    flow(q.vals, p.v)


def m_dict(s, e, b, m, L):
    x, p = e.func.value, b.p("dict")
    if m in ("total", "elements", "subtract"):
        if "counter" not in p.modes:
            raise Refused(L, f"{m} needs a Counter")
        if m == "total":
            plain(s, e, 0)
            e.cg = lambda: f"c_total({s.g(x)})"
            return p.v
        if m == "elements":
            raise Again(e, f"method:Counter.{m}")
        a, = e.args
        t = s.ev(a)
        if t.kinds == {"dict"}:
            counts(t.p("dict"), p, L)
        flow(t.p("dict").k if t.kinds == {"dict"} else s.elem(a, t), p.k)
        s.mutate(p, "grow")
        e.cg = lambda: s.seq([x, a], [s.g(x), s.g(a) if t.kinds == {"dict"} else s.itcode(a)], lambda q, r: f"c_update<-1>({q}, {r}, {L})")
        return T("none")
    if m == "update" and e.keywords:
        raise Again(e, "update by name")
    if m == "update":
        a = e.args[0]
        t = s.ev(a)
        if "counter" in p.modes:
            if t.kinds == {"dict"}:
                counts(t.p("dict"), p, L)
            flow(t.p("dict").k if t.kinds == {"dict"} else s.elem(a, t), p.k)
            s.mutate(p, "grow")
            e.cg = lambda: s.seq([x, a], [s.g(x), s.g(a) if t.kinds == {"dict"} else s.itcode(a)], lambda q, r: f"c_update({q}, {r}, {L})")
            return T("none")
        if t.kinds == {"dict"}:
            flow(t.p("dict").k, p.k), flow(t.p("dict").v, p.v)
        else:
            pairs(s, e, a, p.k, p.v)
        s.mutate(p, "grow")
        e.cg = lambda: s.seq([x, a], [s.g(x), s.itcode(a)], lambda q, r: f"d_update({q}, {r}, {L})")
        return T("none")
    ts = plain(s, e, 0, 2, ("last",) if m in ("popitem", "move_to_end") else ())
    if m == "move_to_end" and e.keywords:
        raise Refused(L, "move_to_end(last=...) is not supported yet")
    two = lambda f, *cs: s.seq([x, *e.args], [s.g(x), *cs], lambda *q: f"{f}({', '.join(q)}, {L})")
    if m in ("keys", "values", "items"):
        e.pure = True
        e.is_view, e.is_keys = True, m == "keys"
        e.cg = lambda: f"m_{m}({s.g(x)}, {L})"
        el = p.k if m == "keys" else p.vals if m == "values" else tup(s, e, [p.k, p.vals])
        return lazy(e, s, el)
    if m in ("get", "setdefault", "pop") and not ts:
        from infer import Dead
        raise Dead(f"{m}() of a dict needs a key")
    if m == "get":
        e.pure = True
        flow(ts[0], p.k)
        res = s.result(e)
        key = e.args[0].value if isinstance(e.args[0], ast.Constant) and isinstance(e.args[0].value, str) else None
        flow(p.load(key) if key is not None else p.vals, res)
        flow(ts[1] if len(ts) > 1 else T("none"), res)
        e.cg = lambda: two(f"m_get<{ctype(res)}>", s.gs(e.args[0], p.k), *([s.gs(e.args[1], res)] if len(ts) > 1 else [])) if len(ts) > 1 else s.seq([x, e.args[0]], [s.g(x), s.gs(e.args[0], p.k)], lambda q, r: f"m_get<{ctype(res)}>({q}, {r}, None(), {L})")
        return res
    if m == "setdefault":
        flow(ts[0], p.k), flow(ts[1] if len(ts) > 1 else T("none"), p.v)
        s.mutate(p, "grow")
        e.cg = lambda: two("m_setdefault", s.gs(e.args[0], p.k), s.gs(e.args[1], p.v)) if len(ts) > 1 else f"m_setdefault({s.g(x)}, {s.gs(e.args[0], p.k)}, None(), {L})"
        return p.v
    if m == "pop":
        flow(ts[0], p.k)
        if len(ts) > 1:
            res = s.result(e)
            flow(p.v, res), flow(ts[1], res)
            s.mutate(p, "any")
            e.cg = lambda: two(f"m_popd<{ctype(res)}>", s.gs(e.args[0], p.k), s.gs(e.args[1], res))
            return res
        k, c = s.term(e.args[0]), s.cont(x)
        s.ob(e, "key", k and c and ("in", k, c) in s.st.f, "KeyError", f"{ast.unparse(e.args[0])} is a key of {ast.unparse(x)}")
        s.mutate(p, "any")
        e.cg = lambda: two("m_pop", s.gs(e.args[0], p.k))
        return p.v
    if m == "move_to_end":
        if "ordered" not in p.modes:
            raise Refused(L, "move_to_end needs an OrderedDict")
        flow(ts[0], p.k)
        k, c = s.term(e.args[0]), s.cont(x)
        s.ob(e, "key", k and c and ("in", k, c) in s.st.f, "KeyError", f"{ast.unparse(e.args[0])} is a key of {ast.unparse(x)}")
        if len(ts) > 1:
            raise Refused(L, "move_to_end(last=False) is not supported yet")
        s.mutate(p, "set")
        e.cg = lambda: s.seq([x, e.args[0]], [s.g(x), s.gs(e.args[0], p.k)], lambda q, r: f"move_to_end({q}, {r}, {L})")
        return T("none")
    if m == "popitem" and (e.args or e.keywords):
        last = e.args[0] if e.args else e.keywords[0].value
        if not isinstance(last, ast.Constant) or "ordered" not in p.modes:
            raise Refused(L, "these popitem arguments are not supported yet")
        s.ob(e, "key", nonempty(s, x), "KeyError", f"{ast.unparse(x)} is not empty")
        s.mutate(p, "any")
        e.cg = lambda: f"{'m_popitem' if last.value else 'pop_first'}({s.g(x)}, {L})"
        return tup(s, e, [p.k, p.v])
    if m == "popitem":
        s.ob(e, "key", nonempty(s, x), "KeyError", f"{ast.unparse(x)} is not empty")
        s.mutate(p, "any")
        e.cg = lambda: f"m_popitem({s.g(x)}, {L})"
        return tup(s, e, [p.k, p.v])
    if m == "copy":
        t, r = s.fresh(e, "dict")
        merge(r.k, p.k), merge(r.v, p.v)
        if not p.modes <= r.find().modes:
            r.find().modes |= p.modes
            ty.bump()
        e.cg = lambda: f"m_copy({s.g(x)}, {L})"
        return t
    if m == "most_common":
        if "counter" not in p.modes:
            raise Refused(L, "most_common needs a Counter")
        t, r = s.fresh(e, "list")
        r = resized(r)
        flow(tup(s, e, [p.k, p.v]), r.e)
        e.cg = lambda: f"m_most_common({s.g(x)}, {'OI(' + s.g(e.args[0]) + ')' if e.args else 'OI()'}, {L})"
        return t
    s.mutate(p, "any")
    e.cg = lambda: f"m_clear({s.g(x)}, {L})"
    return T("none")


def m_set(s, e, b, m, L):
    x, p = e.func.value, b.p("set")
    if m == "update" and len(e.args) > 1 and not e.keywords:
        raise Again(e, "update by name")
    ts = plain(s, e, 0, 1)
    two = lambda f, *cs: s.seq([x, *e.args], [s.g(x), *cs], lambda *q: f"{f}({', '.join(q)}, {L})")
    if m in ("add", "discard", "remove"):
        k, c = s.term(e.args[0]), s.cont(x)
        flow(ts[0], p.e)
        if m == "remove":
            s.ob(e, "key", k and c and ("in", k, c) in s.st.f, "KeyError", f"{ast.unparse(e.args[0])} is in {ast.unparse(x)}")
        s.mutate(p, "grow" if m == "add" else "any")
        if m == "add" and k and c:
            s.st.f.add(("in", k, c))
        e.cg = lambda: two("m_" + m, s.gs(e.args[0], p.e))
        return T("none")
    if m == "pop":
        s.ob(e, "key", nonempty(s, x), "KeyError", f"{ast.unparse(x)} is not empty")
        s.mutate(p, "any")
        e.cg = lambda: f"m_spop({s.g(x)}, {L})"
        return p.e
    if m == "copy":
        t, r = s.fresh(e, "set")
        merge(r.e, p.e)
        e.cg = lambda: f"m_copy({s.g(x)}, {L})"
        return t
    if m == "clear":
        s.mutate(p, "any")
        e.cg = lambda: f"m_clear({s.g(x)}, {L})"
        return T("none")
    a = e.args[0]
    el = s.elem(a, ts[0])
    if m == "update":
        flow(el, p.e)
        s.mutate(p, "grow")
        e.cg = lambda: two("s_update", s.itcode(a))
        return T("none")
    # The remaining methods accept any iterable, which is first turned into a set.
    flow(el, p.e)
    other = lambda: f"set_<{ctype(p.e)}>({s.itcode(a)}, {L})"
    if m in ("issubset", "issuperset", "isdisjoint"):
        f = {"issubset": "le({0}, {1}, 0)", "issuperset": "le({1}, {0}, 0)", "isdisjoint": "s_disj({0}, {1})"}[m]
        e.cg = lambda: s.seq([x, a], [s.g(x), other()], lambda q, r: f.format(q, r))
        return T("bool")
    if m == "difference_update":
        s.mutate(p, "any")
        e.cg = lambda: s.seq([x, a], [s.g(x), other()], lambda q, r: f"({{ auto z = {q}; s_assign(z, s_sub(z, {r})); }})")
        return T("none")
    t, r = s.fresh(e, "set")
    merge(r.e, p.e)
    f = {"union": "s_or", "intersection": "s_and", "difference": "s_sub", "symmetric_difference": "s_xor"}[m]
    e.cg = lambda: s.seq([x, a], [s.g(x), other()], lambda q, r: f"{f}({q}, {r})")
    return t
