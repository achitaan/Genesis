"""Bank with journal, undo, reports"""
import sys
from abc import ABC, abstractmethod
from decimal import Decimal, InvalidOperation
from enum import Enum
class Kind(str, Enum):
    CHECKING = "checking"
    SAVINGS = "savings"
class BankError(Exception): pass
class Insufficient(BankError):
    def __init__(self, acct, need):
        self.acct, self.need = acct, need
        super().__init__(f"{acct.id}: short by {need:.2f}")
class Account:
    _next = 100
    fee = Decimal("0")
    def __init__(self, owner, kind, balance=Decimal(0)):
        self.id = f"{kind.value[0].upper()}{Account._next}"; Account._next += 1
        self.owner, self.kind, self.balance = owner, kind, balance
    @staticmethod
    def make(kind, *args, **kw):
        cls = {Kind.CHECKING: Checking, Kind.SAVINGS: Savings}[kind]
        return cls(*args, **kw)
    @property
    def available(self): return self.balance
    def withdraw(self, x):
        total = x + self.fee
        if total > self.available: raise Insufficient(self, total - self.available)
        self.balance -= total
    def deposit(self, x):
        if x <= 0: raise BankError(f"bad amount {x}")
        self.balance += x
    def month(self): pass
    def __str__(self): return f"{self.id} {self.owner:<6}{self.balance:>10.2f}"
class Checking(Account):
    fee = Decimal("0.25")
    def __init__(self, owner, balance=Decimal(0), *, overdraft=Decimal(50)): super().__init__(owner, Kind.CHECKING, balance); self.overdraft = overdraft
    @property
    def available(self): return super().available + self.overdraft
class Savings(Account):
    def __init__(self, owner, balance=Decimal(0), rate=Decimal("0.02")): super().__init__(owner, Kind.SAVINGS, balance); self.rate = rate
    def month(self): self.balance += (self.balance * self.rate / 12).quantize(Decimal("0.01"))
class Action(ABC):
    @abstractmethod
    def do(self): ...
    @abstractmethod
    def undo(self): ...
class Move(Action):
    def __init__(self, a, b, x): self.a, self.b, self.x = a, b, x
    def do(self):
        self.before = self.a.balance, self.b.balance
        self.a.withdraw(self.x)
        try: self.b.deposit(self.x)
        except BankError: self.a.balance = self.before[0]; raise
    def undo(self): self.a.balance, self.b.balance = self.before
    def __repr__(self): return f"Move({self.a.id}->{self.b.id}, {self.x})"
class Bank:
    def __init__(self): self.accts, self.done = {}, []
    def open(self, kind, owner, *rest):
        a = Account.make(Kind(kind), owner, *map(Decimal, rest)); self.accts[a.id] = a; return a.id
    def acct(self, i):
        if (a := self.accts.get(i)) is None: raise BankError(f"no account {i}")
        return a
    def move(self, a, b, x): m = Move(self.acct(a), self.acct(b), Decimal(x)); m.do(); self.done.append(m); return repr(m)
    def undo(self):
        if not self.done: raise BankError("nothing to undo")
        m = self.done.pop(); m.undo(); return f"undid {m}"
    def month(self): [a.month() for a in self.accts.values()]
    def report(self): return "\n".join(str(a) for a in sorted(self.accts.values(), key=lambda a: (-a.balance, a.id))) + f"\ntotal {sum(a.balance for a in self.accts.values()):,.2f}"
b = Bank()
for line in """open checking ann 100
open savings bob 1500.50
open gold cy
move C100 S101 120.10
move C100 S101 120.10
move S101 C100 -5
move C100 S999 1
move C100 S101 abc
report
month
report
undo
undo
report
fly""".splitlines():
    cmd, *args = line.split()
    try:
        fn = getattr(b, cmd, None)
        if fn is None: raise BankError(f"unknown command {cmd}")
        r = fn(*args)
        if r is not None: print(r)
    except Insufficient as e: print("insufficient:", e, e.acct.owner, e.need)
    except (BankError, ValueError) as e: print("error:", e)
    except InvalidOperation: print("not a number:", args[-1])
