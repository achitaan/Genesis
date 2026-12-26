#!/usr/bin/env python3
"""Keep the books of a club for one year.

Reads commands from standard input and prints plain text.

All amounts are integers counting hundredths.

Layout:
    fields      the forms of command fields
    model       Account, Line, Entry and Book
    commands    one method per command, checks first and then the change
"""
import re
import sys
from itertools import combinations

ROOTS = ("assets", "debts", "equity", "income", "costs")
MAX_DEPTH = 5
MAX_AMOUNT = 999999999          # 9999999.99
MAX_OPEN_LINES = 16
BAR_WIDTH = 30


class CommandError(Exception):
    pass


def money(amount):
    units, hundredths = divmod(abs(amount), 100)
    return "%s%d.%02d" % ("-" if amount < 0 else "", units, hundredths)


def wide(amount):
    """The amount in 11 characters."""
    return money(amount).rjust(11)


def aligned(rows):
    """Lay out (label, amount) rows with both columns aligned."""
    labels = max(len(label) for label, _ in rows)
    amounts = max(len(money(amount)) for _, amount in rows)
    return ["%s %s" % (label.ljust(labels), money(amount).rjust(amounts))
            for label, amount in rows]


def month_of(date):
    return int(date[:2])


# ---------------------------------------------------------------------------
# Fields: each parser returns the value, or None for a wrong form.
# ---------------------------------------------------------------------------

def number_field(low, high):
    def parse(text):
        if re.match(r"[0-9]+\Z", text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def name_field(text):
    return text if re.match(r"[a-z][a-z0-9]{0,11}\Z", text) else None


def account_field(text):
    """The path of an account as a tuple of names."""
    names = tuple(text.split(":"))
    if (len(names) > MAX_DEPTH or names[0] not in ROOTS
            or not all(map(name_field, names[1:]))):
        return None
    return names


def date_field(text):
    match = re.match(r"([0-9]{2})-([0-9]{2})\Z", text)
    if match and 1 <= int(match.group(1)) <= 12 \
            and 1 <= int(match.group(2)) <= 31:
        return text             # sorts correctly as a string
    return None


def amount_field(text):
    match = re.match(r"(-?)([0-9]+)(?:\.([0-9]{2}))?\Z", text)
    if not match:
        return None
    sign, units, hundredths = match.groups()
    value = int(units) * 100 + int(hundredths or 0)
    if not 0 < value <= MAX_AMOUNT:
        return None
    return -value if sign else value


def positive_amount_field(text):
    return None if text.startswith("-") else amount_field(text)


def word_field(text):
    return text


MONTH = number_field(1, 12)
ENTRY_NUMBER = number_field(1, 99999)
WEIGHT = number_field(1, 1000)


def parse_field(parser, text):
    value = parser(text)
    if value is None:
        raise CommandError("bad field %s" % text)
    return value


def parse_fields(fields, parsers):
    if len(fields) != len(parsers):
        raise CommandError("wrong number of fields")
    return [parse_field(parser, text)
            for parser, text in zip(parsers, fields)]


def parse_range(fields, parsers):
    """Parse fields whose last two are a range that must not run backwards."""
    values = parse_fields(fields, parsers)
    if values[-1] < values[-2]:
        raise CommandError("bad field %s" % fields[-1])
    return values


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

class Account:
    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent
        self.children = {}
        self.shut = False

    def chain(self):
        """This account and all above it."""
        account = self
        while account is not None:
            yield account
            account = account.parent

    def names(self):
        return [a.name for a in self.chain()][::-1]

    def path(self):
        return ":".join(self.names())

    def lies_within(self, other):
        return any(a is other for a in self.chain())

    def subtree(self):
        """This account and all below it, in the order of accounts."""
        yield self
        for name in sorted(self.children):
            yield from self.children[name].subtree()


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
    def month(self):
        return month_of(self.date)

    def size(self):
        return sum(l.amount for l in self.lines if l.amount > 0)


class Book:
    def __init__(self):
        self.roots = {name: Account(name) for name in ROOTS}
        self.entries = []           # entries[n - 1] is entry n
        self.closed_month = 0       # months up to this one are closed
        self.budgets = {}           # Account -> amount per month

    # -- accounts ------------------------------------------------------------

    def find(self, path):
        account = self.roots[path[0]]
        for name in path[1:]:
            account = account.children.get(name)
            if account is None:
                return None
        return account

    def accounts(self):
        """All accounts in the order of accounts."""
        for name in ROOTS:
            yield from self.roots[name].subtree()

    def existing(self, *paths):
        found = []
        for path in paths:
            account = self.find(path)
            if account is None:
                raise CommandError("no account %s" % ":".join(path))
            found.append(account)
        return found

    def usable(self, *paths):
        """Accounts that exist and are not shut."""
        found = self.existing(*paths)
        self.require_unshut(found)
        return found

    @staticmethod
    def require_unshut(accounts):
        for account in accounts:
            if account.shut:
                raise CommandError("account %s is shut" % account.path())

    # -- entries -------------------------------------------------------------

    def require_open_month(self, month):
        if month <= self.closed_month:
            raise CommandError("month %d is closed" % month)

    def add_entry(self, date, text, pairs):
        lines = [Line(account, amount) for account, amount in pairs]
        entry = Entry(len(self.entries) + 1, date, text, lines)
        self.entries.append(entry)
        return entry

    def entry(self, number):
        if number > len(self.entries):
            raise CommandError("no entry %d" % number)
        return self.entries[number - 1]

    def live_entry(self, number):
        entry = self.entry(number)
        if entry.cancelled:
            raise CommandError("entry %d is cancelled" % number)
        return entry

    def live_entries(self):
        """Entries that count, in the order of dates, then numbers."""
        return sorted((e for e in self.entries if not e.cancelled),
                      key=lambda e: (e.date, e.number))

    def postings(self):
        """(entry, line) for every line that counts, in list order."""
        for entry in self.live_entries():
            for line in entry.lines:
                yield entry, line

    def own_sums(self, first="01-01", last="12-31"):
        """Account -> sum of its own lines in the time given."""
        sums = {}
        for entry, line in self.postings():
            if first <= entry.date <= last:
                sums[line.account] = sums.get(line.account, 0) + line.amount
        return sums


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

class Session:
    def __init__(self):
        self.book = Book()
        self.output = []

    def emit(self, line):
        self.output.append(line)

    def error(self, number, message):
        self.emit("line %d: %s" % (number, message))

    # -- accounts ------------------------------------------------------------

    def cmd_open(self, fields):
        path, = parse_fields(fields, (account_field,))
        account = self.book.find(path)
        if account is not None and not account.shut:
            raise CommandError("account %s is there already" % fields[0])
        # Only reached for a path of two names or more, or a shut account.
        if len(path) > 1:
            parent, = self.book.usable(path[:-1])
        if account is None:
            parent.children[path[-1]] = Account(path[-1], parent)
        else:
            account.shut = False

    def cmd_shut(self, fields):
        path, = parse_fields(fields, (account_field,))
        account, = self.book.usable(path)
        if account.parent is None:
            raise CommandError("account %s must stay" % account.path())
        for below in account.subtree():
            if below is not account and not below.shut:
                raise CommandError("account %s is open" % below.path())
        total = self.book.own_sums().get(account, 0)
        if total:
            raise CommandError("account %s holds %s"
                               % (account.path(), money(total)))
        account.shut = True

    def cmd_rename(self, fields):
        path, name = parse_fields(fields, (account_field, name_field))
        account, = self.book.existing(path)
        parent = account.parent
        if parent is None:
            raise CommandError("account %s must stay" % account.path())
        if name in parent.children:
            raise CommandError("account %s is there already"
                               % parent.children[name].path())
        del parent.children[account.name]
        account.name = name
        parent.children[name] = account

    # -- making entries ------------------------------------------------------

    def cmd_entry(self, number, fields, body, ended):
        """The `entry` block; `body` is [(line number, fields)]."""
        try:
            if len(fields) < 2:
                raise CommandError("wrong number of fields")
            date = parse_field(date_field, fields[0])
            if not ended:
                raise CommandError("entry without end")
            self.book.require_open_month(month_of(date))
        except CommandError as error:
            self.error(number, error)
            return

        lines, blank, failed = [], None, False
        for line_number, words in body:
            try:
                account, amount = self.entry_line(words)
                if amount is None:
                    if blank is not None:
                        raise CommandError("second line without amount")
                    blank = len(lines)
                lines.append((account, amount))
            except CommandError as error:
                self.error(line_number, error)
                failed = True
        if failed:
            return

        total = sum(amount or 0 for _, amount in lines)
        if len(lines) < 2:
            self.error(number, "entry needs two lines")
        elif blank is None and total:
            self.error(number, "entry is off by %s" % money(total))
        elif blank is not None and not total:
            self.error(number, "nothing is left for %s"
                       % lines[blank][0].path())
        else:
            if blank is not None:
                lines[blank] = (lines[blank][0], -total)
            entry = self.book.add_entry(date, " ".join(fields[1:]), lines)
            self.emit("entry %d" % entry.number)

    def entry_line(self, words):
        """Parse one line of an entry into (account, amount or None)."""
        if len(words) > 2:
            raise CommandError("wrong number of fields")
        path = parse_field(account_field, words[0])
        amount = None
        if len(words) == 2:
            amount = parse_field(amount_field, words[1])
        account, = self.book.usable(path)
        return account, amount

    def cmd_move(self, fields):
        if len(fields) < 5:
            raise CommandError("wrong number of fields")
        date, source, target, amount = parse_fields(
            fields[:4],
            (date_field, account_field, account_field, amount_field))
        source, target = self.book.usable(source, target)
        self.book.require_open_month(month_of(date))
        if source is target:
            raise CommandError("accounts are the same")
        entry = self.book.add_entry(date, " ".join(fields[4:]),
                                    [(source, -amount), (target, amount)])
        self.emit("entry %d" % entry.number)

    def cmd_share(self, fields):
        split = fields.index("=") if "=" in fields else 0
        head, text = fields[:split], fields[split + 1:]
        if len(head) < 5 or (len(head) - 3) % 2 or not text:
            raise CommandError("wrong number of fields")
        pairs = (len(head) - 3) // 2
        values = parse_fields(
            head,
            [date_field, account_field, positive_amount_field]
            + [account_field, WEIGHT] * pairs)
        date, source, amount = values[:3]
        source, *targets = self.book.usable(source, *values[3::2])
        self.book.require_open_month(month_of(date))

        weights = values[4::2]
        total = sum(weights)
        shares = [amount * w // total for w in weights]
        # Hand out what is left to those who lost most by rounding down;
        # the sort is stable, so earlier pairs go first among equals.
        by_loss = sorted(range(pairs),
                         key=lambda i: -(amount * weights[i] % total))
        for i in by_loss[:amount - sum(shares)]:
            shares[i] += 1
        lines = [(source, -amount)]
        lines += [(t, s) for t, s in zip(targets, shares) if s]
        entry = self.book.add_entry(date, " ".join(text), lines)
        self.emit("entry %d" % entry.number)

    def cmd_repeat(self, fields):
        number, times = parse_fields(fields,
                                     (ENTRY_NUMBER, number_field(1, 11)))
        book = self.book
        entry = book.live_entry(number)
        book.require_unshut(line.account for line in entry.lines)
        month = entry.month
        if month + times > 12:
            raise CommandError("only %d months are left" % (12 - month))
        for later in range(month + 1, month + times + 1):
            book.require_open_month(later)
        made = [book.add_entry("%02d%s" % (later, entry.date[2:]), entry.text,
                               [(l.account, l.amount) for l in entry.lines])
                for later in range(month + 1, month + times + 1)]
        if times == 1:
            self.emit("entry %d" % made[0].number)
        else:
            self.emit("entries %d to %d" % (made[0].number, made[-1].number))

    def cmd_cancel(self, fields):
        number, = parse_fields(fields, (ENTRY_NUMBER,))
        entry = self.book.live_entry(number)
        self.book.require_unshut(line.account for line in entry.lines)
        self.book.require_open_month(entry.month)
        if any(line.settled for line in entry.lines):
            raise CommandError("entry %d is settled" % number)
        entry.cancelled = True

    def cmd_close(self, fields):
        month, = parse_fields(fields, (MONTH,))
        book = self.book
        book.require_open_month(month)
        count = sum(1 for e in book.live_entries()
                    if book.closed_month < e.month <= month)
        book.closed_month = month
        self.emit("%d entries closed" % count)

    def cmd_settle(self, fields):
        path, date, stated = parse_fields(
            fields, (account_field, date_field, amount_field))
        account, = self.book.existing(path)
        settled, open_lines = 0, []
        for entry, line in self.book.postings():
            if line.account is not account:
                continue
            if line.settled:
                settled += line.amount
            elif entry.date <= date:
                open_lines.append((entry, line))
        if len(open_lines) > MAX_OPEN_LINES:
            raise CommandError("more than 16 open lines")
        chosen = self.choose_lines([l.amount for _, l in open_lines],
                                   stated - settled)
        if chosen is None:
            raise CommandError("cannot be settled")
        for index in chosen:
            open_lines[index][1].settled = True
        self.emit("%d lines settled, %d open"
                  % (len(chosen), len(open_lines) - len(chosen)))
        for index, (entry, line) in enumerate(open_lines):
            if index not in chosen:
                self.emit("%s %s %d %s" % (entry.date, wide(line.amount),
                                           entry.number, entry.text))

    @staticmethod
    def choose_lines(amounts, target):
        """The most lines with this sum, preferring earlier ones, or None."""
        for size in range(len(amounts), -1, -1):
            # combinations come in the order that prefers earlier lines
            for chosen in combinations(range(len(amounts)), size):
                if sum(amounts[i] for i in chosen) == target:
                    return set(chosen)
        return None

    # -- looking things up ---------------------------------------------------

    def cmd_show(self, fields):
        number, = parse_fields(fields, (ENTRY_NUMBER,))
        entry = self.book.entry(number)
        self.emit("entry %d %s %s%s" % (number, entry.date, entry.text,
                                        " (cancelled)" if entry.cancelled
                                        else ""))
        paths = [line.account.path() for line in entry.lines]
        width = max(map(len, paths))
        for path, line in zip(paths, entry.lines):
            self.emit("%s %s%s" % (path.ljust(width), wide(line.amount),
                                   " *" if line.settled else ""))

    FIND_KINDS = {
        "word": word_field,
        "account": account_field,
        "from": date_field,
        "to": date_field,
        "over": amount_field,
    }

    def cmd_find(self, fields):
        if not fields or len(fields) % 2:
            raise CommandError("wrong number of fields")
        conditions = []
        for kind, text in zip(fields[::2], fields[1::2]):
            if kind not in self.FIND_KINDS:
                raise CommandError("bad field %s" % kind)
            conditions.append((kind, parse_field(self.FIND_KINDS[kind], text)))
        tests = [self.condition(kind, value) for kind, value in conditions]
        found = [e for e in self.book.live_entries()
                 if all(test(e) for test in tests)]
        for entry in found:
            self.emit("%s %s %d %s" % (entry.date, wide(entry.size()),
                                       entry.number, entry.text))
        self.emit("%d entries" % len(found))

    def condition(self, kind, value):
        """A test on entries for one pair of `find`."""
        if kind == "word":
            word = value.lower()
            return lambda e: word in e.text.lower().split()
        if kind == "account":
            account, = self.book.existing(value)
            return lambda e: any(l.account.lies_within(account)
                                 for l in e.lines)
        if kind == "from":
            return lambda e: e.date >= value
        if kind == "to":
            return lambda e: e.date <= value
        return lambda e: e.size() > value

    # -- reports -------------------------------------------------------------

    def cmd_balance(self, fields):
        date, = parse_fields(fields, (date_field,))
        own = self.book.own_sums(last=date)
        totals, used = {}, set()
        for account, amount in own.items():
            for above in account.chain():
                totals[above] = totals.get(above, 0) + amount
                if amount:
                    used.add(above)
        rows = [("  " * (len(a.names()) - 1) + a.name, totals[a])
                for a in self.book.accounts() if a in used]
        self.output.extend(aligned(rows) if rows else ["nothing to show"])

    def cmd_trial(self, fields):
        date, = parse_fields(fields, (date_field,))
        own = self.book.own_sums(last=date)
        rows = [(a.path(), own[a]) for a in self.book.accounts() if own.get(a)]
        if not rows:
            self.emit("nothing to show")
            return
        width = max(len("total"), max(len(path) for path, _ in rows))
        for path, amount in rows:
            column = wide(amount) if amount > 0 else " " * 12 + wide(-amount)
            self.emit("%s %s" % (path.ljust(width), column))
        positive = sum(a for _, a in rows if a > 0)
        negative = -sum(a for _, a in rows if a < 0)
        self.emit("%s %s %s" % ("total".ljust(width), wide(positive),
                                wide(negative)))

    def cmd_register(self, fields):
        path, first, last = parse_range(
            fields, (account_field, date_field, date_field))
        account, = self.book.existing(path)
        postings = [(e, l) for e, l in self.book.postings()
                    if l.account.lies_within(account)]
        held = sum(l.amount for e, l in postings if e.date < first)
        self.emit("before %s" % money(held))
        for entry, line in postings:
            if first <= entry.date <= last:
                held += line.amount
                self.emit("%s %s %s %d %s"
                          % (entry.date, wide(line.amount), wide(held),
                             entry.number, entry.text))

    def cmd_result(self, fields):
        first, last = parse_range(fields, (date_field, date_field))
        own = self.book.own_sums(first, last)
        rows, sums = [], []
        for root, sign in (("income", -1), ("costs", 1)):
            total = 0
            for account in self.book.roots[root].subtree():
                if own.get(account):
                    amount = sign * own[account]
                    rows.append((account.path(), amount))
                    total += amount
            rows.append(("sum of " + root, total))
            sums.append(total)
        rows.append(("result", sums[0] - sums[1]))
        self.output.extend(aligned(rows))

    def cmd_months(self, fields):
        path, = parse_fields(fields, (account_field,))
        account, = self.book.existing(path)
        changes = {}
        for entry, line in self.book.postings():
            if line.account.lies_within(account):
                changes[entry.month] = changes.get(entry.month, 0) + line.amount
        if not changes:
            self.emit("no lines")
            return
        most = max(map(abs, changes.values()))
        held = 0
        for month in sorted(changes):
            change = changes[month]
            held += change
            bar = ""
            if change:
                length = (BAR_WIDTH * abs(change) + most - 1) // most
                bar = ("+" if change > 0 else "-") * length
            self.emit(("%02d %s %s %s" % (month, wide(change), wide(held),
                                          bar)).rstrip())

    # -- budgets -------------------------------------------------------------

    def cmd_budget(self, fields):
        path, amount = parse_fields(fields,
                                    (account_field, positive_amount_field))
        account, = self.book.existing(path)
        if path[0] not in ("income", "costs"):
            raise CommandError("no budget for %s" % account.path())
        self.book.budgets[account] = amount

    def cmd_compare(self, fields):
        first, last = parse_range(fields, (MONTH, MONTH))
        book = self.book
        if not book.budgets:
            self.emit("no budgets")
            return
        postings = [(e, l) for e, l in book.postings()
                    if first <= e.month <= last]
        for account in book.accounts():
            if account not in book.budgets:
                continue
            used = sum(l.amount for _, l in postings
                       if l.account.lies_within(account))
            if account.names()[0] == "income":
                used = -used
            planned = book.budgets[account] * (last - first + 1)
            percent = abs(used) * 100 // planned
            minus = "-" if used < 0 and percent else ""
            self.emit("%s: %s of %s, %s%d%%, %s left"
                      % (account.path(), money(used), money(planned), minus,
                         percent, money(planned - used)))


COMMANDS = {
    name: getattr(Session, "cmd_" + name)
    for name in ("open shut rename move share repeat cancel close settle show "
                 "find balance trial register result months budget "
                 "compare").split()
}


def is_ignored(words):
    return not words or words[0].startswith("#")


def run(source):
    """Execute all commands of the input and return the output lines."""
    session = Session()
    lines = [line.split() for line in source.split("\n")]
    index = 0
    while index < len(lines):
        words = lines[index]
        number = index + 1
        index += 1
        if is_ignored(words):
            continue
        command, fields = words[0], words[1:]
        if command == "entry":
            body, ended = [], False
            while index < len(lines) and not ended:
                inner = lines[index]
                index += 1
                if inner == ["end"]:
                    ended = True
                elif not is_ignored(inner):
                    body.append((index, inner))
            session.cmd_entry(number, fields, body, ended)
            continue
        try:
            if command not in COMMANDS:
                raise CommandError("unknown command %s" % command)
            COMMANDS[command](session, fields)
        except CommandError as error:
            session.error(number, error)
    return session.output


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
