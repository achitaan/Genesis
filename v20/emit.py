"""C++ for statements, functions and the whole program."""
import ast
import re

from infer import class_text, cstr, declines
from modules import HIDDEN, MARK
import types_
from types_ import Refused, ctype, merged, of, structures


def in_order(s):
    """The parts of a statement that always run when it does, each after the parts that it is made of."""
    for x in [s.test] if isinstance(s, ast.IfExp) else s.values[:1] if isinstance(s, ast.BoolOp) else [] if isinstance(s, ast.Lambda) else ast.iter_child_nodes(s):
        yield from in_order(x)
        yield x


def gives_up(s, seen=()):
    """Whether a statement never completes because it calls a function of the program that always raises an error."""
    for e in in_order(s):
        f = getattr(e, "callee", None)
        if f and f not in seen and not f.ret.kinds and not f.falls:
            stops = [x for x in ast.walk(f.node) if isinstance(x, ast.stmt) and (getattr(x, "cut", False) or isinstance(x, ast.Return) and not getattr(x, "live", True))]
            if all(not getattr(x, "why", None) and gives_up(x, (*seen, f)) for x in stops) and (stops or any(isinstance(x, ast.Raise) for x in ast.walk(f.node))):
                return True
    return False


class Emit:
    def __init__(self, s):
        self.s, self.n = s, 0
        self.out = []

    def program(self):
        s = self.s
        funs = [f for f in s.r.funs.values() if f.live and not isinstance(f.node, ast.Lambda)]
        # Module variables used by functions are globals; the rest live in main.
        shared = {v for f in funs for v in f.uses if v.owner is s.main} | {v for v in s.main.vars if v.captured}
        self.shared = shared
        self.soften(funs)
        bodies = [self.function(f) for f in funs]
        head = ['#include "rt.hpp"', *(['#include "unorm.hpp"'] if getattr(s, "unorm", False) else []), *(['#include "files.hpp"'] if getattr(s, "files", False) else []), *(['#include "hashes.hpp"'] if getattr(s, "hashes", False) else []), "std::string out_buf; In stdin_;"]
        names = list(s.excs)
        users = [n for n in names if s.excs[n].startswith("X_")]
        from infer import EXC
        order = ["E_Base", "E_Exception", "E_Arith", "E_ZeroDiv", "E_Lookup", "E_Key", "E_Index", "E_Value", "E_Type", "E_Attr", "E_Runtime",
                 "E_Recursion", "E_StopIter", "E_Name", "E_Unbound", "E_Overflow", "E_Unicode", "E_Assert", "E_OS", "E_EOF", "E_Exit",
                 "E_Syntax", "E_NotImpl", "E_InvalidOp", "E_DivZero", "E_DecimalEx", "E_Stats", "E_NoFile", "E_Interrupt", "E_Csv", "E_Re", "E_Json",
                 "E_Perm", "E_Exists", "E_IsDir", "E_NotDir", "E_Timeout", "E_Conn", "E_Import", "E_NoMod", "E_Float", "E_Memory", "E_Buffer", "E_Uni", "E_Warn", "E_UserWarn", "E_DepWarn", "E_RunWarn", "E_GenExit", "E_UniEnc", "E_Frozen", "E_Dead"]
        back = {v: k for k, v in EXC.items()}
        known = [back[o] for o in order]
        table = known + users
        if users:
            head.append("enum { " + ", ".join(f"X_{n} = {len(known) + i}" for i, n in enumerate(users)) + " };")
        head.append("const int err_parent[] = {" + ", ".join(str(table.index(s.parent.get(n, "BaseException"))) for n in table) + "};")
        head.append("const char *const err_name[] = {" + ", ".join(class_text(s.qualified.get(n, n)) for n in table) + "};")
        shown = getattr(s.module, "class_names", {})
        head.append("const char *const own_classes[] = {" + "".join(f"{class_text(n)}, {cstr(x)}, " for n, x in shown.items()) + "nullptr};")
        head.append("static Ref<List<Str>> args_; static Ref<List<Str>> argv_() { return args_; }")
        self.copies = any(isinstance(n, ast.Name) and n.id in ("native_copy", "native_deepcopy") for n in ast.walk(s.module))
        for c in s.classes.values():
            head.append(f"struct O_{c.name};")
        at = len(head)
        ids = {n: i for i, n in enumerate(s.classes)}
        # Structures refer to each other only through references, so any order works after the declarations.
        for c in s.classes.values():
            fields = " ".join(f"{f'Late<{ctype(t)}>' if n in getattr(c.node, 'late', ()) else ctype(t)} m_{n}{{}};" for n, t in c.fields.items() if t.kinds)
            extra = ""
            for sig, _ in self.special(c):
                extra += f" {sig};"
            if self.copies and not getattr(c.node, "enum", False):
                extra += f" void z_deep(const Ref<O_{c.name}> &r, Copies &m, int L); void z_copy(const Ref<O_{c.name}> &r);"
            head.append(f"struct O_{c.name} : Pooled {{ static constexpr const char *cls = {class_text(c.node.name.removesuffix("$data"))}; int64_t rc = 0; static constexpr int cid = {ids[c.name]}; {"static constexpr bool was_tuple = true;" if "astuple_" in c.methods else ""} static constexpr bool kin(int i) {{ return {' || '.join(f'i == {ids[k]}' for k in sorted(getattr(c.node, 'family', ())) if k in ids and k != c.name) or 'false'}; }} {'static constexpr bool also_plain = true; ' if getattr(c.node, 'plain', None) else ''}{fields}{extra} }};")
        for v in s.main.vars:
            if v in shared and not hasattr(v, "fun") and not getattr(v, "module", None) and not getattr(v, "cls", None) and v.t.kinds:
                head.append(f"static {ctype(v.t)} {v.c}{{}};" + (f" static bool {v.c}_set;" if v.flag else ""))
        for f in funs:
            if f is not s.main:
                head.append(self.signature(f) + ";")
                if f in self.soft:
                    head.append(self.signature(f, "_x") + ";")
        for c in s.classes.values():
            for sig, code in self.special(c):
                ret, rest = sig.split(" ", 1)
                head.append(f"{ret} O_{c.name}::{rest} {{ {code} }}")
            if self.copies and not getattr(c.node, "enum", False):  # a member of an Enum is its own copy
                fields = [n for n, t in c.fields.items() if t.kinds]
                head.append(f"void O_{c.name}::z_deep(const Ref<O_{c.name}> &r, Copies &m, int L) {{ {' '.join(f'r->m_{n} = deep_(m_{n}, m, L);' for n in fields)} }}")
                head.append(f"void O_{c.name}::z_copy(const Ref<O_{c.name}> &r) {{ {' '.join(f'r->m_{n} = m_{n};' for n in fields)} }}")
        head += [r.code() for r in s.rx.values()]
        head[at:at] = structures()
        starts, places = s.joined.starts or [0], s.joined.places
        if places:
            names = [s.joined.shown(f).removeprefix(f"{s.joined.path.parent}/") for f, _ in places]
        else:
            names, places = [s.file], [(None, 0)]
        head.append(f"static const struct {{ int from, less; const char *file; }} files_of[] = {{{', '.join(f'{{{a}, {less}, {cstr(n)}}}' for a, (_, less), n in zip(starts, places, names))}}};")
        tail = """
static const char *in_file(int &line) {
  size_t i = 0;
  while (i + 1 < sizeof files_of / sizeof *files_of && files_of[i + 1].from <= line) ++i;
  line -= files_of[i].less;
  return files_of[i].file;
}
static void run_() {
  int code = 0;
  try { %s(); }
  catch (PyErr &e) {
    flush_out();
    if (e.kind == E_Exit) { std::string m = e.msg.s(); if (e.line < 0) code = atoi(m.c_str()) & 255; else { fprintf(stderr, "%%s\\n", m.c_str()); code = 1; } }
    else { auto file = in_file(e.line); fprintf(stderr, "%%s:%%d: %%s%%s%%s\\n", file, e.line, bare(err_name[e.kind]).c_str(), e.msg.n ? ": " : "", e.msg.s().c_str()); code = 1; }
  } catch (Stop &e) { flush_out(); auto file = in_file(e.line); fprintf(stderr, "%%s:%%d: %%s\\n", file, e.line, e.msg.s().c_str()); code = 70; }
  flush_out();
  if (watching && code != 70) left_early();
  if (at_end) at_end();
  _exit(code);
}
int main(int argc, char **argv) {
  args_ = mk<List<Str>>();%s
  for (int i = 0; i < argc; ++i) args_->v.push_back(mkstr(argv[i], strlen(argv[i])));
  on_big_stack(run_);
}
""" % (s.main.c, ("" if (d := getattr(s.module, "max_digits", None)) is None else f" max_digits = {d};") + (" tuples_named = true;" if any(c.named for c in s.classes.values()) else ""))
        text = "\n".join(head + bodies)
        if s.joined.several:
            # The names of the joined program are not shown.
            text = re.sub(r"\\307\\200\d+\\307\\200", "", text)
            text = re.sub(r'"(?:[^"\\\n]|\\.)*"', lambda m: HIDDEN.sub("", m[0]), text) if MARK in text else text
        return merged(text) + tail

    def special(self, c):
        """Member functions the runtime calls to compare, hash and print objects of class c."""
        me = f"Ref<O_{c.name}>"
        out, two = [], object()
        mine = lambda f: f"co<{ctype(f.params[0].t)}>({me}(this))"  # self can be typed as one of several classes

        def use(m, sig, call):
            f = c.methods.get(m)
            if f and f.live:
                if call is two and f.ret.kinds - {"bool"}:
                    raise Refused(f.node.lineno, "a comparison method that returns something other than True or False is not supported yet")
                out.append((sig, f"return truth({f.c}({mine(f)}, co<{ctype(f.params[1].t)}>(o)));" if call is two else call(f.c, mine(f))))
                if call is two:
                    # The method can also be given values of other types.
                    p = f.params[1].t
                    for k in sorted(p.kinds - {"none", "obj:" + c.name}) if len(p.kinds) > 1 else ():
                        out.append((sig.split("(")[0] + f"(const {ctype(p.view({k}))}& o)", out[-1][1]))
            return m in c.methods
        fields = [n for n, _ in c.order if c.fields[n].kinds]
        if len(fields) != len(c.order):
            return out
        text = lambda m: (lambda f, me: f"{f}({me}); return Str();" if not c.methods[m].ret.kinds else f"return {f}({me});" if c.methods[m].ret.kinds <= {"str"} else f"return want<Str>({f}({me}), {c.methods[m].node.lineno}, E_Type, \"{m} returned non-string\");")
        use("__str__", "Str z_str()", text("__str__"))
        if not use("__repr__", "Str z_repr()", text("__repr__")) and c.data:
            for n in fields:
                if n not in c.hide["repr"]:
                    self.s.printable(c.fields[n], c.node.lineno)
            parts = ", ".join(f"T_(\"{', ' if i else ''}{n}=\"), repr_(m_{n})" for i, n in enumerate(n for n in fields if n not in c.hide["repr"]))
            out.append(("Str z_repr()", f"return concat(T_(\"{c.name}(\"), {parts}{', ' if parts else ''}T_(\")\"));"))
        if "astuple_" in c.methods and "__eq__" not in c.methods and "__hash__" not in c.methods:
            # A named tuple kept as an object still equals a plain tuple with the same items.
            out.append(("auto z_tuple() const", f"return {self.tie(fields)};"))
        fields = [n for n in fields if n not in c.hide["compare"]]
        if not use("__lt__", f"bool z_lt(const {me}& o)", two) and c.cmp:
            out.append((f"bool z_lt(const {me}& o)", f"return lt({self.tie(fields)}, {self.tie(fields, 'o->')}, 0);"))
        elif "__lt__" in c.methods and declines(c.methods["__lt__"]):
            out.append(("bool m_unsure_lt()", "return true;"))
        for m, how in (("__bool__", "truth({})"), ("__len__", "truth({})")):
            if m in c.methods:
                use(m, "bool z_truth()", lambda f, me, how=how: "return " + how.format(f"{f}({me})") + ";")
                break
        eq = use("__eq__", f"bool z_eq(const {me}& o)", two)
        if eq and getattr(c.methods["__eq__"].node, "unsure", False):
            out.append(("bool m_unsure()", "return true;"))
        if not eq and c.data and not c.byid:
            out.append((f"bool z_eq(const {me}& o)", f"return eq({self.tie(fields)}, {self.tie(fields, 'o->')});"))
        if getattr(self.s, "hashes", False):
            if not use("__hash__", "int64_t m_pyhash(int L)", lambda f, me: f"return pyhash_of({f}({me}), L);"):
                if c.frozen and not eq and c.data and not c.byid:
                    out.append(("int64_t m_pyhash(int L)", f"return pyhash({self.tie(fields)}, L);"))
                elif c.byid or not eq and not c.data:
                    out.append(("void m_plain_id()", ""))
        if not use("__hash__", "uint64_t z_hash()", lambda f, me: f"return hash_({f}({me}));") and (eq or c.data and not c.byid):
            out.append(("uint64_t z_hash()", f"return hash_({self.tie(fields)});" if c.frozen and not eq else f"fail(E_Type, \"unhashable type: '{c.name}'\", 0);"))
        return out

    @staticmethod
    def tie(fields, at=""):
        return f"std::tie({', '.join(f'{at}m_{n}' for n in fields)})"

    def caught(self, f):
        return [v for v in sorted(f.uses, key=lambda v: v.id) if v.owner is not self.s.main and v.owner is not f and not hasattr(v, "fun") and v.captured]

    def soften(self, funs):
        """Which functions can pass an error on without a C++ throw: those with a raise, and those that call one of them."""
        fit = {f for f in funs if f is not self.s.main and not f.gen and not f.ret.kinds & {"iter", "func", "cls"}}
        self.soft = {f for f in fit if any(isinstance(n, ast.Raise) for n in ast.walk(f.node))}
        while more := {f for f in fit - self.soft if f.reach & self.soft}:
            self.soft |= more

    def signature(self, f, more="", ret=None):
        caps = self.caught(f)
        ps = [f"Hold<{ctype(v.t)}> {v.c}_b" if f.gen and v.boxed else f"{ctype(v.t)}& {v.c}" for v in caps] + [f"{ctype(v.t)} {v.c}{'_p' if v.boxed else ''}" for v in f.params]
        ret = ret if ret else "void" if f is self.s.main else ctype(f.ret) if f.ret.kinds else "None"
        return f"static {ret} {f.c}{more}({', '.join(ps)})"

    def function(self, f):
        self.f = f
        # Where an error goes: "throw", "return" to a caller that looks at soft_on, or the number of a try statement here.
        self.way, self.jumped, self.errs = "return" if f in self.soft else "throw", set(), []
        body = self.block(f.node.body)
        # A generator keeps the variables of the functions around it alive.
        decl = [f"auto& {v.c} = *{v.c}_b;" for v in self.caught(f) if f.gen and v.boxed]
        for v in f.vars:
            if v in f.params and v.boxed:
                decl.append(self.s.decl(v, f"std::move({v.c}_p)"))
            if v in f.params or v.local or hasattr(v, "fun") or getattr(v, "module", None) or getattr(v, "cls", None) or not v.t.kinds:
                continue
            if f is self.s.main and v in self.shared:
                continue
            decl.append(self.s.decl(v) + (f" bool {v.c}_set = false;" if v.flag else ""))
        if f.recursive and not f.gen:
            decl.append(f"Depth depth_({f.node.lineno});")
        end = "" if f is self.s.main else "co_return;" if f.gen else f"return co<{ctype(f.ret)}>(None());" if f.falls else "__builtin_unreachable();"
        # In a table with functions that return a list, a generator has to give either of the two.
        both = f.gen and f.ret.kinds - {"iter"}
        out = f"{self.signature(f, '_g' if both else '_x' if f in self.soft else '', ctype(of('iter', f.ret.p('iter'))) if both else None)} {{\n{' '.join(decl)}\n{body}\n{end}\n}}"
        if both:
            names = [f"{v.c}_b" if v.boxed else v.c for v in self.caught(f)] + [f"std::move({v.c}{'_p' if v.boxed else ''})" for v in f.params]
            out += f"\n{self.signature(f)} {{ return co<{ctype(f.ret)}>({f.c}_g({', '.join(names)})); }}"
        if f in self.soft:
            names = [v.c for v in self.caught(f)] + [f"std::move({v.c}{'_p' if v.boxed else ''})" for v in f.params]
            out += f"\n{self.signature(f)} {{ auto r = {f.c}_x({', '.join(names)}); if (UNLIKELY(soft_on)) throw soft_take(); return r; }}"
        return out

    def leave(self):
        """Code after soft(...) that goes to where the error is handled."""
        if self.way == "return":
            return f"return {ctype(self.f.ret) if self.f.ret.kinds else 'None'}{{}};"
        self.jumped.add(self.way)
        return f"goto c{self.way};"

    def throw(self, err):
        """Code that raises the PyErr err."""
        return f"throw PyErr({err});" if self.way == "throw" else f"{{ soft(PyErr({err})); {self.leave()} }}"

    def lead(self, e):
        """Calls that come first in e and may end with an error are made before the statement, so that the error can go on without a throw.
        Returns the code and whether the value of e is then known."""
        if isinstance(e, ast.Constant):
            return "", True
        if isinstance(e, ast.Name) and getattr(e, "d", None) is not None:
            v = e.d.find().var
            return "", not v.captured and not v.flag and v.owner is self.f and self.f is not self.s.main and getattr(e, "nar", None) is None
        if not hasattr(e, "cg") or getattr(e, "via", None) is not None:
            return "", False
        call = isinstance(e, ast.Call) and getattr(e, "callee", None) in self.soft
        if isinstance(e, ast.Call):
            method = isinstance(e.func, ast.Attribute) and not (isinstance(e.func.value, ast.Name) and getattr(e.func.value, "ty", None) is None)
            parts = ([e.func.value] if method else []) + e.args + [k.value for k in e.keywords]
            if not call and not isinstance(e.func, (ast.Name, ast.Attribute)):
                parts = []
        elif isinstance(e, ast.BinOp):
            parts = [e.left, e.right]
        elif isinstance(e, ast.Compare):
            parts = [e.left, e.comparators[0]]
        elif isinstance(e, (ast.Tuple, ast.List)):
            parts = e.elts
        elif isinstance(e, ast.UnaryOp):
            parts = [e.operand]
        elif isinstance(e, ast.BoolOp):
            parts = e.values[:1]
        elif isinstance(e, ast.IfExp):
            parts = [e.test]
        elif isinstance(e, ast.Attribute):
            parts = [e.value]
        elif isinstance(e, ast.Subscript) and not isinstance(e.slice, ast.Slice):
            parts = [e.value, e.slice]
        else:
            parts = []
        out = ""
        for x in parts:
            code, known = self.lead(x)
            out += code
            if not known:
                break
        if not call:
            return out, False
        self.n += 1
        r = f"r{self.n}_"
        self.lifted.append((e, e.cg))
        e.soft = True
        out += f"auto {r} = {e.cg()}; if (UNLIKELY(soft_on)) {self.leave()}\n"
        e.soft = False
        e.cg = lambda: f"std::move({r})"
        return out, getattr(e, "nar", None) is None

    def statement(self, s):
        """The code of a statement, after the calls that come first in it."""
        make = self.cut if s.cut else getattr(self, "s_" + type(s).__name__)
        first = s.test if isinstance(s, ast.If) else s.iter if isinstance(s, ast.For) else s.value if isinstance(s, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)) else None
        if first is None or self.way == "throw" or self.f.gen and isinstance(s, ast.Return):
            return make(s)
        keep, self.lifted = getattr(self, "lifted", []), []
        code, _ = self.lead(first)
        lifted, self.lifted = self.lifted, []
        body = make(s)
        for e, cg in lifted:
            e.cg = cg
        self.lifted = keep
        return f"{{ {code}{body} }}" if code else body

    def block(self, body):
        out = []
        for s in body:
            if not getattr(s, "live", False):
                break
            out.append(self.statement(s))
            if s.cut:
                break
        return "\n".join(x for x in out if x)

    def cut(self, s):
        """A statement that never completes, such as sys.exit()."""
        if isinstance(s, ast.Expr) and hasattr(s.value, "cg"):
            return self.s.g(s.value) + ";"
        if isinstance(s, (ast.Return, ast.Assign)) and isinstance(s.value, ast.Call) and hasattr(s.value, "cg"):
            return self.s.g(s.value) + "; __builtin_unreachable();"
        if hasattr(s.at, "declined") and self.calm(s, s.at):
            return f"{self.s.g(s.at)}; __builtin_unreachable();"
        if not s.why and self.f is not self.s.main and any(not v.t.kinds for v in self.f.params):
            # A function that is kept in a table but never called with a value: nothing says what its parameters are.
            return f'stop("this function is called in a way that the experiment did not foresee", {s.lineno}); __builtin_unreachable();'
        if not s.why and self.f is not self.s.main and self.s.lenient:
            # Nothing says what type a value here has, so no value should get here.
            if not gives_up(s):
                self.s.doubts.append((s.lineno, "no type was found for a value here"))
            else:
                e = next((e for e in in_order(s) if isinstance(e, ast.Call)), None)
                if e is not None and hasattr(e, "cg") and getattr(e, "callee", None) and not e.callee.ret.kinds and not e.callee.falls:
                    return f"{self.s.g(e)}; __builtin_unreachable();"
            return f'stop("the experiment found no type for a value here", {s.lineno}); __builtin_unreachable();'
        if s.why and self.s.lenient:
            if s.says and self.calm(s, s.says[0]):
                e, exc, text = s.says
                return f"{{ auto y = {self.s.g(e)}; wrong_({self.s.excs[exc]}, {cstr(text)}, y, {s.lineno}); __builtin_unreachable(); }}"
            if "is outside the" not in s.why:
                self.s.doubts.append((s.lineno, s.why))
            return f'stop({cstr("this step always fails: " + s.why)}, {s.lineno}); __builtin_unreachable();'
        e = Refused(s.lineno, s.why or "this statement can never succeed with the types found here. " + types_.MIXED)
        e.always = True
        raise e

    @staticmethod
    def calm(s, e):
        """Whether nothing in s can print, fail or change a value before e is looked at."""
        parts = [s.test] if isinstance(s, (ast.If, ast.While, ast.Assert)) else [s.iter] if isinstance(s, ast.For) else [s] if isinstance(s, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)) else []
        found = [n for x in parts for n in ast.walk(x)]
        holds = lambda n: any(m is e for m in ast.walk(n))
        return any(n is e for n in found) and all(n is e or isinstance(n, (ast.Name, ast.Constant, ast.expr_context, ast.operator, ast.unaryop, ast.cmpop, ast.Attribute, ast.keyword, ast.Tuple, ast.List)) or holds(n) and not isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.BoolOp, ast.IfExp)) for n in found)

    def s_Expr(self, s):
        if isinstance(s.value, ast.Constant):
            return ""
        if isinstance(s.value, ast.Yield):
            return self.s.g(s.value)
        return f"(void){self.s.g(s.value)};"

    def s_Pass(self, s):
        return ""

    s_Global = s_Nonlocal = s_Import = s_ImportFrom = s_FunctionDef = s_ClassDef = s_Pass

    def s_Assign(self, s):
        S = self.s
        src = s.value.nar if getattr(s.value, "nar", None) is not None else s.value.ty
        if len(s.targets) == 1:
            t = s.targets[0]
            if S.lazy(s.value) and isinstance(t, ast.Name):
                return f"{t.d.find().var.c} = {S.gs(s.value, t.d.find().var.t)};"
            # a, b = b, a without a temporary tuple in the generated code
            return S.put(t, src, S.g(s.value))
        self.n += 1
        q = f"m{self.n}"
        return f"{{ auto {q} = {S.gs(s.value, src)}; " + " ".join(S.put(t, src, q) for t in s.targets) + " }"

    def s_AnnAssign(self, s):
        if s.value is None:
            return ""
        return self.s.put(s.target, s.value.ty, self.s.g(s.value))

    def s_AugAssign(self, s):
        S, t, L = self.s, s.target, s.lineno
        read = s.read if isinstance(t, ast.Name) else s.load
        if s.how == "extend":
            return S.seq([read, s.value], [S.g(read), S.itcode(s.value)], lambda a, b: f"m_extend({a}, {b}, {L})") + ";"
        if s.how == "counter":
            self.n += 1
            return f"{{ auto z{self.n} = {S.g(read)}; c_assign(z{self.n}, c_op<{s.cop}>(z{self.n}, {S.g(s.value)})); }}"
        if s.how != "op":
            a, b = S.g(read), S.setcode(s.value)
            if "set" in read.ty.kinds and not isinstance(t, ast.Subscript) and not (isinstance(t, ast.Attribute) and len(t.value.ty.kinds) > 1) and any(getattr(n, "id", "") == "frozenset" or getattr(n, "attr", "") in ("frozenset", "union") for n in ast.walk(S.module) if isinstance(n, (ast.Name, ast.Attribute))):
                # A frozenset is not changed: the name gets a new one.
                self.n += 1
                z, new, f = f"z{self.n}", f"y{self.n}", {"BitOr": "s_or", "BitAnd": "s_and", "Sub": "s_sub", "BitXor": "s_xor"}[s.how]
                change = f"s_update({z}, {new}, {L});" if s.how == "BitOr" else f"s_assign({z}, {f}({z}, {new}));"
                return f"{{ auto {z} = {a}; auto {new} = {b}; if ({z}->mode == 4) {{ {S.put(t, read.ty, f'{f}({z}, {new})') if isinstance(t, ast.Name) else f'{S.g(t.value)}->m_{t.attr} = {f}({z}, {new});'} }} else {{ {change} }} }}"
            if s.how == "BitOr":
                return S.seq([read, s.value], [a, b], lambda a, b: f"{'s_update' if 'set' in read.ty.kinds else 'd_update'}({a}, {b}, {L})") + ";"
            f = {"BitAnd": "s_and", "Sub": "s_sub", "BitXor": "s_xor"}[s.how]
            return f"{{ auto z{self.n} = {a}; s_assign(z{self.n}, {f}(z{self.n}, {b})); }}"
        if isinstance(t, ast.Name):
            if s.fast and t.d.find().var.t.kinds == {"str"} and getattr(s.value, "nar", None) is None and not S.impure(s.value):
                return f"append_str({t.d.find().var.c}, {S.g(s.value)});"
            return S.put(t, s.res, S.g(s.bin))
        if isinstance(t, ast.Attribute):
            x = t.value
            if isinstance(x, ast.Name):
                return S.put(t, s.res, S.g(s.bin))
            # The object is used to read and to write, but computed once.
            self.n += 1
            old = x.cg, x.ty, x.nar = x.cg, x.ty, getattr(x, "nar", None)
            pre, name = f"auto y{self.n} = {S.g(x)};", f"y{self.n}"
            x.cg, x.ty, x.nar = lambda: name, old[1] if old[2] is None else old[2], None
            try:
                return f"{{ {pre} {S.put(t, s.res, S.g(s.bin))} }}"
            finally:
                x.cg, x.ty, x.nar = old
        # x[i] op= v: evaluate the container and index once, and the value before the slot is taken.
        self.n += 1
        n = self.n
        box, key = S.g(t.value), t.slice
        bt = read.value.nar if getattr(read.value, "nar", None) is not None else read.value.ty
        el = S.item_type(t)
        self.keep = []
        pre = f"auto a{n} = {box}; "
        old = (read.value.cg, read.value.nar, key.cg, key.nar)
        if t.k == "dict":
            pre += f"auto k{n} = {S.gs(key, bt.p('dict').k)}; "
        elif t.at is None:
            pre += f"auto k{n} = num({S.g(key)}); "
        saved = read.nar
        try:
            read.value.cg, read.value.nar = (lambda: f"a{n}"), None
            kt = key.ty
            if not (t.k != "dict" and t.at is not None):
                key.cg, key.nar = (lambda: f"k{n}"), None
                if t.k == "dict":
                    key.ty = bt.p("dict").k
            safe = not S.impure(s.value)
            if safe:
                # Bind the slot once when the value cannot disturb it.
                if t.k == "dict":
                    slot = f"idx<{'true' if S.ok(read, 'key') == 'true' and not bt.p('dict').modes else 'false'}>(a{n}, k{n}, {L})"
                    counter = "counter" in bt.p("dict").modes
                    if counter:
                        slot = f"cslot(a{n}, k{n})"
                else:
                    slot = f"at<{t.at}>(a{n})" if t.at is not None else f"idx<{S.ok(read, 'index')}>(a{n}, k{n}, {L})"
                cg, lazy = read.cg, None
                read.cg = lambda: f"s{n}" if ctype(read.ty) == ctype(el) else f"co<{ctype(read.ty)}>(s{n})"
                code = S.g(s.bin)
                read.cg = cg
                return f"{{ {pre}auto& s{n} = {slot}; s{n} = co<{ctype(el)}>({code}); }}"
            code = S.g(s.bin)
            tgt = f"slot(a{n}, k{n})" if t.k == "dict" else f"at<{t.at}>(a{n})" if t.at is not None else f"idx<false>(a{n}, k{n}, {L})"
            return f"{{ {pre}auto r{n} = co<{ctype(el)}>({code}); {tgt} = r{n}; }}"
        finally:
            read.value.cg, read.value.nar, key.cg, key.nar = old
            key.ty = kt
            read.nar = saved

    def loop_body(self, s):
        keep, self.brk = getattr(self, "brk", None), None
        if s.orelse:
            self.n += 1
            self.brk = f"done{self.n}"
        label = self.brk
        body = self.block(s.body)
        self.brk = keep
        return body, label

    def s_For(self, s):
        S = self.s
        self.n += 1
        c = f"i{self.n}"
        it = S.itcode(s.iter)
        if s.unfit:
            # The items have no known type, so there can't be any; or they don't fit the target.
            return f"only_empty({it}, {s.lineno});" + (self.block(s.orelse) if s.orelse else "")
        body, label = self.loop_body(s)
        put = self.lent(s, c) or S.put(s.target, s.iter.el, f"{c}.get()")
        out = f"{{ auto {c} = cur({it}, {s.lineno}); while ({c}.next()) {{ {put}\n{body}\n}} }}"
        return self.orelse(s, out, label)

    def lent(self, s, c):
        """See Infer.alias_of: the variable must not be used outside of the loop or be changed in it."""
        S, v = self.s, self.s.var_of(s.target)
        if v is None or v in self.shared or not S.still(s.body):
            return None
        inside = {id(n) for x in s.body for n in ast.walk(x)} | {id(s.target)}
        for n in ast.walk(self.f.node):
            if isinstance(n, ast.Name) and S.var_of(n) is v and n is not s.target and (id(n) not in inside or not isinstance(n.ctx, ast.Load)):
                return None
        return S.alias_of(s.target, s.iter.el, f"{c}.get()")

    def orelse(self, s, out, label):
        if label:
            return f"{{ {{ {out} {{ {self.block(s.orelse)} }} }} {label}:; }}"
        return out

    def s_While(self, s):
        test = self.s.truth(s.test) if not isinstance(s.test, ast.Constant) else "true" if s.test.value else "false"
        body, label = self.loop_body(s)
        return self.orelse(s, f"while ({test}) {{\n{body}\n}}", label)

    def s_Break(self, s):
        return f"goto {self.brk};" if self.brk else "break;"

    def s_Continue(self, s):
        return "continue;"

    def s_If(self, s):
        test = self.s.truth(s.test) if not isinstance(s.test, ast.Constant) else "true" if s.test.value else "false"
        a, b = self.block(s.body), self.block(s.orelse)
        return f"if ({test}) {{\n{a}\n}}" + (f" else {{\n{b}\n}}" if b else "")

    def s_Return(self, s):
        if self.f.gen:
            return "co_return;"
        if s.value is None:
            return f"return co<{ctype(self.f.ret)}>(None());"
        return f"return {self.s.gs(s.value, self.f.ret)};"

    def s_Assert(self, s):
        if s.msg is None:
            return f"if (!{self.s.truth(s.test)}) fail(PyErr{{E_Assert, Str(), {s.lineno}, -1}});"
        if hasattr(s.msg, "cg") and (getattr(s.msg, "nar", None) or s.msg.ty).kinds != {"str"}:
            return f"if (!{self.s.truth(s.test)}) fail(made_err(E_Assert, {s.lineno}, {self.s.g(s.msg)}));"
        msg = f"str_({self.s.g(s.msg)})" if s.msg and hasattr(s.msg, "cg") else "Str()"
        return f"if (!{self.s.truth(s.test)}) fail(E_Assert, {msg}, {s.lineno});"

    def s_Raise(self, s):
        if s.exc_name is None:
            return self.throw(self.errs[-1]) if self.errs else "throw;"
        S = self.s
        if s.exc_name == "?":
            return self.throw(S.g(s.exc))
        if s.exc_name == "SystemExit":
            return f"exit_({S.g(s.arg) if s.arg is not None else 'None()'}, {s.lineno});"
        if s.args and (len(s.args) > 1 or (s.arg.nar or s.arg.ty if getattr(s.arg, "nar", None) else s.arg.ty).kinds != {"str"}):
            made = S.seq(s.args, [S.g(a) for a in s.args], lambda *q: f"made_err({S.excs[s.exc_name]}, {s.lineno}, {', '.join(q)})")
            return f"fail({made});" if self.way == "throw" else f"{{ soft({made}); {self.leave()} }}"
        if s.arg is None:
            made = f"PyErr{{{S.excs[s.exc_name]}, Str(), {s.lineno}, -1}}"
            return f"fail({made});" if self.way == "throw" else f"{{ soft({made}); {self.leave()} }}"
        text = f"{'repr_' if s.exc_name == 'KeyError' else 'str_'}({S.g(s.arg)})"
        if self.way == "throw":
            return f"fail({S.excs[s.exc_name]}, {text}, {s.lineno});"
        return f"{{ soft({S.excs[s.exc_name]}, {text}, {s.lineno}); {self.leave()} }}"

    def s_Try(self, s):
        S = self.s
        self.n += 1
        n = self.n
        way, self.way = self.way, n
        body = self.block(s.body)
        self.way = way
        # The handlers run after the C++ try statement: soft errors jump there, and a generator can't be suspended inside catch.
        out = f"{{ bool ok{n} = false; std::optional<PyErr> h{n}; try {{\n{body}\nok{n} = true;\n}} catch (PyErr& e) {{ h{n} = e; }}\n"
        if n in self.jumped:
            out += f"if (false) {{ c{n}: h{n} = soft_take(); }}\n"
        out += f"if (h{n}) {{ PyErr& e{n} = *h{n};\n"
        self.errs.append(f"e{n}")
        for i, h in enumerate(s.handlers):
            test = " || ".join(f"err_is(e{n}.kind, {self.kind(x)})" for x in h.names)
            name = f"{h.var.c} = e{n}; {h.var.c + '_set = true; ' if h.var.flag else ''}" if h.name and getattr(h, "var", None) else ""
            out += f"{'else ' if i else ''}if ({test}) {{ {name}\n{self.block(h.body)}\n}}\n"
        self.errs.pop()
        out += f"else {self.throw(f'e{n}')}\n}}\n"
        if s.orelse:
            out += f"if (ok{n}) {{\n{self.block(s.orelse)}\n}}\n"
        return out + "}"

    def kind(self, name):
        return self.s.excs[name]

    def s_Delete(self, s):
        S, out = self.s, ""
        for t in s.targets:
            if isinstance(t, ast.Name):
                v = t.d.find().var
                out += f"{v.c} = {ctype(v.t)}{{}};" + (f" {v.c}_set = false;" if v.flag else "")
            elif isinstance(t, ast.Attribute):
                if t.fld.kinds:
                    out += f"{S.g(t.value)}->m_{t.attr}.drop({s.lineno}, {cstr(repr(t.attr))});"
            elif getattr(t, "own", False):
                out += f"(void){t.cg()};"
            elif isinstance(t.slice, ast.Slice):
                out += S.hoist([t.value, t.slice.lower, t.slice.upper, t.slice.step], lambda: f"del_slice({S.g(t.value)}, {S.slice_code(t.slice)}, {s.lineno})") + ";"
            else:
                b = t.value.nar if getattr(t.value, "nar", None) is not None else t.value.ty
                k = S.gs(t.slice, b.p("dict").k) if t.k == "dict" else f"num({S.g(t.slice)})"
                out += S.seq([t.value, t.slice], [S.g(t.value), k], lambda a, b: f"del_<{S.ok(t, 'key' if t.k == 'dict' else 'index')}>({a}, {b}, {s.lineno})") + ";"
        return out
