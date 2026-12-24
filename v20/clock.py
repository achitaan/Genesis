"""datetime.time, written in Python: a class that the program gets as its own, with datetime.combine and dt.time()."""
import ast

from classes import at
from library import placed

SOURCE = """
class Clock_:
    def __init__(self, hour=0, minute=0, second=0, microsecond=0):
        if not 0 <= hour < 24: raise ValueError('hour must be in 0..23' + SEEN_hour)
        if not 0 <= minute < 60: raise ValueError('minute must be in 0..59' + SEEN_minute)
        if not 0 <= second < 60: raise ValueError('second must be in 0..59' + SEEN_second)
        if not 0 <= microsecond < 1000000: raise ValueError('microsecond must be in 0..999999' + SEEN_microsecond)
        self.hour = hour
        self.minute = minute
        self.second = second
        self.microsecond = microsecond
    def key_(self): return (self.hour * 60 + self.minute) * 60000000 + self.second * 1000000 + self.microsecond
    def __eq__(self, o): return isinstance(o, Clock_) and self.key_() == o.key_()
    def __lt__(self, o): 
        if isinstance(o, Clock_): return self.key_() < o.key_()
        return NotImplemented
    def __le__(self, o): 
        if isinstance(o, Clock_): return self.key_() <= o.key_()
        return NotImplemented
    def __gt__(self, o): 
        if isinstance(o, Clock_): return self.key_() > o.key_()
        return NotImplemented
    def __ge__(self, o): 
        if isinstance(o, Clock_): return self.key_() >= o.key_()
        return NotImplemented
    def __hash__(self): return self.key_()
    def isoformat(self, timespec='auto'):
        if timespec == 'hours': return f'{self.hour:02d}'
        if timespec == 'minutes': return f'{self.hour:02d}:{self.minute:02d}'
        out = f'{self.hour:02d}:{self.minute:02d}:{self.second:02d}'
        return out + f'.{self.microsecond:06d}' if self.microsecond and timespec == 'auto' or timespec == 'microseconds' else out
    def __str__(self): return self.isoformat()
    def __repr__(self): return f'datetime.time({self.hour}, {self.minute}' + (f', {self.second}, {self.microsecond})' if self.microsecond else f', {self.second})' if self.second else ')')
    def strftime(self, form): return DT(1900, 1, 1, self.hour, self.minute, self.second, self.microsecond).strftime(form)
    def __format__(self, form): return self.strftime(form) if form else str(self)
    def replace(self, hour=-1, minute=-1, second=-1, microsecond=-1): return Clock_(self.hour if hour == -1 else hour, self.minute if minute == -1 else minute, self.second if second == -1 else second, self.microsecond if microsecond == -1 else microsecond)
def clock_from_(d): return Clock_(d.hour, d.minute, d.second, d.microsecond)
def clock_join_(d, t): return DT(d.year, d.month, d.day, t.hour, t.minute, t.second, t.microsecond)
def clock_date_(given):
    ns = list(given)
    if len(ns) != 3: raise TypeError(f'function missing required arguments or takes at most 3 arguments ({len(ns)} given)')
    return D_T(ns[0], ns[1], ns[2])
def clock_datetime_(given):
    ns = list(given)
    if not 3 <= len(ns) <= 7: raise TypeError(f'function missing required arguments or takes at most 7 arguments ({len(ns)} given)')
    ns += [0] * (7 - len(ns))
    return DT(ns[0], ns[1], ns[2], ns[3], ns[4], ns[5], ns[6])
def clock_iso_(text):
    body = text[1:] if text[:1] == 'T' else text
    if body[-1:] == 'Z' or '+' in body or '-' in body: native_stop('time zones are not supported by the experiment')
    parts = body.split(':')
    if len(parts) == 1 and len(body) > 2 and body[:4].isdigit(): native_stop('this form of a time is not supported by the experiment')
    if len(parts) == 2 and len(body) > 5 and body[5] in '.,': native_stop('this form of a time is not supported by the experiment')
    micro = 0
    if len(parts) == 3 and parts[2][2:3] in ('.', ','):
        more = parts[2][3:]
        if not more or not more.isascii() or not more.isdigit(): raise ValueError(f'Invalid isoformat string: {text!r}')
        micro = int((more + '00000')[:6])
        parts[2] = parts[2][:2]
    if not 1 <= len(parts) <= 3 or not all(len(p) == 2 and p.isascii() and p.isdigit() for p in parts): raise ValueError(f'Invalid isoformat string: {text!r}')
    ns = [int(p) for p in parts] + [0, 0]
    return Clock_(ns[0], ns[1], ns[2], micro)
"""


class Clock:
    def __init__(self, module):
        self.module = module
        self.mods = {a.asname or a.name for s in ast.walk(module) if isinstance(s, ast.Import) for a in s.names if a.name == "datetime"}
        self.froms = {a.asname or a.name: a.name for s in ast.walk(module) if isinstance(s, ast.ImportFrom) and s.module == "datetime" for a in s.names}
        self.stored = {n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(module) if isinstance(n, ast.arg)}
        self.methods = {n.name for n in ast.walk(module) if isinstance(n, ast.FunctionDef)}

    def full(self, n):
        """date, time or datetime.combine, without the module."""
        if isinstance(n, ast.Name):
            return self.froms.get(n.id) if n.id not in self.stored | self.methods else None
        if isinstance(n, ast.Attribute):
            if isinstance(n.value, ast.Name) and n.value.id in self.mods - self.stored:
                return n.attr
            f = self.full(n.value)
            return f and f"{f}.{n.attr}"
        return None

    def run(self):
        if not self.mods and not self.froms:
            return
        this, used = self, []
        call = lambda f, n, args, kw=(): at(ast.Call(ast.Name(f, ast.Load()), list(args), list(kw)), n)

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                f = this.full(n.func)
                if f in ("date", "datetime") and len(n.args) == 1 and isinstance(n.args[0], ast.Starred) and not n.keywords:
                    self.generic_visit(n)
                    used.append(n)
                    return call(f"clock_{f}_", n, [n.args[0].value])
                if f in ("datetime.combine", "time.fromisoformat"):
                    self.generic_visit(n)
                    used.append(n)
                    return call({"d": "clock_join_", "t": "clock_iso_"}[f[0]], n, n.args, n.keywords)
                self.generic_visit(n)
                if isinstance(n.func, ast.Attribute) and n.func.attr == "time" and not n.args and not n.keywords and "time" not in this.methods and (f is None or f in ("datetime.min.time", "datetime.max.time")):
                    used.append(n)
                    return call("clock_from_", n, [n.func.value])
                return n

            def visit(self, n):
                f = this.full(n) if isinstance(n, (ast.Name, ast.Attribute)) and isinstance(n.ctx, ast.Load) else None
                if f in ("time", "time.min", "time.max"):
                    used.append(n)
                    return at(ast.Name("Clock_", ast.Load()), n) if f == "time" else call("Clock_", n, [ast.Constant(x) for x in ((0, 0) if f == "time.min" else (23, 59, 59, 999999))])
                if f in ("date.min", "date.max", "datetime.min", "datetime.max"):
                    return at(ast.Call(n.value, [ast.Constant(x) for x in ((1, 1, 1) if f.endswith("min") else (9999, 12, 31) if f == "date.max" else (9999, 12, 31, 23, 59, 59, 999999))], []), n)
                return super().visit(n)
        this.module.body = [Do().visit(s) for s in this.module.body]
        if not used:
            return
        import sys
        text = SOURCE.replace("DT(", "Datetime_(").replace("D_T(", "Date_(")
        for f in ("hour", "minute", "second", "microsecond"):
            text = text.replace(f"SEEN_{f}", f"f', not {{{f}}}'" if sys.version_info >= (3, 14) else "''")
        for s in this.module.body[:]:
            if isinstance(s, ast.ImportFrom) and s.module == "datetime":
                s.names = [a for a in s.names if a.name != "time"]
                if not s.names:
                    this.module.body.remove(s)
        body = this.module.body
        i = 0
        while i < len(body) and (isinstance(body[i], ast.ImportFrom) and body[i].module == "__future__" or isinstance(body[i], ast.Expr) and isinstance(body[i].value, ast.Constant)):
            i += 1
        body[i:i] = [placed(s, used[0]) for s in ast.parse("from datetime import date as Date_, datetime as Datetime_\n" + text).body]
