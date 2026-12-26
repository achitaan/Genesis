"""Translate a constant regular expression into C++ matching functions.

Every node becomes a function that matches at one position and then calls the function for what
follows it, so backtracking is the C++ call stack. Python's own parser reads the pattern.
"""
import re
import warnings
from re import _constants as C
from re import _parser

from types_ import Refused

FOLD = {0x130: "i", 0x131: "i", 0x17F: "s", 0x212A: "k"}


class Regex:
    count = 0

    def __init__(self, pattern, flags, line):
        Regex.count += 1
        self.id, self.line, self.out, self.n, self.reps = Regex.count, line, [], 0, 0
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self.tree = _parser.parse(pattern, flags)
        except re.error as e:
            raise Refused(line, f"this regular expression is not valid: {e}") from None
        self.flags = self.tree.state.flags
        if self.flags & re.LOCALE or not isinstance(pattern, str):
            self.no("byte patterns and locale rules")
        self.groups = self.tree.state.groups - 1
        self.names = {v: k for k, v in self.tree.state.groupdict.items()}
        if self.groups > 30:
            self.no("more than 30 groups")
        self.sure, self.digits = set(), {0} if self.only_digits(self.tree) else set()
        self.find_sure(self.tree, True)
        self.always_last = self.closes(self.tree) and len(self.names) == self.groups
        self.start = self.seq(list(self.tree), "rx_end")
        self.pattern = pattern

    def no(self, what):
        raise Refused(self.line, f"{what} in a regular expression are not supported yet")

    # ----- what a match tells us -----
    def only_digits(self, items):
        def one(op, a):
            if op is C.IN:
                return all(o is C.RANGE and 48 <= x[0] and x[1] <= 57 or o is C.LITERAL and 48 <= x <= 57 or o is C.CATEGORY and x is C.CATEGORY_DIGIT for o, x in a)
            return op is C.LITERAL and 48 <= a <= 57 or op is C.MAX_REPEAT and len(a[2]) == 1 and one(*a[2][0])
        items = list(items)
        return all(one(*i) for i in items) and any(op is not C.MAX_REPEAT or a[0] > 0 for op, a in items)

    def find_sure(self, items, sure):
        """Groups that take part in every match."""
        for op, a in items:
            if op is C.SUBPATTERN:
                g, _, _, p = a
                if g is not None:
                    if sure:
                        self.sure.add(g)
                    if self.only_digits(p):
                        self.digits.add(g)
                self.find_sure(p, sure)
            elif op is C.BRANCH:
                for p in a[1]:
                    self.find_sure(p, False)
            elif op in (C.MAX_REPEAT, C.MIN_REPEAT):
                self.find_sure(a[2], sure and a[0] > 0)
            elif op in (C.ASSERT, C.ASSERT_NOT):
                self.find_sure(a[1], sure and op is C.ASSERT)

    def closes(self, items):
        return any(op is C.SUBPATTERN and a[0] is not None or op is C.BRANCH and all(self.closes(p) for p in a[1]) for op, a in items)

    # ----- code -----
    def fn(self, body):
        self.n += 1
        name = f"r{self.id}_{self.n}"
        self.out.append(f"static bool {name}(RxS &s, size_t i) {{ {body} }}")
        return name

    def seq(self, items, k):
        if not items:
            return k
        for i in range(len(items) - 1, -1, -1):
            k = self.node(*items[i], k)
        return k

    def pred(self, op, a):
        """A C++ condition on the character c."""
        fold = self.flags & re.IGNORECASE
        test = {C.LITERAL: lambda: f"c == {a}", C.NOT_LITERAL: lambda: f"c == {a}", C.ANY: lambda: "true" if self.flags & re.DOTALL else "c != 10", C.IN: lambda: self.members(a)}[op]()
        if fold and op is not C.ANY:
            codes = [a] if op is not C.IN else [x for o, v in a if o in (C.LITERAL, C.RANGE) for x in (v if o is C.RANGE else (v,))]
            if any(x > 127 for x in codes):
                self.no("IGNORECASE with non-ASCII letters")
            extra = "" if self.flags & re.ASCII else "".join(f" if (d == {x}) c = '{y}';" for x, y in FOLD.items())
            test = f"[&](uint32_t d) {{ uint32_t c = d;{extra} if ({test}) return true; if (c < 128 && isalpha(c)) {{ c ^= 32; return ({test}); }} return false; }}(c)"
        if op is C.NOT_LITERAL or op is C.IN and a[0][0] is C.NEGATE:
            return f"!({test})"
        return test

    def members(self, items):
        out = []
        for op, a in items:
            if op is C.LITERAL:
                out.append(f"c == {a}")
            elif op is C.RANGE:
                out.append(f"(c >= {a[0]} && c <= {a[1]})")
            elif op is C.CATEGORY:
                out.append(self.category(a))
        return " || ".join(out) or "false"

    def category(self, a):
        n = str(a).removeprefix("CATEGORY_")
        neg = n.startswith("NOT_")
        n = n.removeprefix("NOT_")
        ascii_ = self.flags & re.ASCII
        f = {"DIGIT": "(c >= 48 && c <= 57)" if ascii_ else "rx_digit(c)", "SPACE": "rx_aspace(c)" if ascii_ else "rx_space(c)", "WORD": "rx_aword(c)" if ascii_ else "rx_word(c)"}[n]
        return "!" + f if neg else f

    def node(self, op, a, k):
        one = (C.LITERAL, C.NOT_LITERAL, C.ANY, C.IN)
        if op in one:
            return self.fn(f"if (i >= s.n) return false; uint32_t c = rx_ch(s, i); return ({self.pred(op, a)}) && {k}(s, i);")
        if op in (C.MAX_REPEAT, C.MIN_REPEAT):
            lo, hi, p = a
            hi = 1 << 62 if hi is C.MAXREPEAT else hi
            if len(p) == 1 and p[0][0] in one:
                step = f"size_t j = i; if (j >= s.n) break; uint32_t c = rx_ch(s, j); if (!({self.pred(*p[0])})) break; i = j; ++n;"
                if op is C.MAX_REPEAT:
                    return self.fn(f"int64_t n = 0; while (n < {hi}L) {{ {step} }} while (n >= {lo}) {{ if ({k}(s, i)) return true; if (n-- == 0) break; i = rx_back(s, i); }} return false;")
                return self.fn(f"int64_t n = 0; while (true) {{ if (n >= {lo} && {k}(s, i)) return true; if (n >= {hi}L) break; {step} }} return false;")
            r, self.reps = self.reps, self.reps + 1
            if self.reps > 30:
                self.no("so many repeats")
            loop = f"r{self.id}_loop{r}"
            self.out.append(f"static bool {loop}(RxS &s, size_t i);")
            body = self.seq(list(p), loop)
            more = f"{{ s.cnt[{r}] = n + 1; s.at[{r}] = i; if ({body}(s, i)) return true; s.cnt[{r}] = n; s.at[{r}] = l; }}"
            may = f"if (n < {hi}L && l != (int64_t)i)"
            rest = f"{may} {more} return {k}(s, i);" if op is C.MAX_REPEAT else f"if ({k}(s, i)) return true; {may} {more} return false;"
            self.out.append(f"static bool {loop}(RxS &s, size_t i) {{ RxDeep q(s); int64_t n = s.cnt[{r}], l = s.at[{r}]; if (n < {lo}) {{ s.cnt[{r}] = n + 1; if ({body}(s, i)) return true; s.cnt[{r}] = n; return false; }} {rest} }}")
            return self.fn(f"int64_t n = s.cnt[{r}], l = s.at[{r}]; s.cnt[{r}] = 0; s.at[{r}] = -1; if ({loop}(s, i)) return true; s.cnt[{r}] = n; s.at[{r}] = l; return false;")
        if op is C.SUBPATTERN:
            g, on, off, p = a
            if on or off:
                self.no("flags inside a group")
            if g is None:
                return self.seq(list(p), k)
            close = self.fn(f"int64_t a = s.g[{2 * g}], b = s.g[{2 * g + 1}]; int l = s.last; s.g[{2 * g}] = s.st[{g}]; s.g[{2 * g + 1}] = i; s.last = {g}; if ({k}(s, i)) return true; s.g[{2 * g}] = a; s.g[{2 * g + 1}] = b; s.last = l; return false;")
            inner = self.seq(list(p), close)
            return self.fn(f"int64_t o = s.st[{g}]; s.st[{g}] = i; if ({inner}(s, i)) return true; s.st[{g}] = o; return false;")
        if op is C.BRANCH:
            return self.fn("return " + " || ".join(f"{self.seq(list(p), k)}(s, i)" for p in a[1]) + ";")
        if op is C.AT:
            multi = self.flags & re.MULTILINE
            asc = "true" if self.flags & re.ASCII else "false"
            test = {C.AT_BEGINNING: "i == 0" + (" || s.p[i - 1] == 10" if multi else ""), C.AT_BEGINNING_STRING: "i == 0", C.AT_END: "i == s.n || " + ("s.p[i] == 10" if multi else "(i + 1 == s.n && s.p[i] == 10)"),
                    C.AT_END_STRING: "i == s.n", C.AT_BOUNDARY: f"rx_bound<{asc}>(s, i)", C.AT_NON_BOUNDARY: f"s.n && !rx_bound<{asc}>(s, i)"}[a]
            return self.fn(f"return ({test}) && {k}(s, i);")
        if op in (C.ASSERT, C.ASSERT_NOT):
            direction, p = a
            inner = self.seq(list(p), "rx_yes")
            move = ""
            if direction < 0:
                w = p.getwidth()[0]
                move = f"for (int n = 0; n < {w}; ++n) {{ if (!i) return {'false' if op is C.ASSERT else k + '(s, at)'}; i = rx_back(s, i); }} "
            if op is C.ASSERT_NOT:
                return self.fn(f"size_t at = i; RxS o = s; {move}if ({inner}(s, i)) {{ s = o; return false; }} return {k}(s, at);")
            return self.fn(f"size_t at = i; {move}RxS o = s; if (!{inner}(s, i)) return false; if ({k}(s, at)) return true; s = o; return false;")
        if op is C.GROUPREF:
            how = "rx_ref" if not self.flags & re.IGNORECASE else "rx_ref_any<true>" if self.flags & re.ASCII else "rx_ref_any<false>"
            return self.fn(f"return {how}(s, {a}, i) && {k}(s, i);")
        self.no(str(op).lower().replace("_", " "))

    def code(self):
        from infer import cstr
        names = ", ".join(f'"{self.names[i]}"' if i in self.names else "nullptr" for i in range(self.groups + 1))
        return "\n".join(self.out) + f"\nstatic const Rx rx{self.id}{{{self.groups}, {self.start}, {{{names}}}, nullptr, {cstr(self.pattern)}}};"

    def template(self, text):
        """A replacement string as literal pieces and group numbers."""
        class Fake:
            groups, groupindex = self.groups + 0, {v: k for k, v in self.names.items()}
        try:
            return _parser.parse_template(text, Fake)
        except (re.error, IndexError) as e:
            raise Refused(self.line, f"this replacement text is not valid: {e}") from None
