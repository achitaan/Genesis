"""An event-sourced bank driven by a line-based command language.

Commands are validated against the current state and produce immutable events.
Every balance, statement and report is a projection folded from the event
store, so any projection can be rebuilt or evaluated as of an earlier event.

    open ACCOUNT OWNER [limit AMOUNT]      freeze|unfreeze|close ACCOUNT
    deposit|withdraw ACCOUNT AMOUNT [MEMO] transfer FROM TO AMOUNT [MEMO]
    day N                                  undo EVENT
    begin | commit | rollback
    show balances|events|audit
    statement ACCOUNT                      balance ACCOUNT [at EVENT]
"""

from __future__ import annotations

import shlex
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from functools import singledispatchmethod
from typing import ClassVar, Protocol

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class BankError(Exception):
    """A command was rejected; the event store is unchanged."""


def money(amount: Decimal) -> str:
    return f"{amount:,.2f}"


def parse_amount(text: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise BankError(f"'{text}' is not an amount") from None
    if not amount.is_finite() or amount <= 0:
        raise BankError("amount must be positive")
    if amount != amount.quantize(CENT):
        raise BankError("amount has more than two decimals")
    return amount.quantize(CENT)


# --------------------------------------------------------------------------
# Events


@dataclass(frozen=True, kw_only=True)
class Event:
    """Base of all facts.  The store assigns ``number`` when it appends."""

    day: int
    number: int = 0
    reverses: int | None = None

    @property
    def name(self) -> str:
        return type(self).__name__


@dataclass(frozen=True, kw_only=True)
class Opened(Event):
    account: str
    owner: str
    limit: Decimal = ZERO


@dataclass(frozen=True, kw_only=True)
class StatusChanged(Event):
    account: str
    status: str


@dataclass(frozen=True, kw_only=True)
class Deposited(Event):
    account: str
    amount: Decimal
    memo: str = ""


@dataclass(frozen=True, kw_only=True)
class Withdrawn(Event):
    account: str
    amount: Decimal
    memo: str = ""


@dataclass(frozen=True, kw_only=True)
class Transferred(Event):
    source: str
    target: str
    amount: Decimal
    memo: str = ""


def postings(event: Event) -> Iterator[tuple[str, Decimal, str]]:
    """Yield (account, signed amount, description) for money-moving events."""
    match event:
        case Deposited(account=account, amount=amount, memo=memo):
            yield account, amount, memo or "deposit"
        case Withdrawn(account=account, amount=amount, memo=memo):
            yield account, -amount, memo or "withdrawal"
        case Transferred(source=source, target=target, amount=amount, memo=memo):
            suffix = f" ({memo})" if memo else ""
            yield source, -amount, f"to {target}{suffix}"
            yield target, amount, f"from {source}{suffix}"


# --------------------------------------------------------------------------
# Projections


class Projection(Protocol):
    def apply(self, event: Event) -> None: ...


@dataclass
class Account:
    name: str
    owner: str
    limit: Decimal
    balance: Decimal = ZERO
    status: str = "active"

    @property
    def available(self) -> Decimal:
        return self.balance + self.limit


class Accounts:
    """Current state of every account; also what commands validate against."""

    def __init__(self) -> None:
        self.by_name: dict[str, Account] = {}

    @singledispatchmethod
    def apply(self, event: Event) -> None:
        for name, amount, _ in postings(event):
            self.by_name[name].balance += amount

    @apply.register
    def _(self, event: Opened) -> None:
        self.by_name[event.account] = Account(event.account, event.owner, event.limit)

    @apply.register
    def _(self, event: StatusChanged) -> None:
        self.by_name[event.account].status = event.status

    def find(self, name: str) -> Account:
        try:
            return self.by_name[name]
        except KeyError:
            raise BankError(f"no account {name}") from None

    def usable(self, name: str) -> Account:
        account = self.find(name)
        if account.status != "active":
            raise BankError(f"account {name} is {account.status}")
        return account


class Statements:
    """Running lines per account."""

    def __init__(self) -> None:
        self.lines = defaultdict[str, list[tuple[int, str, Decimal, Decimal]]](list)

    def apply(self, event: Event) -> None:
        for name, amount, text in postings(event):
            lines = self.lines[name]
            balance = (lines[-1][3] if lines else ZERO) + amount
            lines.append((event.day, text, amount, balance))


def project[P: Projection](projection: P, events: Iterable[Event]) -> P:
    for event in events:
        projection.apply(event)
    return projection


# --------------------------------------------------------------------------
# Store


@dataclass
class EventStore:
    """Append-only log that keeps its subscribed projections up to date."""

    events: list[Event] = field(default_factory=list)
    subscribers: list[Projection] = field(default_factory=list)

    def append(self, event: Event) -> Event:
        stored = replace(event, number=len(self.events) + 1)
        self.events.append(stored)
        for subscriber in self.subscribers:
            subscriber.apply(stored)
        return stored

    def get(self, number: int) -> Event:
        if not 1 <= number <= len(self.events):
            raise BankError(f"no event {number}")
        return self.events[number - 1]


class Bank:
    """Decides which events a command causes."""

    def __init__(self) -> None:
        self.day = 1
        self.savepoint: tuple[int, int] | None = None
        self._load([])

    def _load(self, events: list[Event]) -> None:
        self.accounts = project(Accounts(), events)
        self.statements = project(Statements(), events)
        self.store = EventStore(events, [self.accounts, self.statements])

    # Commands

    def open(self, name: str, owner: str, limit: Decimal) -> Event:
        if name in self.accounts.by_name:
            raise BankError(f"account {name} already exists")
        return self.store.append(
            Opened(day=self.day, account=name, owner=owner, limit=limit))

    def deposit(self, name: str, amount: Decimal, memo: str) -> Event:
        self.accounts.usable(name)
        return self.store.append(
            Deposited(day=self.day, account=name, amount=amount, memo=memo))

    def withdraw(self, name: str, amount: Decimal, memo: str) -> Event:
        self._require_funds(name, amount)
        return self.store.append(
            Withdrawn(day=self.day, account=name, amount=amount, memo=memo))

    def transfer(self, source: str, target: str, amount: Decimal, memo: str) -> Event:
        if source == target:
            raise BankError("cannot transfer to the same account")
        self.accounts.usable(target)
        self._require_funds(source, amount)
        return self.store.append(Transferred(
            day=self.day, source=source, target=target, amount=amount, memo=memo))

    def set_status(self, name: str, status: str) -> Event:
        account = self.accounts.find(name)
        if account.status == status:
            raise BankError(f"account {name} is already {status}")
        if account.status == "closed":
            raise BankError(f"account {name} is closed")
        if status == "closed" and account.balance:
            raise BankError(f"account {name} still holds {money(account.balance)}")
        return self.store.append(
            StatusChanged(day=self.day, account=name, status=status))

    def undo(self, number: int) -> Event:
        """Append the opposite of a money event; history is never edited."""
        original = self.store.get(number)
        if any(event.reverses == number for event in self.store.events):
            raise BankError(f"event {number} was already reversed")
        common = {"day": self.day, "reverses": number, "memo": f"reversal of #{number}"}
        opposite: Event
        match original:
            case Event(reverses=int()):
                raise BankError("a reversal cannot be reversed")
            case Deposited(account=name, amount=amount):
                self._require_funds(name, amount)
                opposite = Withdrawn(account=name, amount=amount, **common)
            case Withdrawn(account=name, amount=amount):
                self.accounts.usable(name)
                opposite = Deposited(account=name, amount=amount, **common)
            case Transferred(source=source, target=target, amount=amount):
                self.accounts.usable(source)
                self._require_funds(target, amount)
                opposite = Transferred(
                    source=target, target=source, amount=amount, **common)
            case _:
                raise BankError(f"{original.name} events cannot be reversed")
        return self.store.append(opposite)

    def advance_to(self, day: int) -> None:
        if day <= self.day:
            raise BankError(f"day must be later than {self.day}")
        self.day = day

    def begin(self) -> None:
        if self.savepoint is not None:
            raise BankError("a transaction is already open")
        self.savepoint = (len(self.store.events), self.day)

    def finish(self, *, keep: bool) -> int:
        if self.savepoint is None:
            raise BankError("no transaction is open")
        (length, day), self.savepoint = self.savepoint, None
        count = len(self.store.events) - length
        if not keep:
            self.day = day
            self._load(self.store.events[:length])
        return count

    def _require_funds(self, name: str, amount: Decimal) -> None:
        account = self.accounts.usable(name)
        if account.available < amount:
            raise BankError(f"account {name} has {money(account.available)} available, "
                            f"needs {money(amount)}")


# --------------------------------------------------------------------------
# Command line


class Shell:
    """Parses commands, calls the bank and formats what it returns."""

    USAGE: ClassVar[dict[str, tuple[int, int]]] = {
        "open": (2, 4), "deposit": (2, 3), "withdraw": (2, 3), "transfer": (3, 4),
        "freeze": (1, 1), "unfreeze": (1, 1), "close": (1, 1),
        "undo": (1, 1), "day": (1, 1), "begin": (0, 0), "commit": (0, 0),
        "rollback": (0, 0), "show": (1, 1), "statement": (1, 1), "balance": (1, 3),
    }

    def __init__(self, bank: Bank) -> None:
        self.bank = bank

    def execute(self, line: str) -> Iterable[str]:
        try:
            verb, *args = shlex.split(line, comments=True)
        except ValueError as error:
            raise BankError(f"cannot read command: {error}") from None
        if verb not in self.USAGE:
            raise BankError(f"unknown command '{verb}'")
        low, high = self.USAGE[verb]
        if not low <= len(args) <= high:
            expected = str(low) if low == high else f"{low} to {high}"
            raise BankError(f"{verb} takes {expected} arguments, got {len(args)}")
        return self._dispatch(verb, args)

    def _dispatch(self, verb: str, args: list[str]) -> Iterable[str]:
        bank = self.bank
        match verb, args:
            case "open", [name, owner]:
                return [self._describe(bank.open(name, owner, ZERO))]
            case "open", [name, owner, "limit", limit]:
                return [self._describe(bank.open(name, owner, parse_amount(limit)))]
            case ("deposit" | "withdraw") as kind, [name, amount, *memo]:
                action = bank.deposit if kind == "deposit" else bank.withdraw
                return [self._describe(action(name, parse_amount(amount), " ".join(memo)))]
            case "transfer", [source, target, amount, *memo]:
                event = bank.transfer(source, target, parse_amount(amount), " ".join(memo))
                return [self._describe(event)]
            case ("freeze" | "unfreeze" | "close"), [name]:
                status = {"freeze": "frozen", "unfreeze": "active", "close": "closed"}[verb]
                return [self._describe(bank.set_status(name, status))]
            case "undo", [number]:
                return [self._describe(bank.undo(self._integer(number)))]
            case "day", [number]:
                bank.advance_to(self._integer(number))
                return [f"day {bank.day}"]
            case "begin", []:
                bank.begin()
                return ["transaction started"]
            case ("commit" | "rollback"), []:
                count = bank.finish(keep=verb == "commit")
                outcome = "committed" if verb == "commit" else "discarded"
                return [f"{outcome} {count} events"]
            case "show", [report]:
                return self._report(report)
            case "statement", [name]:
                return self._statement(name)
            case "balance", [name]:
                return [f"{name}: {money(bank.accounts.find(name).balance)}"]
            case "balance", [name, "at", number]:
                position = bank.store.get(self._integer(number)).number
                past = project(Accounts(), bank.store.events[:position])
                return [f"{name} after #{position}: {money(past.find(name).balance)}"]
        raise BankError(f"cannot understand the arguments of {verb}")

    @staticmethod
    def _integer(text: str) -> int:
        if not text.isdecimal():
            raise BankError(f"'{text}' is not a whole number")
        return int(text)

    @staticmethod
    def _describe(event: Event) -> str:
        moves = ", ".join(f"{name} {amount:+,.2f}" for name, amount, _ in postings(event))
        match event:
            case Opened(account=name, owner=owner, limit=limit):
                detail = f"{name} for {owner}" + (f", limit {money(limit)}" if limit else "")
            case StatusChanged(account=name, status=status):
                detail = f"{name} is {status}"
            case _:
                detail = moves
        note = f" [reverses #{event.reverses}]" if event.reverses else ""
        return f"#{event.number} {event.name}: {detail}{note}"

    def _report(self, name: str) -> Iterable[str]:
        reports: dict[str, Callable[[], Iterable[str]]] = {
            "balances": self._balances,
            "events": lambda: map(self._describe, self.bank.store.events),
            "audit": self._audit,
        }
        if name not in reports:
            raise BankError(f"no report '{name}', try {', '.join(sorted(reports))}")
        return reports[name]()

    def _balances(self) -> Iterator[str]:
        accounts = self.bank.accounts.by_name.values()
        for account in sorted(accounts, key=lambda a: a.name):
            yield (f"{account.name:<10}{account.owner:<14}"
                   f"{money(account.balance):>12}  {account.status}")
        yield f"{'total':<24}{money(sum((a.balance for a in accounts), ZERO)):>12}"

    def _audit(self) -> Iterator[str]:
        """Replay the log and compare with the live projection."""
        events = self.bank.store.events
        replayed = project(Accounts(), events)
        same = replayed.by_name == self.bank.accounts.by_name
        yield f"replayed {len(events)} events: {'consistent' if same else 'MISMATCH'}"
        for name, count in sorted(Counter(event.name for event in events).items()):
            yield f"  {name}: {count}"

    def _statement(self, name: str) -> Iterator[str]:
        account = self.bank.accounts.find(name)
        yield f"statement for {name} ({account.owner})"
        for day, text, amount, balance in self.bank.statements.lines[name]:
            yield f"  day {day:<3} {text:<28}{amount:>+12,.2f}{money(balance):>12}"


def main() -> None:
    shell = Shell(Bank())
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        print(f"> {line}")
        try:
            for output in shell.execute(line):
                print(f"  {output}")
        except BankError as error:
            print(f"  error on line {number}: {error}")


if __name__ == "__main__":
    main()
