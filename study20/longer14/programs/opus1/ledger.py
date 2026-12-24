"""Keep the books of a club for one year.

Commands are read from standard input, results are printed as plain text.
All amounts are kept as whole hundredths. A date is a pair (month, day).

The file has four parts: accounts and entries, the Ledger that holds them,
the reports, and the commands with their fields.
"""

import re
import sys
from bisect import insort
from collections import deque
from dataclasses import dataclass

ROOTS = ("assets", "debts", "equity", "income", "costs")
LARGEST_AMOUNT = 999999999  # in hundredths
MOST_OPEN_LINES = 16
BAR_LENGTH = 30
YEAR_START, YEAR_END = (1, 1), (12, 31)


class CommandError(Exception):
    """An error that is reported for a line of the input."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line


def money(amount):
    whole, hundredths = divmod(abs(amount), 100)
    return f"{'-' if amount < 0 else ''}{whole}.{hundredths:02}"


def column(amount):
    """An amount in 11 characters."""
    return money(amount).rjust(11)


def date_text(date):
    return "{:02}-{:02}".format(*date)


# ---------------------------------------------------------------------------
# Accounts and entries

class Account:
    """An account in the tree of accounts."""

    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent
        self.children = {}  # by name
        self.shut = False
        self.budget = None  # for every month

    @property
    def path(self):
        return self.name if self.parent is None else f"{self.parent.path}:{self.name}"

    @property
    def root(self):
        return self if self.parent is None else self.parent.root

    def tree(self):
        """This account and all below it, in the order of accounts."""
        yield self
        for name in sorted(self.children):
            yield from self.children[name].tree()

    def is_in(self, other):
        """Is this the other account, or one below it?"""
        return self is other or self.parent is not None and self.parent.is_in(other)


@dataclass
class EntryLine:
    account: Account
    amount: int
    settled: bool = False


@dataclass
class Entry:
    number: int
    date: tuple
    text: str
    lines: list
    cancelled: bool = False

    @property
    def order(self):
        return self.date, self.number

    @property
    def size(self):
        return sum(line.amount for line in self.lines if line.amount > 0)

    def __str__(self):
        return f"{self.number} {self.text}"


# ---------------------------------------------------------------------------
# The ledger

class Ledger:
    """The books. Methods that change something check for errors first."""

    def __init__(self):
        self.roots = {name: Account(name) for name in ROOTS}
        self.entries = []  # in the order of their numbers
        self.sorted_entries = []  # in the order of their dates, then numbers
        self.closed = 0  # the last closed month

    # Looking things up and common checks

    def accounts(self):
        for root in self.roots.values():
            yield from root.tree()

    def lookup(self, path):
        """The account with this path, or None."""
        first, *others = path.split(":")
        account = self.roots[first]
        for name in others:
            account = account.children.get(name)
            if account is None:
                return None
        return account

    def account(self, path):
        account = self.lookup(path)
        if account is None:
            raise CommandError(f"no account {path}")
        return account

    def open_accounts(self, paths):
        """The accounts for a new entry, which must all be there and open."""
        accounts = [self.account(path) for path in paths]
        for account in accounts:
            self.check_open(account)
        return accounts

    @staticmethod
    def check_open(account):
        if account.shut:
            raise CommandError(f"account {account.path} is shut")

    def check_month(self, month):
        if month <= self.closed:
            raise CommandError(f"month {month} is closed")

    def entry(self, number):
        if number > len(self.entries):
            raise CommandError(f"no entry {number}")
        return self.entries[number - 1]

    def valid_entry(self, number):
        entry = self.entry(number)
        if entry.cancelled:
            raise CommandError(f"entry {number} is cancelled")
        return entry

    def valid_entries(self, first=YEAR_START, last=YEAR_END):
        """The entries of this time that are not cancelled, in their order."""
        return [entry for entry in self.sorted_entries
                if not entry.cancelled and first <= entry.date <= last]

    def lines(self, first=YEAR_START, last=YEAR_END, within=None):
        """The pairs (entry, line) of this time; with an account WITHIN, only
        the lines of this account and those below it."""
        accounts = None if within is None else set(within.tree())
        return [(entry, line) for entry in self.valid_entries(first, last)
                for line in entry.lines if accounts is None or line.account in accounts]

    def own_sums(self, first=YEAR_START, last=YEAR_END):
        """For every account in its order the sum of its own lines."""
        sums = dict.fromkeys(self.accounts(), 0)
        for _, line in self.lines(first, last):
            sums[line.account] += line.amount
        return sums

    # Accounts

    def open(self, path):
        account = self.lookup(path)
        if account is not None and not account.shut:
            raise CommandError(f"account {path} is there already")
        above, _, name = path.rpartition(":")
        parent = self.account(above)
        self.check_open(parent)
        if account is None:
            parent.children[name] = Account(name, parent)
        else:
            account.shut = False

    def shut(self, path):
        account = self.account(path)
        self.check_open(account)
        self.check_changeable(account)
        for other in account.tree():
            if other is not account and not other.shut:
                raise CommandError(f"account {other.path} is open")
        held = self.own_sums()[account]
        if held:
            raise CommandError(f"account {path} holds {money(held)}")
        account.shut = True

    def rename(self, path, name):
        account = self.account(path)
        self.check_changeable(account)
        siblings = account.parent.children
        if name in siblings:
            raise CommandError(f"account {siblings[name].path} is there already")
        del siblings[account.name]
        siblings[name] = account
        account.name = name

    @staticmethod
    def check_changeable(account):
        if account.parent is None:
            raise CommandError(f"account {account.path} must stay")

    def plan(self, path, amount):
        account = self.account(path)
        if account.root.name not in ("income", "costs"):
            raise CommandError(f"no budget for {path}")
        account.budget = amount

    # Entries

    def add_entry(self, date, text, lines):
        """Make an entry of pairs (account, amount) and return its number."""
        entry = Entry(len(self.entries) + 1, date, text, [EntryLine(*line) for line in lines])
        self.entries.append(entry)
        insort(self.sorted_entries, entry, key=lambda entry: entry.order)
        return entry.number

    def move(self, date, source, target, amount, text):
        source, target = self.open_accounts([source, target])
        self.check_month(date[0])
        if source is target:
            raise CommandError("accounts are the same")
        return self.add_entry(date, text, [(source, -amount), (target, amount)])

    def share(self, date, source, amount, targets, weights, text):
        source, *targets = self.open_accounts([source, *targets])
        self.check_month(date[0])
        total = sum(weights)
        parts = [amount * weight // total for weight in weights]
        # The parts that lost most by rounding down get what is left over
        by_loss = sorted(range(len(parts)), key=lambda index: -(amount * weights[index] % total))
        for index in by_loss[:amount - sum(parts)]:
            parts[index] += 1
        lines = [(target, part) for target, part in zip(targets, parts) if part]
        return self.add_entry(date, text, [(source, -amount), *lines])

    def repeat(self, number, times):
        """Copy an entry and return the numbers of the copies."""
        entry = self.valid_entry(number)
        for line in entry.lines:
            self.check_open(line.account)
        month, day = entry.date
        if month + times > 12:
            raise CommandError(f"only {12 - month} months are left")
        self.check_month(month + 1)
        lines = [(line.account, line.amount) for line in entry.lines]
        return [self.add_entry((month + later, day), entry.text, lines)
                for later in range(1, times + 1)]

    def cancel(self, number):
        entry = self.valid_entry(number)
        for line in entry.lines:
            self.check_open(line.account)
        self.check_month(entry.date[0])
        if any(line.settled for line in entry.lines):
            raise CommandError(f"entry {number} is settled")
        entry.cancelled = True

    def close(self, month):
        """Close all months up to this one; return the number of entries."""
        self.check_month(month)
        count = len(self.valid_entries((self.closed + 1, 1), (month, 31)))
        self.closed = month
        return count

    def settle(self, path, date, amount):
        """Settle lines so that the settled ones have the sum AMOUNT. Return
        the number of these lines, and the pairs (entry, line) left open."""
        account = self.account(path)
        open_lines = []
        missing = amount
        for entry, line in self.lines():
            if line.account is account:
                if line.settled:
                    missing -= line.amount
                elif entry.date <= date:
                    open_lines.append((entry, line))
        if len(open_lines) > MOST_OPEN_LINES:
            raise CommandError(f"more than {MOST_OPEN_LINES} open lines")
        chosen = best_choice([line.amount for _, line in open_lines], missing)
        if chosen is None:
            raise CommandError("cannot be settled")
        left = []
        for (entry, line), is_chosen in zip(open_lines, chosen):
            if is_chosen:
                line.settled = True
            else:
                left.append((entry, line))
        return len(open_lines) - len(left), left


def best_choice(amounts, total):
    """Choose as many amounts as possible with this sum, preferring earlier
    ones. Return a tuple of a bool for every amount, or None."""
    # For every sum the best choice among the amounts so far. Choices with the
    # same number of amounts compare just as asked for, since True > False.
    best = {0: (0, ())}
    for amount in amounts:
        new = {}
        for held, (count, chosen) in best.items():
            for result, choice in ((held, (count, (*chosen, False))),
                                   (held + amount, (count + 1, (*chosen, True)))):
                if result not in new or new[result] < choice:
                    new[result] = choice
        best = new
    return best[total][1] if total in best else None


# ---------------------------------------------------------------------------
# Reports. They return the lines to print.

def aligned(rows):
    """Lines of names and amounts, both aligned to the longest one."""
    texts = [(name, money(amount)) for name, amount in rows]
    name_width = max(len(name) for name, _ in texts)
    amount_width = max(len(amount) for _, amount in texts)
    return [f"{name.ljust(name_width)} {amount.rjust(amount_width)}" for name, amount in texts]


def entry_lines(entry):
    lines = [f"entry {entry.number} {date_text(entry.date)} {entry.text}"
             + (" (cancelled)" if entry.cancelled else "")]
    width = max(len(line.account.path) for line in entry.lines)
    lines += [f"{line.account.path.ljust(width)} {column(line.amount)}"
              + (" *" if line.settled else "") for line in entry.lines]
    return lines


def balance_lines(ledger, date):
    sums = ledger.own_sums(last=date)
    rows = []

    def add_rows(account, depth):
        """Add the rows of an account and those below it. Return its sum, and
        whether it was needed at all."""
        position = len(rows)
        total = sums[account]
        needed = total != 0
        for name in sorted(account.children):
            child_total, child_needed = add_rows(account.children[name], depth + 1)
            total += child_total
            needed = needed or child_needed
        if needed:
            rows.insert(position, ("  " * depth + account.name, total))
        return total, needed

    for root in ledger.roots.values():
        add_rows(root, 0)
    return aligned(rows) if rows else ["nothing to show"]


def trial_lines(ledger, date):
    sums = [(account.path, amount) for account, amount in ledger.own_sums(last=date).items()
            if amount]
    if not sums:
        return ["nothing to show"]
    width = max(len("total"), *(len(path) for path, _ in sums))
    lines = [f"{path.ljust(width)} " + (column(amount) if amount > 0
                                        else " " * 12 + column(-amount))
             for path, amount in sums]
    positive = sum(amount for _, amount in sums if amount > 0)
    negative = sum(-amount for _, amount in sums if amount < 0)
    lines.append(f"{'total'.ljust(width)} {column(positive)} {column(negative)}")
    return lines


def register_lines(ledger, account, first, last):
    lines = ledger.lines(last=last, within=account)
    held = sum(line.amount for entry, line in lines if entry.date < first)
    result = [f"before {money(held)}"]
    for entry, line in lines:
        if entry.date >= first:
            held += line.amount
            result.append(f"{date_text(entry.date)} {column(line.amount)} {column(held)} {entry}")
    return result


def result_lines(ledger, first, last):
    sums = ledger.own_sums(first, last)
    rows = []
    totals = {}
    for name, sign in (("income", -1), ("costs", 1)):
        own = [(account.path, sign * sums[account]) for account in ledger.roots[name].tree()
               if sums[account]]
        totals[name] = sum(amount for _, amount in own)
        rows += own
        rows.append((f"sum of {name}", totals[name]))
    rows.append(("result", totals["income"] - totals["costs"]))
    return aligned(rows)


def month_lines(ledger, account):
    changes = {}
    for entry, line in ledger.lines(within=account):
        month = entry.date[0]
        changes[month] = changes.get(month, 0) + line.amount
    if not changes:
        return ["no lines"]
    most = max(map(abs, changes.values()))
    held = 0
    result = []
    for month, change in changes.items():
        held += change
        length = -(-BAR_LENGTH * abs(change) // most) if change else 0
        bar = ("+" if change > 0 else "-") * length
        result.append(f"{month:02} {column(change)} {column(held)} {bar}".rstrip())
    return result


def compare_lines(ledger, first, last):
    result = []
    for account in ledger.accounts():
        if account.budget is None:
            continue
        lines = ledger.lines((first, 1), (last, 31), within=account)
        used = sum(line.amount for _, line in lines)
        if account.root.name == "income":
            used = -used
        planned = account.budget * (last - first + 1)
        share = abs(used) * 100 // planned
        if used < 0:
            share = -share
        result.append(f"{account.path}: {money(used)} of {money(planned)}, {share}%, "
                      f"{money(planned - used)} left")
    return result or ["no budgets"]


# ---------------------------------------------------------------------------
# Fields of commands. A field type takes the text of a field, and returns its
# value or raises ValueError.

NAME = "[a-z][a-z0-9]{0,11}"


def pattern_field(pattern):
    def convert(text):
        if not re.fullmatch(pattern, text):
            raise ValueError(text)
        return text
    return convert


def number_field(low, high):
    def convert(text):
        if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return convert


def date_field(text):
    match = re.fullmatch("([0-9]{2})-([0-9]{2})", text)
    if not match:
        raise ValueError(text)
    month, day = int(match[1]), int(match[2])
    if not (1 <= month <= 12 and 1 <= day <= 31):
        raise ValueError(text)
    return month, day


def amount_field(text):
    match = re.fullmatch(r"(-?)([0-9]+)(?:\.([0-9]{2}))?", text)
    if not match:
        raise ValueError(text)
    amount = int(match[2]) * 100 + int(match[3] or 0)
    if not 0 < amount <= LARGEST_AMOUNT:
        raise ValueError(text)
    return -amount if match[1] else amount


def positive_field(text):
    amount = amount_field(text)
    if amount < 0:
        raise ValueError(text)
    return amount


def word_field(text):
    return text


name_field = pattern_field(NAME)
account_field = pattern_field(f"(?:{'|'.join(ROOTS)})(?::{NAME}){{0,4}}")
month_field = number_field(1, 12)
entry_field = number_field(1, 99999)

# The kinds of the command find, with the types of their fields
FIND_KINDS = {
    "word": word_field,
    "account": account_field,
    "from": date_field,
    "to": date_field,
    "over": amount_field,
}


def kind_field(text):
    if text not in FIND_KINDS:
        raise ValueError(text)
    return text


def convert_fields(types, fields):
    """Convert the fields; the numbers of fields and types are the same."""
    values = []
    for convert, text in zip(types, fields):
        try:
            values.append(convert(text))
        except ValueError:
            raise CommandError(f"bad field {text}") from None
    return values


def check_count(correct):
    if not correct:
        raise CommandError("wrong number of fields")


# ---------------------------------------------------------------------------
# Commands

class Interpreter:
    def __init__(self, text):
        lines = ((number, line.split()) for number, line in enumerate(text.split("\n"), 1))
        self.lines = deque((number, fields) for number, fields in lines
                           if fields and not fields[0].startswith("#"))
        self.output = []
        self.ledger = Ledger()

    def run(self):
        while self.lines:
            number, fields = self.lines.popleft()
            try:
                self.command(*fields)
            except CommandError as error:
                self.report(error, number)
        return self.output

    def report(self, error, number):
        self.output.append(f"line {error.line or number}: {error.message}")

    def command(self, word, *fields):
        if word in self.SPECIAL_COMMANDS:
            self.SPECIAL_COMMANDS[word](self, fields)
            return
        if word not in self.COMMANDS:
            raise CommandError(f"unknown command {word}")
        types, action = self.COMMANDS[word]
        check_count(len(fields) == len(types))
        values = convert_fields(types, fields)
        # Two dates or months are always the last fields
        if types[-2:] in ([date_field] * 2, [month_field] * 2) and values[-1] < values[-2]:
            raise CommandError(f"bad field {fields[-1]}")
        action(self, *values)

    # Commands with a changing number of fields

    def entry(self, fields):
        block, complete = self.read_block()
        check_count(len(fields) >= 2)
        date, *words = convert_fields([date_field] + [word_field] * (len(fields) - 1), fields)
        if not complete:
            raise CommandError("entry without end")
        self.ledger.check_month(date[0])
        lines = self.entry_lines(block)
        if lines is not None:
            self.print_entry(self.ledger.add_entry(date, " ".join(words), lines))

    def read_block(self):
        """Take the lines of a block; the second result tells if it has an end."""
        block = []
        while self.lines:
            number, fields = self.lines.popleft()
            if fields == ["end"]:
                return block, True
            block.append((number, fields))
        return block, False

    def entry_lines(self, block):
        """The lines of an entry as pairs (account, amount). If some of them
        have errors, print these and return None."""
        lines = []
        errors = []
        open_line = None  # the index of the line without an amount
        for number, fields in block:
            try:
                account, amount = self.entry_line(fields)
                if amount is None:
                    if open_line is not None:
                        raise CommandError("second line without amount")
                    open_line = len(lines)
                lines.append((account, amount))
            except CommandError as error:
                errors.append((error, number))
        if errors:
            for error, number in errors:
                self.report(error, number)
            return None
        if len(lines) < 2:
            raise CommandError("entry needs two lines")
        total = sum(amount for _, amount in lines if amount is not None)
        if open_line is None:
            if total:
                raise CommandError(f"entry is off by {money(total)}")
        else:
            account = lines[open_line][0]
            if total == 0:
                raise CommandError(f"nothing is left for {account.path}")
            lines[open_line] = account, -total
        return lines

    def entry_line(self, fields):
        check_count(len(fields) <= 2)
        path, *amounts = convert_fields([account_field, amount_field], fields)
        account, = self.ledger.open_accounts([path])
        return account, amounts[0] if amounts else None

    def move(self, fields):
        check_count(len(fields) >= 5)
        types = [date_field, account_field, account_field, amount_field]
        date, source, target, amount = convert_fields(types, fields[:4])
        self.print_entry(self.ledger.move(date, source, target, amount, " ".join(fields[4:])))

    def share(self, fields):
        check_count("=" in fields)
        end = fields.index("=")
        check_count(end >= 5 and end % 2 == 1 and len(fields) > end + 1)
        types = [date_field, account_field, positive_field]
        types += [account_field, number_field(1, 1000)] * ((end - 3) // 2)
        date, source, amount, *pairs = convert_fields(types, fields[:end])
        self.print_entry(self.ledger.share(date, source, amount, pairs[::2], pairs[1::2],
                                           " ".join(fields[end + 1:])))

    def find(self, fields):
        check_count(fields and len(fields) % 2 == 0)
        pairs = []
        for kind, text in zip(fields[::2], fields[1::2]):
            convert_fields([kind_field], [kind])
            pairs.append((kind, *convert_fields([FIND_KINDS[kind]], [text])))
        pairs = [(kind, self.ledger.account(value) if kind == "account" else value)
                 for kind, value in pairs]
        found = [entry for entry in self.ledger.valid_entries()
                 if all(self.matches(entry, kind, value) for kind, value in pairs)]
        self.output += [f"{date_text(entry.date)} {column(entry.size)} {entry}" for entry in found]
        self.output.append(f"{len(found)} entries")

    @staticmethod
    def matches(entry, kind, value):
        if kind == "word":
            return value.lower() in entry.text.lower().split()
        if kind == "account":
            return any(line.account.is_in(value) for line in entry.lines)
        if kind == "from":
            return entry.date >= value
        if kind == "to":
            return entry.date <= value
        return entry.size > value

    # Other commands that change something

    def print_entry(self, number):
        self.output.append(f"entry {number}")

    def open(self, path):
        self.ledger.open(path)

    def shut(self, path):
        self.ledger.shut(path)

    def rename(self, path, name):
        self.ledger.rename(path, name)

    def repeat(self, number, times):
        numbers = self.ledger.repeat(number, times)
        if len(numbers) == 1:
            self.print_entry(numbers[0])
        else:
            self.output.append(f"entries {numbers[0]} to {numbers[-1]}")

    def cancel(self, number):
        self.ledger.cancel(number)

    def close(self, month):
        self.output.append(f"{self.ledger.close(month)} entries closed")

    def settle(self, path, date, amount):
        count, left = self.ledger.settle(path, date, amount)
        self.output.append(f"{count} lines settled, {len(left)} open")
        self.output += [f"{date_text(entry.date)} {column(line.amount)} {entry}"
                        for entry, line in left]

    def budget(self, path, amount):
        self.ledger.plan(path, amount)

    # Reports

    def show(self, number):
        self.output += entry_lines(self.ledger.entry(number))

    def balance(self, date):
        self.output += balance_lines(self.ledger, date)

    def trial(self, date):
        self.output += trial_lines(self.ledger, date)

    def register(self, path, first, last):
        self.output += register_lines(self.ledger, self.ledger.account(path), first, last)

    def result(self, first, last):
        self.output += result_lines(self.ledger, first, last)

    def months(self, path):
        self.output += month_lines(self.ledger, self.ledger.account(path))

    def compare(self, first, last):
        self.output += compare_lines(self.ledger, first, last)

    # Commands that check the number of their fields themselves
    SPECIAL_COMMANDS = {
        "entry": entry,
        "move": move,
        "share": share,
        "find": find,
    }

    # For all others the types of their fields, and what does it
    COMMANDS = {
        "open": ([account_field], open),
        "shut": ([account_field], shut),
        "rename": ([account_field, name_field], rename),
        "repeat": ([entry_field, number_field(1, 11)], repeat),
        "cancel": ([entry_field], cancel),
        "close": ([month_field], close),
        "settle": ([account_field, date_field, amount_field], settle),
        "show": ([entry_field], show),
        "balance": ([date_field], balance),
        "trial": ([date_field], trial),
        "register": ([account_field, date_field, date_field], register),
        "result": ([date_field, date_field], result),
        "months": ([account_field], months),
        "budget": ([account_field, positive_field], budget),
        "compare": ([month_field, month_field], compare),
    }


def main():
    for line in Interpreter(sys.stdin.read()).run():
        print(line)


if __name__ == "__main__":
    main()
