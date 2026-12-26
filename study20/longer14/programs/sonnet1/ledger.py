#!/usr/bin/env python3
"""Keep the books of a club for one year.

Reads commands from stdin and prints the results. The file is organised as:
amounts and accounts, the books (entries and the rules that change them),
reports, and the command interpreter. Amounts are integers in hundredths.
"""
import re
import sys
from itertools import combinations

FIRST_NAMES = ("assets", "debts", "equity", "income", "costs")
NAME_PATTERN = r"[a-z][a-z0-9]{0,11}"
MAX_AMOUNT = 999999999
MAX_OPEN_LINES = 16


class CommandError(Exception):
    pass


def money(amount):
    units, hundredths = divmod(abs(amount), 100)
    return f"{'-' if amount < 0 else ''}{units}.{hundredths:02d}"


def column(amount):
    """An amount in 11 characters."""
    return f"{money(amount):>11}"


def month_of(date):
    return int(date[:2])


# --- Accounts ----------------------------------------------------------------

class Account:
    """A node of the account tree. Renaming changes only the node, so lines
    and budgets, which refer to nodes, go with it."""

    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent
        self.children = {}
        self.shut = False
        self.budget = None      # amount for every month

    @property
    def path(self):
        return (self.parent.path if self.parent else ()) + (self.name,)

    @property
    def depth(self):
        return len(self.path) - 1

    @property
    def order(self):
        path = self.path
        return (FIRST_NAMES.index(path[0]),) + path[1:]

    def __str__(self):
        return ":".join(self.path)

    def walk(self):
        """This account and those below it, in the order of accounts."""
        yield self
        for name in sorted(self.children):
            yield from self.children[name].walk()

    def is_within(self, other):
        node = self
        while node is not None:
            if node is other:
                return True
            node = node.parent
        return False


# --- Entries -----------------------------------------------------------------

class Line:
    def __init__(self, account, amount):
        self.account = account
        self.amount = amount
        self.settled = False


class Entry:
    def __init__(self, number, date, text, lines):
        self.number = number
        self.date = date
        self.text = text
        self.lines = lines
        self.cancelled = False

    @property
    def order(self):
        return (self.date, self.number)

    @property
    def size(self):
        return sum(line.amount for line in self.lines if line.amount > 0)


class Books:
    def __init__(self):
        self.roots = {name: Account(name) for name in FIRST_NAMES}
        self.entries = []       # entry n is entries[n - 1]
        self.closed = 0         # months 1..closed are closed

    # --- Lookup and the common errors ---

    def find(self, path):
        node = self.roots.get(path[0])
        for name in path[1:]:
            if node is None:
                break
            node = node.children.get(name)
        return node

    def accounts(self):
        for name in FIRST_NAMES:
            yield from self.roots[name].walk()

    def existing(self, *paths):
        found = []
        for path in paths:
            account = self.find(path)
            if account is None:
                raise CommandError(f"no account {':'.join(path)}")
            found.append(account)
        return found

    @staticmethod
    def require_not_shut(accounts):
        for account in accounts:
            if account.shut:
                raise CommandError(f"account {account} is shut")

    def usable(self, *paths):
        accounts = self.existing(*paths)
        self.require_not_shut(accounts)
        return accounts

    def require_month_open(self, month):
        if month <= self.closed:
            raise CommandError(f"month {month} is closed")

    def entry(self, number):
        if number > len(self.entries):
            raise CommandError(f"no entry {number}")
        return self.entries[number - 1]

    def live_entry(self, number):
        entry = self.entry(number)
        if entry.cancelled:
            raise CommandError(f"entry {number} is cancelled")
        return entry

    def live_entries(self):
        """Entries that count, in the order of dates and numbers."""
        return sorted((e for e in self.entries if not e.cancelled),
                      key=lambda e: e.order)

    def lines_within(self, account):
        """(entry, line) for the account and all below it, in order."""
        return [(entry, line) for entry in self.live_entries()
                for line in entry.lines if line.account.is_within(account)]

    def own_sums(self, first="", last="99"):
        """Sum of the own lines of every account with lines in the time."""
        sums = {}
        for entry in self.live_entries():
            if first <= entry.date <= last:
                for line in entry.lines:
                    sums[line.account] = (sums.get(line.account, 0)
                                          + line.amount)
        return sums

    # --- Changes ---

    def add_entry(self, date, text, lines):
        entry = Entry(len(self.entries) + 1, date, text,
                      [Line(account, amount) for account, amount in lines])
        self.entries.append(entry)
        return entry

    def open(self, path):
        account = self.find(path)
        if account is not None and not account.shut:
            raise CommandError(f"account {account} is there already")
        if len(path) > 1:
            parent, = self.usable(path[:-1])
            if account is None:
                account = parent.children[path[-1]] = Account(path[-1], parent)
        account.shut = False

    def shut(self, path):
        account, = self.usable(path)
        if account.parent is None:
            raise CommandError(f"account {account} must stay")
        for below in account.walk():
            if below is not account and not below.shut:
                raise CommandError(f"account {below} is open")
        held = self.own_sums().get(account, 0)
        if held:
            raise CommandError(f"account {account} holds {money(held)}")
        account.shut = True

    def rename(self, path, name):
        account, = self.existing(path)
        parent = account.parent
        if parent is None:
            raise CommandError(f"account {account} must stay")
        if name in parent.children:
            raise CommandError(
                f"account {parent.children[name]} is there already")
        del parent.children[account.name]
        account.name = name
        parent.children[name] = account

    def move(self, date, source, target, amount, text):
        first, second = self.usable(source, target)
        self.require_month_open(month_of(date))
        if first is second:
            raise CommandError("accounts are the same")
        return self.add_entry(date, text,
                              [(first, -amount), (second, amount)])

    def share(self, date, source, amount, pairs, text):
        accounts = self.usable(source, *(path for path, _ in pairs))
        self.require_month_open(month_of(date))
        weights = [weight for _, weight in pairs]
        total = sum(weights)
        shares = [amount * weight // total for weight in weights]
        # The left over hundredths go to those which lost most by rounding.
        by_loss = sorted(range(len(pairs)),
                         key=lambda i: (-(amount * weights[i] % total), i))
        for i in by_loss[:amount - sum(shares)]:
            shares[i] += 1
        lines = [(accounts[0], -amount)]
        lines += [(account, part)
                  for account, part in zip(accounts[1:], shares) if part]
        return self.add_entry(date, text, lines)

    def repeat(self, number, times):
        entry = self.live_entry(number)
        self.require_not_shut(line.account for line in entry.lines)
        month = month_of(entry.date)
        if month + times > 12:
            raise CommandError(f"only {12 - month} months are left")
        months = range(month + 1, month + times + 1)
        for later in months:
            self.require_month_open(later)
        return [self.add_entry(f"{later:02d}{entry.date[2:]}", entry.text,
                               [(line.account, line.amount)
                                for line in entry.lines])
                for later in months]

    def cancel(self, number):
        entry = self.live_entry(number)
        self.require_not_shut(line.account for line in entry.lines)
        self.require_month_open(month_of(entry.date))
        if any(line.settled for line in entry.lines):
            raise CommandError(f"entry {number} is settled")
        entry.cancelled = True

    def close(self, month):
        """Close the months up to this one; return the number of entries."""
        self.require_month_open(month)
        count = sum(1 for entry in self.live_entries()
                    if self.closed < month_of(entry.date) <= month)
        self.closed = month
        return count

    def settle(self, path, date, amount):
        """Return (number of lines settled, [(entry, line)] left open)."""
        account, = self.existing(path)
        own = [(entry, line) for entry in self.live_entries()
               for line in entry.lines if line.account is account]
        open_lines = [(entry, line) for entry, line in own
                      if not line.settled and entry.date <= date]
        if len(open_lines) > MAX_OPEN_LINES:
            raise CommandError(f"more than {MAX_OPEN_LINES} open lines")
        wanted = amount - sum(line.amount for _, line in own if line.settled)
        # Larger choices come first, and combinations() gives those of one
        # size in the order in which earlier lines are preferred.
        for size in range(len(open_lines), -1, -1):
            for chosen in combinations(range(len(open_lines)), size):
                if sum(open_lines[i][1].amount for i in chosen) == wanted:
                    for i in chosen:
                        open_lines[i][1].settled = True
                    left = [pair for i, pair in enumerate(open_lines)
                            if i not in chosen]
                    return size, left
        raise CommandError("cannot be settled")


# --- Reports -----------------------------------------------------------------

def aligned(rows):
    """Lines of (label, amount): labels filled up, amounts right-aligned."""
    texts = [(label, money(amount)) for label, amount in rows]
    left = max(len(label) for label, _ in texts)
    right = max(len(amount) for _, amount in texts)
    return [f"{label:<{left}} {amount:>{right}}" for label, amount in texts]


def show_entry(entry):
    mark = " (cancelled)" if entry.cancelled else ""
    result = [f"entry {entry.number} {entry.date} {entry.text}{mark}"]
    width = max(len(str(line.account)) for line in entry.lines)
    for line in entry.lines:
        star = " *" if line.settled else ""
        result.append(f"{str(line.account):<{width}} "
                      f"{column(line.amount)}{star}")
    return result


def balance(books, date):
    sums = books.own_sums(last=date)
    totals, shown = {}, set()
    for account, amount in sums.items():
        node = account
        while node is not None:
            totals[node] = totals.get(node, 0) + amount
            if amount:
                shown.add(node)
            node = node.parent
    rows = [("  " * account.depth + account.name, totals[account])
            for account in books.accounts() if account in shown]
    return aligned(rows) if rows else ["nothing to show"]


def trial(books, date):
    sums = books.own_sums(last=date)
    rows = [(str(account), sums[account])
            for account in books.accounts() if sums.get(account)]
    if not rows:
        return ["nothing to show"]
    width = max(len(label) for label, _ in rows + [("total", 0)])
    result = []
    for label, amount in rows:
        gap = "" if amount > 0 else " " * 12
        result.append(f"{label:<{width}} {gap}{column(abs(amount))}")
    positive = sum(amount for _, amount in rows if amount > 0)
    negative = -sum(amount for _, amount in rows if amount < 0)
    result.append(f"{'total':<{width}} {column(positive)} {column(negative)}")
    return result


def register(books, account, first, last):
    before = held = 0
    result = []
    for entry, line in books.lines_within(account):
        if entry.date > last:
            break
        held += line.amount
        if entry.date < first:
            before = held
        else:
            result.append(f"{entry.date} {column(line.amount)} "
                          f"{column(held)} {entry.number} {entry.text}")
    return [f"before {money(before)}"] + result


def result_report(books, first, last):
    sums = books.own_sums(first, last)
    rows, totals = [], []
    for root, factor in (("income", -1), ("costs", 1)):
        part = [(str(account), factor * sums[account])
                for account in books.roots[root].walk() if sums.get(account)]
        totals.append(sum(amount for _, amount in part))
        rows += part + [(f"sum of {root}", totals[-1])]
    rows.append(("result", totals[0] - totals[1]))
    return aligned(rows)


def months_report(books, account):
    changes = {}
    for entry, line in books.lines_within(account):
        month = month_of(entry.date)
        changes[month] = changes.get(month, 0) + line.amount
    if not changes:
        return ["no lines"]
    most = max(map(abs, changes.values()))
    held = 0
    result = []
    for month in sorted(changes):
        change = changes[month]
        held += change
        bar = ""
        if change:
            length = (30 * abs(change) + most - 1) // most
            bar = " " + ("+" if change > 0 else "-") * length
        result.append(f"{month:02d} {column(change)} {column(held)}{bar}")
    return result


def compare(books, first, last):
    result = []
    for account in books.accounts():
        if account.budget is None:
            continue
        used = sum(line.amount for entry, line in books.lines_within(account)
                   if first <= month_of(entry.date) <= last)
        if account.path[0] == "income":
            used = -used
        planned = account.budget * (last - first + 1)
        percent = abs(used) * 100 // planned
        minus = "-" if used < 0 and percent else ""
        result.append(f"{account}: {money(used)} of {money(planned)}, "
                      f"{minus}{percent}%, {money(planned - used)} left")
    return result or ["no budgets"]


def found_entries(books, pairs):
    """The entries for which all (kind, value) pairs are true."""
    tests = {
        "word": lambda e, word: word.lower() in e.text.lower().split(),
        "account": lambda e, account: any(
            line.account.is_within(account) for line in e.lines),
        "from": lambda e, date: e.date >= date,
        "to": lambda e, date: e.date <= date,
        "over": lambda e, amount: e.size > amount,
    }
    found = [entry for entry in books.live_entries()
             if all(tests[kind](entry, value) for kind, value in pairs)]
    return [f"{e.date} {column(e.size)} {e.number} {e.text}"
            for e in found] + [f"{len(found)} entries"]


# --- Fields ------------------------------------------------------------------
# A parser returns the value of a field, or None if the field is bad.

def number_field(low, high):
    def parse(word):
        if re.fullmatch(r"[0-9]+", word) and low <= int(word) <= high:
            return int(word)
        return None
    return parse


def date_field(word):
    match = re.fullmatch(r"([0-9]{2})-([0-9]{2})", word)
    if match and 1 <= int(match[1]) <= 12 and 1 <= int(match[2]) <= 31:
        return word
    return None


def amount_field(word):
    match = re.fullmatch(r"(-?)([0-9]+)(?:\.([0-9]{2}))?", word)
    if not match:
        return None
    amount = int(match[2]) * 100 + int(match[3] or 0)
    if not 0 < amount <= MAX_AMOUNT:
        return None
    return -amount if match[1] else amount


def positive_field(word):
    return None if word.startswith("-") else amount_field(word)


def account_field(word):
    path = tuple(word.split(":"))
    if (len(path) <= 5 and path[0] in FIRST_NAMES
            and all(re.fullmatch(NAME_PATTERN, name) for name in path[1:])):
        return path
    return None


def name_field(word):
    return word if re.fullmatch(NAME_PATTERN, word) else None


entry_number = number_field(1, 99999)
month_field = number_field(1, 12)


def parse(word, parser):
    value = parser(word)
    if value is None:
        raise CommandError(f"bad field {word}")
    return value


def parse_all(words, parsers):
    if len(words) != len(parsers):
        raise CommandError("wrong number of fields")
    return [parse(word, parser) for word, parser in zip(words, parsers)]


# Commands whose fields are a fixed list.
FORMS = {
    "open": [account_field], "shut": [account_field],
    "rename": [account_field, name_field],
    "repeat": [entry_number, number_field(1, 11)],
    "cancel": [entry_number], "close": [month_field],
    "settle": [account_field, date_field, amount_field],
    "show": [entry_number], "balance": [date_field], "trial": [date_field],
    "register": [account_field, date_field, date_field],
    "result": [date_field, date_field], "months": [account_field],
    "budget": [account_field, positive_field],
    "compare": [month_field, month_field],
}
# Commands whose last two fields are the ends of a time.
RANGES = ("register", "result", "compare")
FIND_KINDS = {
    "word": str, "account": account_field, "from": date_field,
    "to": date_field, "over": amount_field,
}


# --- Commands ----------------------------------------------------------------

class Interpreter:
    def __init__(self, text):
        self.source = enumerate(text.split("\n"), 1)
        self.books = Books()
        self.out = []

    def next_line(self):
        """The next line that is not ignored, as (number, words)."""
        for number, line in self.source:
            words = line.split()
            if words and not words[0].startswith("#"):
                return number, words
        return None

    def read_block(self):
        block = []
        while (line := self.next_line()) is not None:
            if line[1] == ["end"]:
                return block, True
            block.append(line)
        return block, False

    def error(self, number, message):
        self.out.append(f"line {number}: {message}")

    def run(self):
        while (line := self.next_line()) is not None:
            number, (command, *words) = line
            block = self.read_block() if command == "entry" else None
            try:
                if command == "entry":
                    self.do_entry(number, words, *block)
                elif command in ("move", "share", "find"):
                    getattr(self, "do_" + command)(words)
                elif command in FORMS:
                    values = parse_all(words, FORMS[command])
                    if command in RANGES and values[-1] < values[-2]:
                        raise CommandError(f"bad field {words[-1]}")
                    getattr(self, "do_" + command)(*values)
                else:
                    raise CommandError(f"unknown command {command}")
            except CommandError as error:
                self.error(number, str(error))
        return self.out

    # --- Commands that make entries ---

    def made(self, entry):
        self.out.append(f"entry {entry.number}")

    def do_entry(self, number, words, block, ended):
        if len(words) < 2:
            raise CommandError("wrong number of fields")
        date = parse(words[0], date_field)
        if not ended:
            raise CommandError("entry without end")
        self.books.require_month_open(month_of(date))

        lines, failed, without_amount = [], False, 0
        for line_number, fields in block:
            try:
                if len(fields) > 2:
                    raise CommandError("wrong number of fields")
                path = parse(fields[0], account_field)
                amount = None
                if len(fields) == 2:
                    amount = parse(fields[1], amount_field)
                account, = self.books.usable(path)
                if amount is None:
                    without_amount += 1
                    if without_amount > 1:
                        raise CommandError("second line without amount")
                lines.append((account, amount))
            except CommandError as error:
                self.error(line_number, str(error))
                failed = True
        if failed:
            return

        if len(lines) < 2:
            raise CommandError("entry needs two lines")
        total = sum(amount for _, amount in lines if amount is not None)
        if without_amount:
            if total == 0:
                account = next(a for a, amount in lines if amount is None)
                raise CommandError(f"nothing is left for {account}")
            lines = [(a, -total if amount is None else amount)
                     for a, amount in lines]
        elif total:
            raise CommandError(f"entry is off by {money(total)}")
        self.made(self.books.add_entry(date, " ".join(words[1:]), lines))

    def do_move(self, words):
        if len(words) < 5:
            raise CommandError("wrong number of fields")
        values = parse_all(words[:4], [date_field, account_field,
                                       account_field, amount_field])
        self.made(self.books.move(*values, " ".join(words[4:])))

    def do_share(self, words):
        # DATE ACCOUNT AMOUNT, pairs of ACCOUNT WEIGHT, "=", TEXT
        split = words.index("=") if "=" in words else 0
        if split < 5 or split % 2 == 0 or split == len(words) - 1:
            raise CommandError("wrong number of fields")
        pair_parsers = [account_field, number_field(1, 1000)]
        date, source, amount, *rest = parse_all(
            words[:split],
            [date_field, account_field, positive_field]
            + pair_parsers * ((split - 3) // 2))
        pairs = list(zip(rest[::2], rest[1::2]))
        self.made(self.books.share(date, source, amount, pairs,
                                   " ".join(words[split + 1:])))

    def do_repeat(self, number, times):
        made = self.books.repeat(number, times)
        if len(made) == 1:
            self.out.append(f"entry {made[0].number}")
        else:
            self.out.append(f"entries {made[0].number} to {made[-1].number}")

    # --- Accounts and other changes ---

    def do_open(self, path):
        self.books.open(path)

    def do_shut(self, path):
        self.books.shut(path)

    def do_rename(self, path, name):
        self.books.rename(path, name)

    def do_cancel(self, number):
        self.books.cancel(number)

    def do_close(self, month):
        self.out.append(f"{self.books.close(month)} entries closed")

    def do_settle(self, path, date, amount):
        settled, left = self.books.settle(path, date, amount)
        self.out.append(f"{settled} lines settled, {len(left)} open")
        self.out.extend(
            f"{entry.date} {column(line.amount)} {entry.number} {entry.text}"
            for entry, line in left)

    def do_budget(self, path, amount):
        account, = self.books.existing(path)
        if path[0] not in ("income", "costs"):
            raise CommandError(f"no budget for {account}")
        account.budget = amount

    # --- Reports ---

    def do_show(self, number):
        self.out.extend(show_entry(self.books.entry(number)))

    def do_find(self, words):
        if not words or len(words) % 2:
            raise CommandError("wrong number of fields")
        pairs = []
        for kind, word in zip(words[::2], words[1::2]):
            if kind not in FIND_KINDS:
                raise CommandError(f"bad field {kind}")
            pairs.append((kind, parse(word, FIND_KINDS[kind])))
        pairs = [(kind, self.books.existing(value)[0]
                  if kind == "account" else value)
                 for kind, value in pairs]
        self.out.extend(found_entries(self.books, pairs))

    def do_balance(self, date):
        self.out.extend(balance(self.books, date))

    def do_trial(self, date):
        self.out.extend(trial(self.books, date))

    def do_register(self, path, first, last):
        account, = self.books.existing(path)
        self.out.extend(register(self.books, account, first, last))

    def do_result(self, first, last):
        self.out.extend(result_report(self.books, first, last))

    def do_months(self, path):
        account, = self.books.existing(path)
        self.out.extend(months_report(self.books, account))

    def do_compare(self, first, last):
        self.out.extend(compare(self.books, first, last))


def main():
    output = Interpreter(sys.stdin.read()).run()
    if output:
        print("\n".join(output))


if __name__ == "__main__":
    main()
