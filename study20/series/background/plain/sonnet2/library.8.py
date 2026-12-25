"""Keep the books, members and loans of a library that lends books.

Money is counted exactly, in hundredths: an int, or a Fraction for the fees
and debts that are not a whole number of them.
"""

import pickle
import sys
from collections import deque
from fractions import Fraction
from typing import Callable

LAST_DAY = 9999
WEEK = 7
HOLD_DAYS = 3
MAX_NAME = 12
MAX_AMOUNT = 999999
MAX_AUTHORS = 5
DAYS_TO_PAY = 30
UNDO_DEPTH = 20
ALL_KINDS = ""  # stands for the kind of a block that is for all kinds
LATE_DAYS_ALLOWED = 10  # a return that is later than this blocks the member
BLOCK_DAYS = 14  # the length of the blocks that are imposed by themselves

Amount = int | Fraction


class CommandError(Exception):
    """A command that cannot be done; the text is the message for the user."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- fields


def is_number(text: str) -> bool:
    return text != "" and all("0" <= c <= "9" for c in text)


def is_name(text: str) -> bool:
    if not 1 <= len(text) <= MAX_NAME or not "a" <= text[0] <= "z":
        return False
    return all("a" <= c <= "z" or "0" <= c <= "9" or c == "-" for c in text)


def is_authors(text: str) -> bool:
    names = text.split("+")
    return len(names) <= MAX_AUTHORS and all(is_name(name) for name in names)


def format_authors(authors: list[str]) -> str:
    """Write "a", "a and b" or "a, b and c"."""
    if len(authors) == 1:
        return authors[0]
    return f"{', '.join(authors[:-1])} and {authors[-1]}"


def parse_day(text: str) -> int:
    """Return the day of "8" or "w2.1", or 0 if the text is not a day."""
    if text.startswith("w"):
        week, _, weekday = text[1:].partition(".")
        if not (is_number(week) and is_number(weekday)):
            return 0
        if int(week) < 1 or not 1 <= int(weekday) <= WEEK:
            return 0
        day = (int(week) - 1) * WEEK + int(weekday)
    elif is_number(text):
        day = int(text)
    else:
        return 0
    return day if day <= LAST_DAY else 0


def parse_amount(text: str) -> int:
    """Return the amount in hundredths, or -1 if the text is not an amount."""
    if is_number(text):
        return int(text) * 100
    if len(text) > 3 and text[-3] == "." and is_number(text[:-3]) and is_number(text[-2:]):
        return int(text[:-3]) * 100 + int(text[-2:])
    return -1


def parse_fee(text: str) -> Fraction | None:
    """Return the fee of AMOUNT or AMOUNT/N, or None if the text is neither."""
    amount_text, slash, days_text = text.partition("/")
    amount = parse_amount(amount_text)
    if not 0 <= amount <= MAX_AMOUNT:
        return None
    if not slash:
        return Fraction(amount)
    if not is_number(days_text) or not 1 <= int(days_text) <= 99:
        return None
    return Fraction(amount, int(days_text))


def format_amount(amount: Amount) -> str:
    """Write an amount, rounded down to whole hundredths."""
    hundredths = int(amount // 1)
    return f"{hundredths // 100}.{hundredths % 100:02d}"


def format_exact(amount: Amount) -> str:
    """Write an amount, with what is left of a hundredth behind a +."""
    rest = amount - amount // 1
    return f"{format_amount(amount)}+{rest}" if rest else format_amount(amount)


class Field:
    """The form of one field: a name, authors, number, day, amount, fee, some words, or any text."""

    def __init__(self, sort: str, low: int = 0, high: int = 0, words: str = "") -> None:
        self.sort = sort
        self.low = low
        self.high = high
        self.words = words.split()

    def accepts(self, text: str) -> bool:
        if self.sort == "name":
            return is_name(text)
        if self.sort == "authors":
            return is_authors(text)
        if self.sort == "day":
            return parse_day(text) > 0
        if self.sort == "number":
            return is_number(text) and self.low <= int(text) <= self.high
        if self.sort == "amount":
            return self.low <= parse_amount(text) <= self.high
        if self.sort == "fee":
            return parse_fee(text) is not None
        if self.sort == "choice":
            return text in self.words
        return True


class Form:
    """The fields of a command; the last one can be there several times, or be left out."""

    def __init__(self, fields: list[Field], repeated: bool = False, optional: int = 0) -> None:
        self.fields = fields
        self.repeated = repeated
        self.optional = optional  # how many of the last fields can be left out

    def check(self, given: list[str]) -> None:
        count = len(self.fields)
        if len(given) < count - self.optional or (len(given) > count and not self.repeated):
            raise CommandError("wrong number of fields")
        for i, text in enumerate(given):
            if not self.fields[min(i, count - 1)].accepts(text):
                raise CommandError(f"bad field {text}")


NAME = Field("name")
ANY = Field("any")
DAY = Field("day")
COUNT = Field("number", 1, 99)
AMOUNT = Field("amount", 0, MAX_AMOUNT)
POSITIVE_AMOUNT = Field("amount", 1, MAX_AMOUNT)

FORMS = {
    "kind": Form([NAME, Field("number", 1, 365), Field("number", 0, 9), Field("fee")]),
    "group": Form([NAME, COUNT, Field("number", 0, 100), AMOUNT]),
    "book": Form([NAME, NAME, Field("authors"), POSITIVE_AMOUNT, COUNT, ANY], repeated=True),
    "credit": Form([NAME, NAME]),
    "author": Form([NAME]),
    "copies": Form([NAME, COUNT]),
    "remove": Form([NAME, Field("number", 1, 9999)]),
    "member": Form([NAME, NAME]),
    "weekday": Form([Field("number", 1, WEEK), Field("choice", words="open closed")]),
    "holiday": Form([DAY]),
    "calendar": Form([COUNT]),
    "day": Form([DAY]),
    "lend": Form([NAME, NAME]),
    "return": Form([NAME, NAME]),
    "extend": Form([NAME, NAME]),
    "lost": Form([NAME, NAME]),
    "reserve": Form([NAME, NAME]),
    "cancel": Form([NAME, NAME]),
    "pay": Form([NAME, POSITIVE_AMOUNT, NAME], optional=1),
    "waive": Form([NAME, NAME]),
    "bill": Form([NAME]),
    "block": Form([NAME, Field("number", 1, 365), NAME], optional=1),
    "unblock": Form([NAME, NAME], optional=1),
    "blocked": Form([]),
    "look": Form([NAME]),
    "account": Form([NAME]),
    "history": Form([NAME]),
    "find": Form([ANY], repeated=True),
    "advise": Form([NAME]),
    "trail": Form([NAME, NAME]),
    "late": Form([]),
    "shelf": Form([]),
    "popular": Form([COUNT]),
    "authors": Form([]),
    "kinds": Form([]),
    "money": Form([]),
    "rates": Form([]),
    "dates": Form([Field("choice", words="weeks numbers")]),
    "report": Form([Field("choice", words="members authors"), DAY, DAY]),
    "undo": Form([]),
    "redo": Form([]),
    "log": Form([]),
}

# The commands that change something and can therefore be taken back.
CHANGING = frozenset(
    "kind group book copies remove member weekday holiday day lend return extend "
    "lost reserve cancel pay block unblock credit waive dates".split()
)


# ---------------------------------------------------------------- records


class Kind:
    def __init__(self, name: str, days: int, times: int, fee: Fraction) -> None:
        self.name = name
        self.days = days
        self.times = times
        self.fee = fee  # for one open day


class Group:
    def __init__(self, name: str, most: int, percent: int, limit: int) -> None:
        self.name = name
        self.most = most
        self.percent = percent
        self.limit = limit

    def share(self, fee: Fraction) -> Fraction:
        """Return the part of a fee that members of this group pay."""
        return fee * self.percent / 100


class Copy:
    """One copy of a book: on the shelf, lent, or held for a member."""

    def __init__(self, number: int) -> None:
        self.number = number
        self.lent_to = ""
        self.held_for = ""
        self.held_until = 0

    def on_shelf(self) -> bool:
        return self.lent_to == "" and self.held_for == ""


class Book:
    def __init__(self, name: str, kind: str, authors: list[str], price: int, title: str) -> None:
        self.name = name
        self.kind = kind
        self.authors = authors
        self.price = price
        self.title = title
        self.copies: list[Copy] = []
        self.copies_ever = 0
        self.waiting: list[str] = []
        self.times_lent = 0
        self.loans_over = 0
        self.days_lent = 0

    def add_copy(self) -> Copy:
        self.copies_ever += 1
        copy = Copy(self.copies_ever)
        self.copies.append(copy)
        return copy

    def shelf_count(self) -> int:
        return sum(1 for copy in self.copies if copy.on_shelf())

    def lent_count(self) -> int:
        return sum(1 for copy in self.copies if copy.lent_to != "")

    def held_count(self) -> int:
        return sum(1 for copy in self.copies if copy.held_for != "")

    def first_on_shelf(self) -> Copy | None:
        for copy in self.copies:
            if copy.on_shelf():
                return copy
        return None

    def copy_held_for(self, member: str) -> Copy | None:
        for copy in self.copies:
            if copy.held_for == member:
                return copy
        return None

    def fits(self, wanted: str) -> bool:
        """Tell if a word of a search is in the title or is an author."""
        wanted = wanted.lower()
        words = self.title.lower().split()
        words.extend(self.authors)
        if wanted.endswith("*"):
            return any(word.startswith(wanted[:-1]) for word in words)
        return wanted in words


class Loan:
    def __init__(self, member: str, book: Book, copy: Copy, start: int, due: int) -> None:
        self.member = member
        self.book = book
        self.copy = copy
        self.start = start
        self.due = due
        self.extended = 0


class Item:
    """A fee of which something is still to be paid."""

    def __init__(self, day: int, book: str, amount: Amount) -> None:
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Member:
    def __init__(self, name: str, group: str) -> None:
        self.name = name
        self.group = group
        self.loans: dict[str, Loan] = {}
        self.borrowed: set[str] = set()
        # (day, text, day that the text names or 0), see Library.note
        self.history: list[tuple[int, str, int]] = []
        self.fees = 0
        self.paid = 0
        self.waived = 0
        self.items: list[Item] = []  # the open ones, the oldest first
        # The last day of the latest block for each kind, or for ALL_KINDS
        self.blocks: dict[str, int] = {}

    def blocks_on(self, day: int) -> list[tuple[str, int]]:
        """Return the blocks that hold on a day, the one for all kinds first, then by kind."""
        return [(kind, until) for kind, until in sorted(self.blocks.items()) if until >= day]

    def debts(self) -> Amount:
        return sum(item.left for item in self.items)

    def owed_for(self, book: str) -> Amount:
        return sum(item.left for item in self.items if item.book == book)

    def charge(self, day: int, book: str, fee: Amount) -> None:
        if fee > 0:
            self.fees += fee
            self.items.append(Item(day, book, fee))

    def pay_off(self, amount: int, book: str = "") -> None:
        """Pay the oldest items first, only those of the book if one is named."""
        self.paid += amount
        for item in self.items:
            if not book or item.book == book:
                part = min(item.left, amount)
                item.left -= part
                amount -= part
        self.items = [item for item in self.items if item.left > 0]

    def waive(self, book: str) -> Amount:
        """Take away all items of a book, and return what was left of them."""
        amount = self.owed_for(book)
        self.items = [item for item in self.items if item.book != book]
        self.waived += amount
        return amount

    def forgive_rest(self) -> Amount:
        """Waive all debts if together they are less than one hundredth.

        Return what was waived.
        """
        rest = self.debts()
        if not 0 < rest < 1:
            return 0
        self.waived += rest
        self.items = []
        return rest


class Event:
    """Something that happened, as far as reports are about it.

    What happened is "lent", "returned", "lost", "fee", "paid", "waived" or
    "blocked"; the book and the amount are only there where they make sense.
    """

    def __init__(self, day: int, what: str, member: str, book: str, amount: Amount) -> None:
        self.day = day
        self.what = what
        self.member = member
        self.book = book
        self.amount = amount


class Calendar:
    """Knows the present day and the days on which the library is open."""

    def __init__(self) -> None:
        self.today = 1
        self.closed_weekdays: set[int] = set()
        self.holidays: set[int] = set()
        self.weeks = False  # whether days are printed as weeks and weekdays

    def name(self, day: int) -> str:
        """Return the text of a day in the present form."""
        if not self.weeks:
            return str(day)
        return f"w{(day - 1) // WEEK + 1}.{(day - 1) % WEEK + 1}"

    def is_open(self, day: int) -> bool:
        return (day - 1) % WEEK + 1 not in self.closed_weekdays and day not in self.holidays

    def first_open(self, day: int) -> int:
        """Return the first open day that is not before the given one."""
        while not self.is_open(day):
            day += 1
        return day

    def next_open_days(self, start: int, count: int) -> list[int]:
        days: list[int] = []
        day = start
        for _ in range(count):
            day = self.first_open(day)
            days.append(day)
            day += 1
        return days

    def open_days_since(self, day: int) -> int:
        """Count the open days after the given one, up to and with today."""
        return sum(1 for d in range(day + 1, self.today + 1) if self.is_open(d))

    def close_weekday(self, weekday: int) -> None:
        if len(self.closed_weekdays | {weekday}) == WEEK:
            raise CommandError("no weekday would be open")
        self.closed_weekdays.add(weekday)


# ---------------------------------------------------------------- history


class History:
    """The changing commands that can be taken back or done again.

    Each one is kept with its text and a state of the library: the one before
    it if it can be taken back, the one after it if it can be done again.
    A day cannot be taken back, so nothing up to the last one is kept.
    """

    def __init__(self) -> None:
        self.done: deque[tuple[str, bytes]] = deque(maxlen=UNDO_DEPTH)
        self.undone: list[tuple[str, bytes]] = []
        self.after_day = False  # whether a day comes directly before those in done

    def add(self, command: str, before: bytes) -> None:
        if len(self.done) == UNDO_DEPTH:
            self.after_day = False
        self.done.append((command, before))
        self.undone.clear()

    def add_day(self) -> None:
        self.done.clear()
        self.undone.clear()
        self.after_day = True

    def undo(self, current: bytes) -> tuple[str, bytes]:
        """Return the last command and the state before it."""
        if not self.done:
            raise CommandError("the day cannot go back" if self.after_day else "nothing to undo")
        command, before = self.done.pop()
        self.undone.append((command, current))
        return command, before

    def redo(self, current: bytes) -> tuple[str, bytes]:
        """Return the command taken back last and the state after it."""
        if not self.undone:
            raise CommandError("nothing to redo")
        command, after = self.undone.pop()
        self.done.append((command, current))
        return command, after

    def commands(self) -> list[str]:
        """Return the commands that can be taken back, the last one first."""
        return [command for command, _ in reversed(self.done)]


# ---------------------------------------------------------------- tables


def format_ranges(days: list[int], name: Callable[[int], str]) -> str:
    """Write rising days, with direct neighbours joined as FIRST-LAST."""
    parts: list[str] = []
    first = days[0]
    last = days[0]
    for day in days[1:] + [0]:
        if day == last + 1:
            last = day
            continue
        parts.append(name(first) if first == last else f"{name(first)}-{name(last)}")
        first = day
        last = day
    return ", ".join(parts)


def format_mean(total: int, count: int) -> str:
    if count == 0:
        return "-"
    tenths = total * 10 // count
    return f"{tenths // 10}.{tenths % 10}"


def print_table(titles: list[str], rows: list[list[str]], names: int) -> None:
    """Print a table whose first columns, as many as names says, are left-aligned."""
    table = [titles] + rows
    widths = [max(len(row[i]) for row in table) for i in range(len(titles))]
    for row in table:
        cells: list[str] = []
        for i, text in enumerate(row):
            cells.append(text.ljust(widths[i]) if i < names else text.rjust(widths[i]))
        print(" ".join(cells).rstrip())


def describe_block(kind: str, until: str) -> str:
    purpose = "" if kind == ALL_KINDS else f" for {kind}"
    return f"blocked{purpose} until day {until}"


def member_report_row(title: str, events: list[Event]) -> list[str]:
    """Add up events for one line of the report on members."""

    def count(what: str) -> str:
        return str(sum(1 for event in events if event.what == what))

    def total(what: str) -> str:
        return format_amount(sum(event.amount for event in events if event.what == what))

    return [
        title,
        count("lent"),
        count("returned"),
        count("lost"),
        total("fee"),
        total("paid"),
        total("waived"),
        count("blocked"),
    ]


# ---------------------------------------------------------------- library


class Library:
    def __init__(self) -> None:
        self.calendar = Calendar()
        self.kinds: dict[str, Kind] = {}
        self.groups: dict[str, Group] = {}
        self.books: dict[str, Book] = {}
        self.members: dict[str, Member] = {}
        self.events: list[Event] = []  # in the order in which they happened
        self.prefix = ""
        self.history = History()
        self.handlers = {
            "kind": self.set_kind,
            "group": self.set_group,
            "book": self.add_book,
            "credit": self.credit,
            "author": self.show_author,
            "copies": self.add_copies,
            "remove": self.remove_copy,
            "member": self.set_member,
            "weekday": self.set_weekday,
            "holiday": self.add_holiday,
            "calendar": self.show_calendar,
            "day": self.go_to_day,
            "lend": self.lend,
            "return": self.take_back,
            "extend": self.extend,
            "lost": self.lose,
            "reserve": self.reserve,
            "cancel": self.cancel,
            "pay": self.pay,
            "waive": self.waive,
            "bill": self.show_bill,
            "block": self.block,
            "unblock": self.unblock,
            "blocked": self.show_blocked,
            "look": self.show_book,
            "account": self.show_account,
            "history": self.show_history,
            "find": self.find,
            "advise": self.advise,
            "trail": self.show_trail,
            "late": self.show_late,
            "shelf": self.show_shelf,
            "popular": self.show_popular,
            "authors": self.show_authors,
            "kinds": self.show_kinds,
            "money": self.show_money,
            "rates": self.show_rates,
            "report": self.show_report,
            "dates": self.set_dates,
            "undo": self.undo,
            "redo": self.redo,
            "log": self.show_log,
        }

    def execute(self, words: list[str]) -> None:
        command = words[0]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        FORMS[command].check(words[1:])
        before = self.save() if command in CHANGING and command != "day" else b""
        self.handlers[command](words[1:])
        if command == "day":
            self.history.add_day()
        elif command in CHANGING:
            self.history.add(" ".join(words), before)

    # The state, which is all that a changing command can change

    def save(self) -> bytes:
        return pickle.dumps(
            (self.calendar, self.kinds, self.groups, self.books, self.members, self.events)
        )

    def load(self, state: bytes) -> None:
        (self.calendar, self.kinds, self.groups, self.books, self.members, self.events) = (
            pickle.loads(state)
        )

    # Finding things

    def get_kind(self, name: str) -> Kind:
        if name not in self.kinds:
            raise CommandError(f"no kind {name}")
        return self.kinds[name]

    def get_book(self, name: str) -> Book:
        if name not in self.books:
            raise CommandError(f"no book {name}")
        return self.books[name]

    def get_member(self, name: str) -> Member:
        if name not in self.members:
            raise CommandError(f"no member {name}")
        return self.members[name]

    def get_loan(self, member: Member, book: Book) -> Loan:
        if book.name not in member.loans:
            raise CommandError(f"{member.name} does not have {book.name}")
        return member.loans[book.name]

    def books_by_name(self) -> list[Book]:
        return [self.books[name] for name in sorted(self.books)]

    def members_by_name(self) -> list[Member]:
        return [self.members[name] for name in sorted(self.members)]

    def check_open(self) -> None:
        today = self.calendar.today
        if not self.calendar.is_open(today):
            raise CommandError(f"closed on day {self.calendar.name(today)}")

    # Rules

    def check_not_blocked(self, member: Member, book: Book) -> None:
        blocks = dict(member.blocks_on(self.calendar.today))
        for kind in (ALL_KINDS, book.kind):
            if kind in blocks:
                until = self.calendar.name(blocks[kind])
                raise CommandError(f"{member.name} is {describe_block(kind, until)}")

    def impose_block(self, member: Member, days: int, kind: str) -> None:
        """Block a member, and tell until which day."""
        until = self.calendar.today + days
        member.blocks[kind] = max(member.blocks.get(kind, 0), until)
        self.record("blocked", member)
        self.note(member, describe_block(kind, "{}"), member.blocks[kind])
        print(describe_block(kind, self.calendar.name(member.blocks[kind])))

    def is_late(self, loan: Loan) -> bool:
        return loan.due < self.calendar.today

    def late_fee(self, loan: Loan) -> Amount:
        """Return the fee for a loan if it ended today."""
        days = self.calendar.open_days_since(loan.due)
        fee = days * self.kinds[loan.book.kind].fee
        group = self.groups[self.members[loan.member].group]
        return min(group.share(fee), loan.book.price)

    def due_day(self, book: Book) -> int:
        """Return the last day of a loan of this book that begins today."""
        return self.calendar.first_open(self.calendar.today + self.kinds[book.kind].days)

    def release_copy(self, book: Book, copy: Copy) -> None:
        """Hold a free copy for the first who waits, or put it on the shelf."""
        copy.lent_to = ""
        copy.held_for = ""
        if not book.waiting:
            return
        today = self.calendar.today
        copy.held_for = book.waiting.pop(0)
        copy.held_until = self.calendar.next_open_days(today + 1, HOLD_DAYS)[-1]
        print(
            f"{self.prefix}copy {copy.number} of {book.name} held for "
            f"{copy.held_for} until day {self.calendar.name(copy.held_until)}"
        )

    def end_loan(self, member: Member, loan: Loan, action: str, fee: Amount) -> None:
        book = loan.book
        del member.loans[book.name]
        book.loans_over += 1
        book.days_lent += self.calendar.today - loan.start
        member.charge(self.calendar.today, book.name, fee)
        self.record(action, member, book.name)
        if fee > 0:
            self.record("fee", member, book.name, fee)
        self.note(member, f"{action} {book.name}")
        if fee > 0:
            self.note(member, f"fee {format_amount(fee)} for {book.name}")

    def record(self, what: str, member: Member, book: str = "", amount: Amount = 0) -> None:
        self.events.append(Event(self.calendar.today, what, member.name, book, amount))

    def note(self, member: Member, text: str, until: int = 0) -> None:
        """Add to the history; a {} in the text stands for the day until."""
        member.history.append((self.calendar.today, text, until))

    # Commands that change the stock, the members and the calendar

    def set_kind(self, fields: list[str]) -> None:
        name = fields[0]
        self.kinds[name] = Kind(name, int(fields[1]), int(fields[2]), parse_fee(fields[3]))

    def set_group(self, fields: list[str]) -> None:
        name = fields[0]
        self.groups[name] = Group(name, int(fields[1]), int(fields[2]), parse_amount(fields[3]))

    def add_book(self, fields: list[str]) -> None:
        name = fields[0]
        if name in self.books:
            raise CommandError(f"book {name} is there already")
        authors = fields[2].split("+")
        for i, author in enumerate(authors):
            if author in authors[:i]:
                raise CommandError(f"author {author} is there twice")
        kind = self.get_kind(fields[1])
        book = Book(name, kind.name, authors, parse_amount(fields[3]), " ".join(fields[5:]))
        for _ in range(int(fields[4])):
            book.add_copy()
        self.books[name] = book

    def credit(self, fields: list[str]) -> None:
        book = self.get_book(fields[0])
        author = fields[1]
        if author in book.authors:
            raise CommandError(f"{author} is an author of {book.name} already")
        if len(book.authors) >= MAX_AUTHORS:
            raise CommandError(f"{book.name} has {len(book.authors)} authors")
        book.authors.append(author)
        print(f"{book.name} is by {format_authors(book.authors)}")

    def add_copies(self, fields: list[str]) -> None:
        book = self.get_book(fields[0])
        for _ in range(int(fields[1])):
            self.release_copy(book, book.add_copy())

    def remove_copy(self, fields: list[str]) -> None:
        book = self.get_book(fields[0])
        number = int(fields[1])
        for copy in book.copies:
            if copy.number == number:
                if not copy.on_shelf():
                    raise CommandError(f"copy {number} is not on the shelf")
                book.copies.remove(copy)
                return
        raise CommandError(f"no copy {number} of {book.name}")

    def set_member(self, fields: list[str]) -> None:
        name, group = fields
        if group not in self.groups:
            raise CommandError(f"no group {group}")
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def set_dates(self, fields: list[str]) -> None:
        self.calendar.weeks = fields[0] == "weeks"

    def set_weekday(self, fields: list[str]) -> None:
        weekday = int(fields[0])
        if fields[1] == "closed":
            self.calendar.close_weekday(weekday)
        else:
            self.calendar.closed_weekdays.discard(weekday)

    def add_holiday(self, fields: list[str]) -> None:
        day = parse_day(fields[0])
        if day < self.calendar.today:
            raise CommandError(f"day {self.calendar.name(day)} is over")
        self.calendar.holidays.add(day)

    def show_calendar(self, fields: list[str]) -> None:
        days = self.calendar.next_open_days(self.calendar.today, int(fields[0]))
        print(f"open: {format_ranges(days, self.calendar.name)}")

    def go_to_day(self, fields: list[str]) -> None:
        target = parse_day(fields[0])
        if target <= self.calendar.today:
            raise CommandError(f"day {self.calendar.name(target)} is over")
        books = self.books_by_name()
        members = self.members_by_name()
        while self.calendar.today < target:
            self.calendar.today += 1
            self.prefix = f"day {self.calendar.name(self.calendar.today)}: "
            self.end_holds(books)
            self.report_new_late(members)
            self.report_ended_blocks(members)
        self.prefix = ""

    def end_holds(self, books: list[Book]) -> None:
        for book in books:
            for copy in book.copies:
                if copy.held_for != "" and copy.held_until < self.calendar.today:
                    print(f"{self.prefix}{copy.held_for} did not come for {book.name}")
                    self.release_copy(book, copy)

    def report_new_late(self, members: list[Member]) -> None:
        for member in members:
            for name in sorted(member.loans):
                if member.loans[name].due == self.calendar.today - 1:
                    print(f"{self.prefix}{name} of {member.name} is late")

    def report_ended_blocks(self, members: list[Member]) -> None:
        for member in members:
            for kind, until in sorted(member.blocks.items()):
                if until == self.calendar.today - 1:
                    purpose = "" if kind == ALL_KINDS else f" for {kind}"
                    print(f"{self.prefix}{member.name} is not blocked{purpose} any more")

    # Commands for loans

    def lend(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        self.check_not_blocked(member, book)
        self.check_may_borrow(member, book)
        copy = book.copy_held_for(member.name)
        if copy is None:
            copy = book.first_on_shelf()
        if copy is None:
            raise CommandError(f"no copy of {book.name} is free")
        due = self.due_day(book)
        copy.held_for = ""
        copy.lent_to = member.name
        member.loans[book.name] = Loan(member.name, book, copy, self.calendar.today, due)
        member.borrowed.add(book.name)
        book.times_lent += 1
        self.record("lent", member, book.name)
        self.note(member, f"lent {book.name} until day {{}}", due)
        print(f"copy {copy.number} until day {self.calendar.name(due)}")

    def check_may_borrow(self, member: Member, book: Book) -> None:
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member.debts() > group.limit:
            raise CommandError(f"{member.name} owes {format_amount(member.debts())}")
        if member.items and member.items[0].day + DAYS_TO_PAY < self.calendar.today:
            oldest = member.items[0]
            raise CommandError(
                f"{member.name} owes {format_amount(oldest.left)} "
                f"since day {self.calendar.name(oldest.day)}"
            )
        if any(self.is_late(loan) for loan in member.loans.values()):
            raise CommandError(f"{member.name} has late books")
        if len(member.loans) >= group.most:
            raise CommandError(f"{member.name} has {len(member.loans)} books")

    def take_back(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        loan = self.get_loan(member, book)
        days = self.calendar.open_days_since(loan.due)
        fee = self.late_fee(loan)
        self.end_loan(member, loan, "returned", fee)
        if days == 0:
            print("in time")
        else:
            print(f"late by {days} days, fee {format_amount(fee)}")
        if days > LATE_DAYS_ALLOWED:
            self.impose_block(member, BLOCK_DAYS, book.kind)
        self.release_copy(book, loan.copy)

    def extend(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        loan = self.get_loan(member, book)
        if self.is_late(loan):
            raise CommandError(f"{book.name} is late")
        if book.waiting:
            raise CommandError(f"{len(book.waiting)} members wait for {book.name}")
        if loan.extended >= self.kinds[book.kind].times:
            raise CommandError(f"extended {loan.extended} times already")
        due = self.due_day(book)
        if due <= loan.due:
            raise CommandError(f"day {self.calendar.name(due)} is not later")
        loan.due = due
        loan.extended += 1
        self.note(member, f"extended {book.name} until day {{}}", due)
        print(f"until day {self.calendar.name(due)}")

    def lose(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        loan = self.get_loan(member, book)
        self.end_loan(member, loan, "lost", book.price)
        book.copies.remove(loan.copy)
        print(f"fee {format_amount(book.price)}")
        self.impose_block(member, BLOCK_DAYS, book.kind)

    def reserve(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        self.check_not_blocked(member, book)
        name = member.name
        if book.name in member.loans:
            raise CommandError(f"{name} has {book.name} already")
        if name in book.waiting or book.copy_held_for(name) is not None:
            raise CommandError(f"{name} has reserved {book.name} already")
        if book.first_on_shelf() is not None:
            raise CommandError(f"a copy of {book.name} is free")
        book.waiting.append(name)
        print(f"place {len(book.waiting)}")

    def cancel(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        if member.name in book.waiting:
            book.waiting.remove(member.name)
            return
        copy = book.copy_held_for(member.name)
        if copy is None:
            raise CommandError(f"{member.name} has not reserved {book.name}")
        self.release_copy(book, copy)

    def pay(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        amount = parse_amount(fields[1])
        book = self.get_book(fields[2]).name if len(fields) > 2 else ""
        owed = member.owed_for(book) if book else member.debts()
        purpose = f" for {book}" if book else ""
        if amount > owed:
            raise CommandError(f"{member.name} owes only {format_amount(owed)}{purpose}")
        member.pay_off(amount, book)
        rest = member.forgive_rest()
        self.record("paid", member, book, amount)
        if rest:
            self.record("waived", member, amount=rest)
        self.note(member, f"paid {format_amount(amount)}{purpose}")
        print(f"{member.name} owes {format_amount(member.debts())}")

    def waive(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        if member.owed_for(book.name) == 0:
            raise CommandError(f"{member.name} owes nothing for {book.name}")
        waived = member.waive(book.name)
        self.record("waived", member, book.name, waived)
        amount = format_amount(waived)
        self.note(member, f"waived {amount} for {book.name}")
        print(f"{amount} waived")

    def show_bill(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        if not member.items:
            print("nothing to pay")
            return
        for item in member.items:
            day = self.calendar.name(item.day)
            text = f"day {day}: {format_exact(item.amount)} for {item.book}"
            if item.left < item.amount:
                text += f", {format_exact(item.left)} left"
            print(text)
        print(f"owes {format_exact(member.debts())}")

    # Commands for mistakes

    def undo(self, fields: list[str]) -> None:
        command, state = self.history.undo(self.save())
        self.load(state)
        print(f"undone: {command}")

    def redo(self, fields: list[str]) -> None:
        command, state = self.history.redo(self.save())
        self.load(state)
        print(f"done again: {command}")

    def show_log(self, fields: list[str]) -> None:
        commands = self.history.commands()
        if not commands:
            print("nothing to undo")
        for number, command in enumerate(commands, 1):
            print(f"{number}. {command}")

    # Commands for blocks

    def block(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        kind = self.get_kind(fields[2]).name if len(fields) > 2 else ALL_KINDS
        self.impose_block(member, int(fields[1]), kind)

    def unblock(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        blocks = dict(member.blocks_on(self.calendar.today))
        if len(fields) == 1:
            if not blocks:
                raise CommandError(f"{member.name} is not blocked")
            member.blocks.clear()
            self.note(member, "unblocked")
            return
        kind = self.get_kind(fields[1]).name
        if kind not in blocks:
            raise CommandError(f"{member.name} is not blocked for {kind}")
        del member.blocks[kind]
        self.note(member, f"unblocked for {kind}")

    def show_blocked(self, fields: list[str]) -> None:
        rows = [
            [member.name, kind or "-", self.calendar.name(until), format_amount(member.debts())]
            for member in self.members_by_name()
            for kind, until in member.blocks_on(self.calendar.today)
        ]
        if not rows:
            print("nobody is blocked")
            return
        print_table(["member", "kind", "until", "owes"], rows, 2)

    # Commands that show one thing

    def show_book(self, fields: list[str]) -> None:
        book = self.get_book(fields[0])
        price = format_amount(book.price)
        by = format_authors(book.authors)
        print(f"{book.name}: {book.title}, by {by}, {book.kind}, {price}")
        for copy in book.copies:
            print(f"copy {copy.number}: {self.describe_copy(book, copy)}")
        if book.waiting:
            print(f"waiting: {', '.join(book.waiting)}")
        print(f"lent {book.times_lent} times")

    def describe_copy(self, book: Book, copy: Copy) -> str:
        if copy.held_for != "":
            return f"held for {copy.held_for} until day {self.calendar.name(copy.held_until)}"
        if copy.lent_to == "":
            return "on the shelf"
        loan = self.members[copy.lent_to].loans[book.name]
        late = ", late" if self.is_late(loan) else ""
        return f"lent to {copy.lent_to} until day {self.calendar.name(loan.due)}{late}"

    def show_account(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        first = f"{member.name}, {member.group}, owes {format_amount(member.debts())}"
        for kind, until in member.blocks_on(self.calendar.today):
            first += f", {describe_block(kind, self.calendar.name(until))}"
        print(first)
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due, loan.book.name)):
            due = self.calendar.name(loan.due)
            text = f"{loan.book.name} copy {loan.copy.number} until day {due}"
            if loan.extended > 0:
                text += f", extended {loan.extended} times"
            if self.is_late(loan):
                days = self.calendar.open_days_since(loan.due)
                text += f", late by {days} days, fee {format_amount(self.late_fee(loan))}"
            print(text)
        for book in self.books_by_name():
            copy = book.copy_held_for(member.name)
            if copy is not None:
                print(f"{book.name} is held until day {self.calendar.name(copy.held_until)}")
            elif member.name in book.waiting:
                print(f"{book.name} is reserved, place {book.waiting.index(member.name) + 1}")

    def show_history(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        if not member.history:
            print("no history")
        for day, text, until in member.history:
            if until:
                text = text.format(self.calendar.name(until))
            print(f"day {self.calendar.name(day)}: {text}")

    # Searching

    def find(self, fields: list[str]) -> None:
        found = False
        for book in self.books_by_name():
            if all(book.fits(word) for word in fields):
                found = True
                shelf = book.shelf_count()
                print(
                    f"{book.name}: {book.title}, by {format_authors(book.authors)}, "
                    f"{shelf} of {len(book.copies)} on the shelf"
                )
        if not found:
            print("nothing found")

    def show_author(self, fields: list[str]) -> None:
        author = fields[0]
        books = [book for book in self.books_by_name() if author in book.authors]
        if not books:
            raise CommandError(f"no author {author}")
        for book in books:
            others = [other for other in book.authors if other != author]
            text = f"{book.name}: {book.title}"
            if others:
                text += f", with {format_authors(others)}"
            print(text)
        print(f"{len(books)} books, lent {sum(book.times_lent for book in books)} times")

    def advise(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        points: dict[str, int] = {}
        for other in self.members.values():
            common = len(member.borrowed & other.borrowed)
            if common == 0:
                continue
            for name in other.borrowed - member.borrowed:
                points[name] = points.get(name, 0) + common
        known = {author for name in member.borrowed for author in self.books[name].authors}
        for book in self.books.values():
            shared = len(known.intersection(book.authors))
            if shared and book.name not in member.borrowed:
                points[book.name] = points.get(book.name, 0) + shared
        if not points:
            print("no advice")
        for name in sorted(points, key=lambda name: (-points[name], name))[:3]:
            print(f"{name}: {points[name]}")

    def show_trail(self, fields: list[str]) -> None:
        start = self.get_member(fields[0])
        goal = self.get_member(fields[1])
        members = self.members_by_name()
        chains = {start.name: start.name}
        reached = [start]
        for member in reached:
            if goal.name in chains:
                break
            for book in sorted(member.borrowed):
                for other in members:
                    if other.name not in chains and book in other.borrowed:
                        chains[other.name] = f"{chains[member.name]} > {book} > {other.name}"
                        reached.append(other)
        print(chains.get(goal.name, "no trail"))

    # Tables

    def show_late(self, fields: list[str]) -> None:
        loans: list[Loan] = []
        for member in self.members.values():
            loans.extend(loan for loan in member.loans.values() if self.is_late(loan))
        if not loans:
            print("nothing late")
            return
        loans.sort(key=lambda loan: (loan.due, loan.member, loan.book.name))
        rows: list[list[str]] = []
        all_days = 0
        all_fees = 0
        for loan in loans:
            days = self.calendar.open_days_since(loan.due)
            fee = self.late_fee(loan)
            all_days += days
            all_fees += fee
            rows.append(
                [
                    loan.member,
                    loan.book.name,
                    self.calendar.name(loan.due),
                    str(days),
                    format_amount(fee),
                ]
            )
        rows.append(["total", "", "", str(all_days), format_amount(all_fees)])
        print_table(["member", "book", "due", "days", "fee"], rows, 2)

    def show_shelf(self, fields: list[str]) -> None:
        if not self.books:
            print("no books")
            return
        rows: list[list[str]] = []
        totals = [0, 0, 0, 0, 0]
        for book in self.books_by_name():
            numbers = [
                len(book.copies),
                book.shelf_count(),
                book.lent_count(),
                book.held_count(),
                len(book.waiting),
            ]
            rows.append([book.name] + [str(number) for number in numbers])
            totals = [total + number for total, number in zip(totals, numbers)]
        rows.append(["total"] + [str(total) for total in totals])
        print_table(["book", "copies", "shelf", "lent", "held", "waiting"], rows, 1)

    def show_popular(self, fields: list[str]) -> None:
        books = [book for book in self.books.values() if book.times_lent > 0]
        if not books:
            print("no loans")
            return
        books.sort(key=lambda book: (-book.times_lent, book.name))
        place = 1
        for i, book in enumerate(books):
            if book.times_lent != books[i - 1].times_lent:
                place = i + 1
            if place > int(fields[0]):
                break
            print(f"{place}. {book.name}, {book.times_lent} loans")

    def show_authors(self, fields: list[str]) -> None:
        shelves: dict[str, list[Book]] = {}
        for book in self.books.values():
            for author in book.authors:
                shelves.setdefault(author, []).append(book)
        self.print_loan_table("author", shelves)

    def show_kinds(self, fields: list[str]) -> None:
        shelves: dict[str, list[Book]] = {}
        for book in self.books.values():
            shelves.setdefault(book.kind, []).append(book)
        self.print_loan_table("kind", shelves)

    def print_loan_table(self, title: str, shelves: dict[str, list[Book]]) -> None:
        if not shelves:
            print("no books")
            return
        rows: list[list[str]] = []
        for name in sorted(shelves):
            books = shelves[name]
            copies = sum(len(book.copies) for book in books)
            loans = sum(book.times_lent for book in books)
            over = sum(book.loans_over for book in books)
            days = sum(book.days_lent for book in books)
            rows.append(
                [name, str(len(books)), str(copies), str(loans), format_mean(days, over)]
            )
        print_table([title, "books", "copies", "loans", "mean"], rows, 1)

    def show_report(self, fields: list[str]) -> None:
        first, last = parse_day(fields[1]), parse_day(fields[2])
        if last < first:
            name = self.calendar.name
            raise CommandError(f"day {name(last)} is before day {name(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if fields[0] == "members":
            self.report_members(events)
        else:
            self.report_authors(events)

    def report_members(self, events: list[Event]) -> None:
        if not events:
            print("nothing happened")
            return
        by_member: dict[str, list[Event]] = {}
        for event in events:
            by_member.setdefault(event.member, []).append(event)
        rows = [member_report_row(name, by_member[name]) for name in sorted(by_member)]
        rows.append(member_report_row("total", events))
        titles = ["member", "lent", "returned", "lost", "fees", "paid", "waived", "blocks"]
        print_table(titles, rows, 1)

    def report_authors(self, events: list[Event]) -> None:
        loans: dict[str, int] = {}
        fees: dict[str, Amount] = {}
        all_loans = 0
        all_fees: Amount = 0
        for event in events:
            if event.what == "lent":
                all_loans += 1
                for author in self.books[event.book].authors:
                    loans[author] = loans.get(author, 0) + 1
            elif event.what == "fee":
                all_fees += event.amount
                authors = self.books[event.book].authors
                for author in authors:
                    fees[author] = fees.get(author, 0) + Fraction(event.amount, len(authors))
        if not loans and not fees:
            print("nothing happened")
            return
        rows = [
            [author, str(loans.get(author, 0)), format_amount(fees.get(author, 0))]
            for author in sorted(loans.keys() | fees.keys())
        ]
        rows.append(["total", str(all_loans), format_amount(all_fees)])
        print_table(["author", "loans", "fees"], rows, 1)

    def show_rates(self, fields: list[str]) -> None:
        if not self.kinds:
            print("no kinds")
            return
        groups = [self.groups[name] for name in sorted(self.groups)]
        rows: list[list[str]] = []
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            fees = [kind.fee] + [group.share(kind.fee) for group in groups]
            rows.append(
                [name, str(kind.days), str(kind.times)] + [format_exact(fee) for fee in fees]
            )
        titles = ["kind", "days", "times", "fee"] + [group.name for group in groups]
        print_table(titles, rows, 1)

    def show_money(self, fields: list[str]) -> None:
        if not self.members:
            print("no members")
            return
        rows: list[list[str]] = []
        for name in sorted(self.groups):
            members = [m for m in self.members.values() if m.group == name]
            rows.append(self.money_row(name, members))
        rows.append(self.money_row("total", list(self.members.values())))
        titles = ["group", "members", "fees", "paid", "owed", "waived"]
        if not any(member.waived for member in self.members.values()):
            titles.pop()
            rows = [row[:-1] for row in rows]
        print_table(titles, rows, 1)

    def money_row(self, title: str, members: list[Member]) -> list[str]:
        return [
            title,
            str(len(members)),
            format_amount(sum(member.fees for member in members)),
            format_amount(sum(member.paid for member in members)),
            format_amount(sum(member.debts() for member in members)),
            format_amount(sum(member.waived for member in members)),
        ]


def main() -> None:
    library = Library()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            library.execute(words)
        except CommandError as error:
            print(f"line {number}: {error.message}")


if __name__ == "__main__":
    main()
