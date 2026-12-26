"""Keep the books of a club for one year.

The file has four parts: accounts, entries and the books that hold them; the
fields of the commands; the commands that change the books; and the reports.
Amounts are whole hundredths everywhere, dates are pairs (month, day).
"""

import re
import sys
from bisect import insort
from dataclasses import dataclass, field

ROOTS = ("assets", "debts", "equity", "income", "costs")
MAX_AMOUNT = 999999999
MAX_OPEN_LINES = 16
BAR_LENGTH = 30
YEAR_START, YEAR_END = (1, 1), (12, 31)


class CommandError(Exception):
    """An error on the line of a command."""


# ------------------------------------------------------- accounts and entries

class Account:
    """A node in the tree of accounts."""

    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent
        self.children = {}
        self.shut = False
        self.budget = None      # the plan for one month
        if parent:
            parent.children[name] = self

    @property
    def path(self):
        return f"{self.parent.path}:{self.name}" if self.parent else self.name

    @property
    def root(self):
        return self.parent.root if self.parent else self

    @property
    def depth(self):
        return self.parent.depth + 1 if self.parent else 0

    def tree(self):
        """Yield the account and all accounts below it, in their order."""
        yield self
        for _, child in sorted(self.children.items()):
            yield from child.tree()

    def rename(self, name):
        del self.parent.children[self.name]
        self.name = name
        self.parent.children[name] = self


@dataclass(eq=False)
class EntryLine:
    account: Account
    amount: int
    settled: bool = False


@dataclass(eq=False)
class Entry:
    number: int
    date: tuple
    text: str
    lines: list = field(default_factory=list)
    cancelled: bool = False

    @property
    def order(self):
        return self.date, self.number

    @property
    def size(self):
        return sum(line.amount for line in self.lines if line.amount > 0)


class Books:
    """All accounts and entries, and the months that are closed."""

    def __init__(self):
        self.roots = {name: Account(name) for name in ROOTS}
        self.entries = []           # by number, also the cancelled ones
        self.valid_entries = []     # by date and number, without them
        self.closed_months = 0      # the months up to this one are closed

    def accounts(self):
        for root in self.roots.values():
            yield from root.tree()

    def find_account(self, path):
        """Return the account with a path, or None."""
        first, *names = path.split(":")
        account = self.roots[first]
        for name in names:
            account = account.children.get(name)
            if account is None:
                return None
        return account

    def add_entry(self, date, text, lines):
        """Make an entry from pairs (account, amount) and return its number."""
        entry = Entry(len(self.entries) + 1, date, text,
                      [EntryLine(account, amount) for account, amount in lines])
        self.entries.append(entry)
        insort(self.valid_entries, entry, key=lambda entry: entry.order)
        return entry.number

    def cancel(self, entry):
        entry.cancelled = True
        self.valid_entries.remove(entry)

    def entries_between(self, first, last):
        return [entry for entry in self.valid_entries if first <= entry.date <= last]

    def lines_between(self, first, last, accounts):
        """Return pairs (entry, line) for the lines of some accounts."""
        accounts = set(accounts)
        return [(entry, line) for entry in self.entries_between(first, last)
                for line in entry.lines if line.account in accounts]

    def own_sums(self, first, last):
        """Map the accounts to the sums of their own lines, leaving out 0."""
        sums = {}
        for entry in self.entries_between(first, last):
            for line in entry.lines:
                sums[line.account] = sums.get(line.account, 0) + line.amount
        return {account: total for account, total in sums.items() if total}


def total_of(pairs):
    return sum(line.amount for _, line in pairs)


def divide(amount, weights):
    """Divide an amount by weights into whole hundredths."""
    whole = sum(weights)
    shares = [amount * weight // whole for weight in weights]
    lost = [amount * weight % whole for weight in weights]
    most_lost = sorted(range(len(weights)), key=lambda index: -lost[index])
    for index in most_lost[:amount - sum(shares)]:
        shares[index] += 1
    return shares


def choose_lines(amounts, target):
    """Choose as many amounts as possible that have the sum `target`.

    Among several ways, the earliest amounts are preferred. Returns the
    indexes, or None if there is no way.
    """
    # best[i] maps every sum that the amounts from i on can have to the
    # greatest number of amounts for it.
    best = [{0: 0}]
    for amount in reversed(amounts):
        behind = best[-1]
        here = dict(behind)
        for total, count in behind.items():
            if here.get(total + amount, 0) < count + 1:
                here[total + amount] = count + 1
        best.append(here)
    best.reverse()
    if target not in best[0]:
        return None
    chosen = []
    for index, amount in enumerate(amounts):
        count_behind = best[index + 1].get(target - amount)
        if count_behind is not None and count_behind + 1 == best[index][target]:
            chosen.append(index)
            target -= amount
    return chosen


# --------------------------------------------------------------------- output

def money(amount):
    sign = "-" if amount < 0 else ""
    return f"{sign}{abs(amount) // 100}.{abs(amount) % 100:02d}"


def money_column(amount):
    return money(amount).rjust(11)


def date_text(date):
    return f"{date[0]:02d}-{date[1]:02d}"


def aligned(rows):
    """Lines with names on the left and amounts on the right."""
    names = max(len(name) for name, _ in rows)
    amounts = max(len(money(amount)) for _, amount in rows)
    return [f"{name:<{names}} {money(amount):>{amounts}}" for name, amount in rows]


# ----------------------------------------------------------- fields of commands

NAME = r"[a-z][a-z0-9]{0,11}"
ACCOUNT = rf"(?:{'|'.join(ROOTS)})(?::{NAME}){{0,4}}"


def bad_field(text):
    return CommandError(f"bad field {text}")


def matching(pattern):
    """Return a parser for texts that are kept as they are."""
    def parse(text):
        if not re.fullmatch(pattern, text):
            raise bad_field(text)
        return text
    return parse


account_path = matching(ACCOUNT)
account_name = matching(NAME)
any_word = matching(r".*")


def number(low, high):
    """Return a parser for numbers from low to high."""
    def parse(text):
        if not re.fullmatch(r"[0-9]+", text) or not low <= int(text) <= high:
            raise bad_field(text)
        return int(text)
    return parse


month = number(1, 12)
entry_number = number(1, 99999)
weight = number(1, 1000)


def date(text):
    match = re.fullmatch(r"([0-9]{2})-([0-9]{2})", text)
    if match:
        value = int(match[1]), int(match[2])
        if 1 <= value[0] <= 12 and 1 <= value[1] <= 31:
            return value
    raise bad_field(text)


def amount(text):
    match = re.fullmatch(r"(-?)([0-9]+)(?:\.([0-9]{2}))?", text)
    if match:
        value = int(match[2]) * 100 + int(match[3] or 0)
        if 0 < value <= MAX_AMOUNT:
            return -value if match[1] else value
    raise bad_field(text)


def positive_amount(text):
    if text.startswith("-"):
        raise bad_field(text)
    return amount(text)


FIND_KINDS = {"word": any_word, "account": account_path, "from": date,
              "to": date, "over": amount}


def find_kind(text):
    if text not in FIND_KINDS:
        raise bad_field(text)
    return text


# The forms of the fields. In a period, the second field must not be before
# the first one. After an open form, one or more words of text follow.
FORMS = {
    "open": [account_path],
    "shut": [account_path],
    "rename": [account_path, account_name],
    "entry": [date],
    "move": [date, account_path, account_path, amount],
    "repeat": [entry_number, number(1, 11)],
    "cancel": [entry_number],
    "close": [month],
    "settle": [account_path, date, amount],
    "show": [entry_number],
    "balance": [date],
    "trial": [date],
    "register": [account_path, date, date],
    "result": [date, date],
    "months": [account_path],
    "budget": [account_path, positive_amount],
    "compare": [month, month],
}
WITH_TEXT = {"entry", "move"}
WITH_PERIOD = {"register", "result", "compare"}


def wrong_number():
    return CommandError("wrong number of fields")


def parse_all(parsers, fields):
    return [parse(text) for parse, text in zip(parsers, fields)]


def parse_fields(word, fields):
    """Return the values of the fields of a command, a text as the last one."""
    if word == "share":
        return parse_share(fields)
    if word == "find":
        return parse_find(fields)
    parsers = FORMS[word]
    if word in WITH_TEXT:
        if len(fields) <= len(parsers):
            raise wrong_number()
        return [*parse_all(parsers, fields), " ".join(fields[len(parsers):])]
    if len(fields) != len(parsers):
        raise wrong_number()
    values = parse_all(parsers, fields)
    if word in WITH_PERIOD and values[-1] < values[-2]:
        raise bad_field(fields[-1])
    return values


def parse_share(fields):
    """Return date, account, amount, the paths, their weights and the text."""
    if "=" not in fields:
        raise wrong_number()
    end = fields.index("=")
    if end < 5 or end % 2 == 0 or end == len(fields) - 1:
        raise wrong_number()
    pairs = (end - 3) // 2
    parsers = [date, account_path, positive_amount] + [account_path, weight] * pairs
    day, source, whole, *shares = parse_all(parsers, fields)
    return [day, source, whole, shares[::2], shares[1::2], " ".join(fields[end + 1:])]


def parse_find(fields):
    """Return the pairs (kind, value)."""
    if not fields or len(fields) % 2:
        raise wrong_number()
    return [[(find_kind(kind), FIND_KINDS[kind](text))
             for kind, text in zip(fields[::2], fields[1::2])]]


# --------------------------------------------------------------------- commands

class Session:
    """Reads the commands, changes the books and collects the output.

    The method do_WORD carries out the command WORD.
    """

    def __init__(self, text):
        self.lines = [(line_number, line.split())
                      for line_number, line in enumerate(text.split("\n"), 1)
                      if line.strip(" ") and not line.lstrip(" ").startswith("#")]
        self.next_line = 0
        self.output = []
        self.books = Books()

    def print(self, line):
        self.output.append(line)

    def error(self, line_number, message):
        self.print(f"line {line_number}: {message}")

    def run(self):
        while self.next_line < len(self.lines):
            line_number, (word, *fields) = self.lines[self.next_line]
            self.next_line += 1
            try:
                self.command(word, fields)
            except CommandError as error:
                self.error(line_number, error)

    def command(self, word, fields):
        if word not in FORMS and word not in ("share", "find"):
            raise CommandError(f"unknown command {word}")
        if word == "entry":
            block = self.read_block()
            values = parse_fields(word, fields)
            if block is None:
                raise CommandError("entry without end")
            self.do_entry(*values, block)
        else:
            getattr(self, f"do_{word}")(*parse_fields(word, fields))

    def read_block(self):
        """Return the lines up to "end", or None if it is missing."""
        start = self.next_line
        for index in range(start, len(self.lines)):
            if self.lines[index][1] == ["end"]:
                self.next_line = index + 1
                return self.lines[start:index]
        self.next_line = len(self.lines)
        return None

    # Common checks

    def find_accounts(self, *paths):
        accounts = [self.books.find_account(path) for path in paths]
        for path, account in zip(paths, accounts):
            if account is None:
                raise CommandError(f"no account {path}")
        return accounts

    def find_usable_accounts(self, *paths):
        accounts = self.find_accounts(*paths)
        self.check_not_shut(accounts)
        return accounts

    @staticmethod
    def check_not_shut(accounts):
        for account in accounts:
            if account.shut:
                raise CommandError(f"account {account.path} is shut")

    def check_month(self, month):
        if month <= self.books.closed_months:
            raise CommandError(f"month {month} is closed")

    def find_entry(self, number):
        if number > len(self.books.entries):
            raise CommandError(f"no entry {number}")
        return self.books.entries[number - 1]

    def find_changeable_entry(self, number):
        entry = self.find_entry(number)
        if entry.cancelled:
            raise CommandError(f"entry {number} is cancelled")
        self.check_not_shut(line.account for line in entry.lines)
        return entry

    # Accounts

    def do_open(self, path):
        account = self.books.find_account(path)
        if account and not account.shut:
            raise CommandError(f"account {path} is there already")
        # The accounts with a single name are never shut, so there is a parent.
        parent_path, _, name = path.rpartition(":")
        [parent] = self.find_usable_accounts(parent_path)
        if account:
            account.shut = False
        else:
            Account(name, parent)

    def do_shut(self, path):
        [account] = self.find_usable_accounts(path)
        if account.parent is None:
            raise CommandError(f"account {path} must stay")
        for other in account.tree():
            if other is not account and not other.shut:
                raise CommandError(f"account {other.path} is open")
        held = total_of(self.books.lines_between(YEAR_START, YEAR_END, [account]))
        if held:
            raise CommandError(f"account {path} holds {money(held)}")
        account.shut = True

    def do_rename(self, path, name):
        [account] = self.find_accounts(path)
        if account.parent is None:
            raise CommandError(f"account {path} must stay")
        if name in account.parent.children:
            raise CommandError(f"account {account.parent.path}:{name} is there already")
        account.rename(name)

    # Entries

    def do_entry(self, date, text, block):
        self.check_month(date[0])
        lines = self.read_entry_lines(block)
        if lines is None:
            return
        if len(lines) < 2:
            raise CommandError("entry needs two lines")
        rest = -sum(amount for _, amount in lines if amount is not None)
        open_account = next((account for account, amount in lines if amount is None),
                            None)
        if open_account is None and rest:
            raise CommandError(f"entry is off by {money(-rest)}")
        if open_account and not rest:
            raise CommandError(f"nothing is left for {open_account.path}")
        self.make_entry(date, text, [(account, rest if amount is None else amount)
                                     for account, amount in lines])

    def read_entry_lines(self, block):
        """Return pairs (account, amount or None), or None after errors."""
        lines = []
        failed = False
        open_line_seen = False
        for line_number, fields in block:
            try:
                account, value = self.read_entry_line(fields)
                if value is None:
                    if open_line_seen:
                        raise CommandError("second line without amount")
                    open_line_seen = True
                lines.append((account, value))
            except CommandError as error:
                self.error(line_number, error)
                failed = True
        return None if failed else lines

    def read_entry_line(self, fields):
        if len(fields) > 2:
            raise wrong_number()
        path, value, *_ = *parse_all([account_path, amount], fields), None
        [account] = self.find_usable_accounts(path)
        return account, value

    def make_entry(self, date, text, lines):
        self.print(f"entry {self.books.add_entry(date, text, lines)}")

    def do_move(self, date, source_path, target_path, amount, text):
        source, target = self.find_usable_accounts(source_path, target_path)
        self.check_month(date[0])
        if source is target:
            raise CommandError("accounts are the same")
        self.make_entry(date, text, [(source, -amount), (target, amount)])

    def do_share(self, date, source_path, amount, paths, weights, text):
        source, *targets = self.find_usable_accounts(source_path, *paths)
        self.check_month(date[0])
        shares = zip(targets, divide(amount, weights))
        self.make_entry(date, text, [(source, -amount),
                                     *((target, share) for target, share in shares
                                       if share)])

    def do_repeat(self, number, times):
        entry = self.find_changeable_entry(number)
        month, day = entry.date
        if month + times > 12:
            raise CommandError(f"only {12 - month} months are left")
        months = range(month + 1, month + times + 1)
        for later in months:
            self.check_month(later)
        lines = [(line.account, line.amount) for line in entry.lines]
        numbers = [self.books.add_entry((later, day), entry.text, lines)
                   for later in months]
        if times == 1:
            self.print(f"entry {numbers[0]}")
        else:
            self.print(f"entries {numbers[0]} to {numbers[-1]}")

    def do_cancel(self, number):
        entry = self.find_changeable_entry(number)
        self.check_month(entry.date[0])
        if any(line.settled for line in entry.lines):
            raise CommandError(f"entry {number} is settled")
        self.books.cancel(entry)

    def do_close(self, month):
        self.check_month(month)
        entries = self.books.entries_between((self.books.closed_months + 1, 1),
                                             (month, 31))
        self.books.closed_months = month
        self.print(f"{len(entries)} entries closed")

    def do_settle(self, path, date, amount):
        [account] = self.find_accounts(path)
        lines = self.books.lines_between(YEAR_START, YEAR_END, [account])
        settled = sum(line.amount for _, line in lines if line.settled)
        open_lines = [(entry, line) for entry, line in lines
                      if not line.settled and entry.date <= date]
        if len(open_lines) > MAX_OPEN_LINES:
            raise CommandError(f"more than {MAX_OPEN_LINES} open lines")
        chosen = choose_lines([line.amount for _, line in open_lines],
                              amount - settled)
        if chosen is None:
            raise CommandError("cannot be settled")
        for index in chosen:
            open_lines[index][1].settled = True
        self.print(f"{len(chosen)} lines settled, "
                   f"{len(open_lines) - len(chosen)} open")
        for entry, line in open_lines:
            if not line.settled:
                self.print(f"{date_text(entry.date)} {money_column(line.amount)} "
                           f"{entry.number} {entry.text}")

    # Looking at entries

    def do_show(self, number):
        entry = self.find_entry(number)
        cancelled = " (cancelled)" if entry.cancelled else ""
        self.print(f"entry {number} {date_text(entry.date)} {entry.text}{cancelled}")
        width = max(len(line.account.path) for line in entry.lines)
        for line in entry.lines:
            settled = " *" if line.settled else ""
            self.print(f"{line.account.path:<{width}} "
                       f"{money_column(line.amount)}{settled}")

    def do_find(self, pairs):
        conditions = [self.condition(kind, value) for kind, value in pairs]
        found = [entry for entry in self.books.valid_entries
                 if all(condition(entry) for condition in conditions)]
        for entry in found:
            self.print(f"{date_text(entry.date)} {money_column(entry.size)} "
                       f"{entry.number} {entry.text}")
        self.print(f"{len(found)} entries")

    def condition(self, kind, value):
        """Return the function that tests an entry for a pair of find."""
        if kind == "word":
            return lambda entry: value.lower() in entry.text.lower().split()
        if kind == "account":
            [account] = self.find_accounts(value)
            accounts = set(account.tree())
            return lambda entry: any(line.account in accounts for line in entry.lines)
        if kind == "from":
            return lambda entry: entry.date >= value
        if kind == "to":
            return lambda entry: entry.date <= value
        return lambda entry: entry.size > value

    # Reports

    def do_balance(self, date):
        sums = self.books.own_sums(YEAR_START, date)
        rows = []
        for account in self.books.accounts():
            parts = [sums[part] for part in account.tree() if part in sums]
            if parts:
                rows.append(("  " * account.depth + account.name, sum(parts)))
        self.output.extend(aligned(rows) if rows else ["nothing to show"])

    def do_trial(self, date):
        sums = self.books.own_sums(YEAR_START, date)
        if not sums:
            self.print("nothing to show")
            return
        rows = [(account.path, sums[account]) for account in self.books.accounts()
                if account in sums]
        width = max(len(name) for name, _ in [*rows, ("total", 0)])
        for name, total in rows:
            gap = " " * 12 if total < 0 else ""
            self.print(f"{name:<{width}} {gap}{money_column(abs(total))}")
        positive = sum(total for _, total in rows if total > 0)
        negative = sum(-total for _, total in rows if total < 0)
        self.print(f"{'total':<{width}} {money_column(positive)} "
                   f"{money_column(negative)}")

    def do_register(self, path, first, last):
        [account] = self.find_accounts(path)
        lines = self.books.lines_between(YEAR_START, last, account.tree())
        held = total_of((entry, line) for entry, line in lines if entry.date < first)
        self.print(f"before {money(held)}")
        for entry, line in lines:
            if entry.date >= first:
                held += line.amount
                self.print(f"{date_text(entry.date)} {money_column(line.amount)} "
                           f"{money_column(held)} {entry.number} {entry.text}")

    def do_result(self, first, last):
        sums = self.books.own_sums(first, last)
        rows = []
        totals = []
        for root, sign in (("income", -1), ("costs", 1)):
            part = [(account.path, sign * sums[account])
                    for account in self.books.roots[root].tree() if account in sums]
            totals.append(sum(total for _, total in part))
            rows += [*part, (f"sum of {root}", totals[-1])]
        rows.append(("result", totals[0] - totals[1]))
        self.output.extend(aligned(rows))

    def do_months(self, path):
        [account] = self.find_accounts(path)
        changes = {}
        for entry, line in self.books.lines_between(YEAR_START, YEAR_END,
                                                    account.tree()):
            month = entry.date[0]
            changes[month] = changes.get(month, 0) + line.amount
        if not changes:
            self.print("no lines")
            return
        most = max(map(abs, changes.values())) or 1
        held = 0
        for month, change in changes.items():
            held += change
            length = (BAR_LENGTH * abs(change) + most - 1) // most
            bar = ("+" if change > 0 else "-") * length
            self.print(f"{month:02d} {money_column(change)} {money_column(held)} "
                       f"{bar}".rstrip())

    # Budgets

    def do_budget(self, path, amount):
        [account] = self.find_accounts(path)
        if account.root.name not in ("income", "costs"):
            raise CommandError(f"no budget for {path}")
        account.budget = amount

    def do_compare(self, first, last):
        accounts = [account for account in self.books.accounts()
                    if account.budget is not None]
        if not accounts:
            self.print("no budgets")
        sums = self.books.own_sums((first, 1), (last, 31))
        for account in accounts:
            used = sum(sums.get(part, 0) for part in account.tree())
            if account.root.name == "income":
                used = -used
            planned = account.budget * (last - first + 1)
            percent = abs(used) * 100 // planned
            if used < 0:
                percent = -percent
            self.print(f"{account.path}: {money(used)} of {money(planned)}, "
                       f"{percent}%, {money(planned - used)} left")


def main():
    session = Session(sys.stdin.read())
    session.run()
    for line in session.output:
        print(line)


if __name__ == "__main__":
    main()
