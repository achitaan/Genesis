"""Keep the books, members and loans of a library that lends books."""

import sys
from collections import deque
from collections.abc import Callable
from copy import deepcopy
from fractions import Fraction
from typing import NamedTuple

LAST_DAY = 9999
WEEK = 7
HOLD_DAYS = 3
MAX_NAME = 12
MAX_AUTHORS = 5
MAX_AMOUNT = 999999
MAX_FEE_DAYS = 99
# A return that is later than this many open days, or a loss, blocks the member
# for the kind of the book.
BLOCK_LATE_DAYS = 10
BLOCK_DAYS = 14
# An amount of money in hundredths; it is exact, so there can be parts of them.
Amount = int | Fraction
UNDO_LIMIT = 20
# The columns of the report on members; True marks those that hold amounts.
MEMBER_COLUMNS = (
    ("lent", False),
    ("returned", False),
    ("lost", False),
    ("fees", True),
    ("paid", True),
    ("waived", True),
    ("blocks", False),
)
# The commands that change something and so can be taken back.
CHANGING = frozenset(
    "kind group book copies remove member weekday holiday day lend return extend "
    "lost reserve cancel pay block unblock credit waive dates".split()
)
CREDIT_DAYS = 30  # an open item that is older stops lending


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


def parse_amount(text: str) -> int:
    """Return the amount in hundredths, or -1 if the text is not an amount."""
    if is_number(text):
        return int(text) * 100
    if len(text) > 3 and text[-3] == "." and is_number(text[:-3]) and is_number(text[-2:]):
        return int(text[:-3]) * 100 + int(text[-2:])
    return -1


def parse_fee(text: str) -> Amount:
    """Return the fee for a day of "AMOUNT" or "AMOUNT/N", or -1 if it is neither."""
    amount_text, slash, days_text = text.partition("/")
    amount = parse_amount(amount_text)
    days = 1
    if slash:
        days = int(days_text) if is_number(days_text) else 0
    if not 0 <= amount <= MAX_AMOUNT or not 1 <= days <= MAX_FEE_DAYS:
        return -1
    return Fraction(amount, days)


def parse_day(text: str) -> int:
    """Return the day of "DAY" or "wWEEK.WEEKDAY", or -1 if it is neither."""
    if is_number(text):
        day = int(text)
    else:
        week, point, weekday = text[1:].partition(".")
        if not (text.startswith("w") and point and is_number(week) and is_number(weekday)):
            return -1
        if int(week) < 1 or not 1 <= int(weekday) <= WEEK:
            return -1
        day = (int(week) - 1) * WEEK + int(weekday)
    return day if 1 <= day <= LAST_DAY else -1


def format_amount(amount: Amount) -> str:
    """Write an amount, rounded down to whole hundredths."""
    whole = int(amount // 1)
    return f"{whole // 100}.{whole % 100:02d}"


def format_exact(amount: Amount) -> str:
    """Write an amount; a part of a hundredth follows behind a +."""
    whole = int(amount // 1)
    text = format_amount(amount)
    if amount != whole:
        text += f"+{amount - whole}"
    return text


def is_author_list(text: str) -> bool:
    names = text.split("+")
    return len(names) <= MAX_AUTHORS and all(is_name(name) for name in names)


def join_names(names: list[str]) -> str:
    """Write one or more names as in "adams, bryce and carr"."""
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


class Field:
    """The form of one field.

    A name, authors, a number, a day, an amount, a fee, one of some words, or any text.
    """

    def __init__(self, sort: str, low: int = 0, high: int = 0, words: str = "") -> None:
        self.sort = sort
        self.low = low
        self.high = high
        self.words = words.split()

    def accepts(self, text: str) -> bool:
        if self.sort == "name":
            return is_name(text)
        if self.sort == "authors":
            return is_author_list(text)
        if self.sort == "day":
            return parse_day(text) >= 0
        if self.sort == "number":
            return is_number(text) and self.low <= int(text) <= self.high
        if self.sort == "amount":
            return self.low <= parse_amount(text) <= self.high
        if self.sort == "fee":
            return parse_fee(text) >= 0
        if self.sort == "choice":
            return text in self.words
        return True


class Form:
    """The fields of a command.

    The last one can be there several times, or the last ones, as many as
    optional says, can be left out.
    """

    def __init__(self, fields: list[Field], repeated: bool = False, optional: int = 0) -> None:
        self.fields = fields
        self.repeated = repeated
        self.optional = optional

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
    "copies": Form([NAME, COUNT]),
    "credit": Form([NAME, NAME]),
    "author": Form([NAME]),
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


# ---------------------------------------------------------------- records


class Kind:
    def __init__(self, name: str, days: int, times: int, fee: Amount) -> None:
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
    def __init__(
        self, name: str, kind: str, authors: list[str], price: int, title: str
    ) -> None:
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

    def is_reserved_by(self, member: str) -> bool:
        """Tell if a member is in the line or a copy is held for him."""
        return member in self.waiting or self.copy_held_for(member) is not None

    def fits(self, wanted: str) -> bool:
        """Tell if a word of a search is in the title or is the author."""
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
    """A fee of which something is left to pay."""

    def __init__(self, day: int, book: str, amount: Amount) -> None:
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Entry(NamedTuple):
    """A line of a history; its days are written when it is printed."""

    day: int
    text: str
    until: int  # a day that is printed behind the text, or 0


class Member:
    def __init__(self, name: str, group: str) -> None:
        self.name = name
        self.group = group
        self.loans: dict[str, Loan] = {}
        self.borrowed: set[str] = set()
        self.history: list[Entry] = []
        self.items: list[Item] = []  # the open ones, the oldest first
        self.fees: Amount = 0
        self.paid = 0
        self.waived: Amount = 0
        # The last day of the latest block for each kind; "" stands for all kinds.
        self.blocks: dict[str, int] = {}

    def blocks_on(self, today: int) -> list[tuple[str, int]]:
        """Return (kind, last day) of the blocks that hold, the one for all first."""
        return [(kind, until) for kind, until in sorted(self.blocks.items()) if until >= today]

    def debts(self, book: str = "") -> Amount:
        """Return what is left to pay, for one book if one is named."""
        return sum(item.left for item in self.items_for(book))

    def items_for(self, book: str) -> list[Item]:
        """Return the open items of a book, or all if no book is named."""
        return [item for item in self.items if book in ("", item.book)]

    def add_fee(self, day: int, book: str, amount: Amount) -> None:
        self.items.append(Item(day, book, amount))
        self.fees += amount

    def pay(self, amount: int, book: str) -> None:
        """Pay the items, the oldest first; amount is not above their debts."""
        self.paid += amount
        for item in self.items_for(book):
            part = min(item.left, amount)
            item.left -= part
            amount -= part
        self.items = [item for item in self.items if item.left > 0]

    def forgive_rest(self) -> Amount:
        """Waive all debts if together they are too small to be paid.

        Returns what was waived, which can be 0.
        """
        rest = self.debts()
        if rest >= 1:
            return 0
        self.waived += rest
        self.items = []
        return rest

    def waive(self, book: str) -> Amount:
        """Take away the items of a book, and return what was left of them."""
        amount = self.debts(book)
        self.waived += amount
        self.items = [item for item in self.items if item.book != book]
        return amount


class Event(NamedTuple):
    """Something that happened to a member, for the reports."""

    day: int
    what: str  # the title of its column in the report on members
    member: str
    book: str  # "" if it is not about one book
    amount: Amount  # 1 for what is only counted


class Calendar:
    """Knows the present day and the days on which the library is open."""

    def __init__(self) -> None:
        self.today = 1
        self.weeks = False  # whether days are written as wWEEK.WEEKDAY
        self.closed_weekdays: set[int] = set()
        self.holidays: set[int] = set()

    def name(self, day: int) -> str:
        """Write a day as it is printed now."""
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


def describe_block(kind: str, until: str) -> str:
    """Return "blocked until day DAY", with "for KIND" if it is for one kind."""
    of_kind = f" for {kind}" if kind else ""
    return f"blocked{of_kind} until day {until}"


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


# ---------------------------------------------------------------- undo


# All records of a library: the calendar, kinds, groups, books, members and events.
State = tuple[
    Calendar, dict[str, Kind], dict[str, Group], dict[str, Book], dict[str, Member], list[Event]
]


def is_day_command(command: str) -> bool:
    return command.split()[0] == "day"


class Journal:
    """Remembers commands, each with the state on the other side of it."""

    def __init__(self) -> None:
        # With the state before the command; the latest one is at the end.
        self.done: deque[tuple[str, State]] = deque(maxlen=UNDO_LIMIT)
        # With the state after the command; the one taken back last is at the end.
        self.undone: list[tuple[str, State]] = []
        # Whether the latest command that fell out of done was a day.
        self.day_before = False

    def record(self, command: str, before: State) -> None:
        """Remember a new command; what was taken back is forgotten."""
        if len(self.done) == self.done.maxlen:
            self.day_before = is_day_command(self.done[0][0])
        self.done.append((command, before))
        self.undone.clear()

    def undo(self, current: State) -> tuple[str, State]:
        """Return the command to take back and the state before it."""
        if is_day_command(self.done[-1][0]) if self.done else self.day_before:
            raise CommandError("the day cannot go back")
        if not self.done:
            raise CommandError("nothing to undo")
        command, before = self.done.pop()
        self.undone.append((command, current))
        return command, before

    def can_undo(self) -> list[str]:
        """Return the commands that can be taken back, the latest one first."""
        found: list[str] = []
        for command, _ in reversed(self.done):
            if is_day_command(command):
                break
            found.append(command)
        return found

    def redo(self, current: State) -> tuple[str, State]:
        """Return the command to do again and the state after it."""
        if not self.undone:
            raise CommandError("nothing to redo")
        command, after = self.undone.pop()
        self.done.append((command, current))
        return command, after


# ---------------------------------------------------------------- library


class Library:
    def __init__(self) -> None:
        self.calendar = Calendar()
        self.kinds: dict[str, Kind] = {}
        self.groups: dict[str, Group] = {}
        self.books: dict[str, Book] = {}
        self.members: dict[str, Member] = {}
        self.events: list[Event] = []
        self.prefix = ""
        self.journal = Journal()
        self.handlers = {
            "kind": self.set_kind,
            "group": self.set_group,
            "book": self.add_book,
            "copies": self.add_copies,
            "credit": self.credit,
            "author": self.show_author,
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
            "dates": self.set_dates,
            "report": self.report,
            "undo": self.undo,
            "redo": self.redo,
            "log": self.show_log,
        }

    def execute(self, words: list[str]) -> None:
        command = words[0]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        FORMS[command].check(words[1:])
        if command not in CHANGING:
            self.handlers[command](words[1:])
            return
        before = deepcopy(self.get_state())
        self.handlers[command](words[1:])
        self.journal.record(" ".join(words), before)

    # Taking back

    def get_state(self) -> State:
        return (
            self.calendar,
            self.kinds,
            self.groups,
            self.books,
            self.members,
            self.events,
        )

    def set_state(self, state: State) -> None:
        (
            self.calendar,
            self.kinds,
            self.groups,
            self.books,
            self.members,
            self.events,
        ) = state

    def undo(self, fields: list[str]) -> None:
        command, state = self.journal.undo(self.get_state())
        self.set_state(state)
        print(f"undone: {command}")

    def redo(self, fields: list[str]) -> None:
        command, state = self.journal.redo(self.get_state())
        self.set_state(state)
        print(f"done again: {command}")

    def show_log(self, fields: list[str]) -> None:
        commands = self.journal.can_undo()
        if not commands:
            print("nothing to undo")
        for number, command in enumerate(commands, 1):
            print(f"{number}. {command}")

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

    def is_late(self, loan: Loan) -> bool:
        return loan.due < self.calendar.today

    def late_fee(self, loan: Loan) -> Amount:
        """Return the fee for a loan if it ended today."""
        days = self.calendar.open_days_since(loan.due)
        group = self.groups[self.members[loan.member].group]
        fee = days * self.group_fee(self.kinds[loan.book.kind], group)
        return min(fee, loan.book.price)

    def group_fee(self, kind: Kind, group: Group) -> Amount:
        """Return the fee for one open day for the members of a group."""
        return Fraction(kind.fee * group.percent, 100)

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

    def give_up_reservation(self, book: Book, member: str) -> None:
        """Take a member out of the line, or free the copy held for him."""
        if member in book.waiting:
            book.waiting.remove(member)
            return
        copy = book.copy_held_for(member)
        if copy is not None:
            self.release_copy(book, copy)

    def check_not_blocked(self, member: Member, book: Book) -> None:
        blocks = dict(member.blocks_on(self.calendar.today))
        for kind in ("", book.kind):
            if kind in blocks:
                until = self.calendar.name(blocks[kind])
                raise CommandError(f"{member.name} is {describe_block(kind, until)}")

    def end_loan(self, member: Member, loan: Loan, action: str, fee: Amount) -> None:
        book = loan.book
        del member.loans[book.name]
        book.loans_over += 1
        book.days_lent += self.calendar.today - loan.start
        self.note(member, f"{action} {book.name}")
        self.record(action, member, book.name)
        if fee > 0:
            self.record("fees", member, book.name, fee)
            member.add_fee(self.calendar.today, book.name, fee)
            self.note(member, f"fee {format_amount(fee)} for {book.name}")

    def record(self, what: str, member: Member, book: str = "", amount: Amount = 1) -> None:
        self.events.append(Event(self.calendar.today, what, member.name, book, amount))

    def note(self, member: Member, text: str, until: int = 0) -> None:
        member.history.append(Entry(self.calendar.today, text, until))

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

    def add_copies(self, fields: list[str]) -> None:
        book = self.get_book(fields[0])
        for _ in range(int(fields[1])):
            self.release_copy(book, book.add_copy())

    def credit(self, fields: list[str]) -> None:
        book = self.get_book(fields[0])
        author = fields[1]
        if author in book.authors:
            raise CommandError(f"{author} is an author of {book.name} already")
        if len(book.authors) >= MAX_AUTHORS:
            raise CommandError(f"{book.name} has {MAX_AUTHORS} authors")
        book.authors.append(author)
        print(f"{book.name} is by {join_names(book.authors)}")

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

    def set_dates(self, fields: list[str]) -> None:
        self.calendar.weeks = fields[0] == "weeks"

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
                    of_kind = f" for {kind}" if kind else ""
                    print(f"{self.prefix}{member.name} is not blocked{of_kind} any more")

    # Commands that block members

    def block(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        kind = self.get_kind(fields[2]).name if len(fields) > 2 else ""
        self.add_block(member, kind, int(fields[1]))

    def add_block(self, member: Member, kind: str, days: int) -> None:
        """Block a member for a kind, or for all kinds if kind is ""."""
        until = self.calendar.today + days
        until = max(member.blocks.get(kind, 0), until)
        member.blocks[kind] = until
        print(describe_block(kind, self.calendar.name(until)))
        of_kind = f" for {kind}" if kind else ""
        self.note(member, f"blocked{of_kind}", until)
        self.record("blocks", member)

    def unblock(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        kind = self.get_kind(fields[1]).name if len(fields) > 1 else ""
        blocks = dict(member.blocks_on(self.calendar.today))
        if kind:
            if kind not in blocks:
                raise CommandError(f"{member.name} is not blocked for {kind}")
            del member.blocks[kind]
            self.note(member, f"unblocked for {kind}")
        else:
            if not blocks:
                raise CommandError(f"{member.name} is not blocked")
            member.blocks.clear()
            self.note(member, "unblocked")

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
        self.note(member, f"lent {book.name}", due)
        self.record("lent", member, book.name)
        print(f"copy {copy.number} until day {self.calendar.name(due)}")

    def check_may_borrow(self, member: Member, book: Book) -> None:
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member.debts() > group.limit:
            raise CommandError(f"{member.name} owes {format_amount(member.debts())}")
        if member.items and member.items[0].day + CREDIT_DAYS < self.calendar.today:
            oldest = member.items[0]
            raise CommandError(
                f"{member.name} owes {format_amount(oldest.left)} since day {self.calendar.name(oldest.day)}"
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
        if days > BLOCK_LATE_DAYS:
            self.add_block(member, book.kind, BLOCK_DAYS)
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
        self.note(member, f"extended {book.name}", due)
        print(f"until day {self.calendar.name(due)}")

    def lose(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        loan = self.get_loan(member, book)
        self.end_loan(member, loan, "lost", book.price)
        book.copies.remove(loan.copy)
        print(f"fee {format_amount(book.price)}")
        self.add_block(member, book.kind, BLOCK_DAYS)

    def reserve(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        self.check_not_blocked(member, book)
        name = member.name
        if book.name in member.loans:
            raise CommandError(f"{name} has {book.name} already")
        if book.is_reserved_by(name):
            raise CommandError(f"{name} has reserved {book.name} already")
        if book.first_on_shelf() is not None:
            raise CommandError(f"a copy of {book.name} is free")
        book.waiting.append(name)
        print(f"place {len(book.waiting)}")

    def cancel(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        if not book.is_reserved_by(member.name):
            raise CommandError(f"{member.name} has not reserved {book.name}")
        self.give_up_reservation(book, member.name)

    def pay(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        amount = parse_amount(fields[1])
        book = self.get_book(fields[2]).name if len(fields) > 2 else ""
        of_book = f" for {book}" if book else ""
        owed = member.debts(book)
        if amount > owed:
            raise CommandError(f"{member.name} owes only {format_amount(owed)}{of_book}")
        member.pay(amount, book)
        self.note(member, f"paid {format_amount(amount)}{of_book}")
        self.record("paid", member, book, amount)
        rest = member.forgive_rest()
        if rest:
            self.record("waived", member, amount=rest)
        print(f"{member.name} owes {format_amount(member.debts())}")

    def waive(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        if not member.items_for(book.name):
            raise CommandError(f"{member.name} owes nothing for {book.name}")
        waived = member.waive(book.name)
        self.record("waived", member, book.name, waived)
        amount = format_amount(waived)
        self.note(member, f"waived {amount} for {book.name}")
        print(f"{amount} waived")

    # Commands that show one thing

    def show_book(self, fields: list[str]) -> None:
        book = self.get_book(fields[0])
        price = format_amount(book.price)
        by = join_names(book.authors)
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
        text = f"{member.name}, {member.group}, owes {format_amount(member.debts())}"
        for kind, until in member.blocks_on(self.calendar.today):
            text += f", {describe_block(kind, self.calendar.name(until))}"
        print(text)
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due, loan.book.name)):
            text = f"{loan.book.name} copy {loan.copy.number} until day {self.calendar.name(loan.due)}"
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

    def show_history(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        if not member.history:
            print("no history")
        for entry in member.history:
            text = entry.text
            if entry.until:
                text += f" until day {self.calendar.name(entry.until)}"
            print(f"day {self.calendar.name(entry.day)}: {text}")

    # Searching

    def find(self, fields: list[str]) -> None:
        found = False
        for book in self.books_by_name():
            if all(book.fits(word) for word in fields):
                found = True
                shelf = book.shelf_count()
                print(
                    f"{book.name}: {book.title}, by {join_names(book.authors)}, "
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
            others = [name for name in book.authors if name != author]
            with_others = f", with {join_names(others)}" if others else ""
            print(f"{book.name}: {book.title}{with_others}")
        loans = sum(book.times_lent for book in books)
        print(f"{len(books)} books, lent {loans} times")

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
        for name, book in self.books.items():
            shared = len(known.intersection(book.authors))
            if shared and name not in member.borrowed:
                points[name] = points.get(name, 0) + shared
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

    # Reports

    def report(self, fields: list[str]) -> None:
        first = parse_day(fields[1])
        last = parse_day(fields[2])
        if last < first:
            name = self.calendar.name
            raise CommandError(f"day {name(last)} is before day {name(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if fields[0] == "members":
            self.report_members(events)
        else:
            self.report_authors(events)

    def report_members(self, events: list[Event]) -> None:
        titles = [title for title, _ in MEMBER_COLUMNS]
        sums: dict[str, dict[str, Amount]] = {}
        totals: dict[str, Amount] = dict.fromkeys(titles, 0)
        for event in events:
            own = sums.setdefault(event.member, dict.fromkeys(titles, 0))
            own[event.what] += event.amount
            totals[event.what] += event.amount
        if not sums:
            print("nothing happened")
            return
        rows: list[list[str]] = []
        for name, values in [(name, sums[name]) for name in sorted(sums)] + [("total", totals)]:
            cells = [
                format_amount(values[title]) if is_amount else str(values[title])
                for title, is_amount in MEMBER_COLUMNS
            ]
            rows.append([name] + cells)
        print_table(["member"] + titles, rows, 1)

    def report_authors(self, events: list[Event]) -> None:
        loans: dict[str, int] = {}
        fees: dict[str, Amount] = {}
        all_loans = 0
        all_fees: Amount = 0
        for event in events:
            if event.what not in ("lent", "fees"):
                continue
            authors = self.books[event.book].authors
            for author in authors:
                loans.setdefault(author, 0)
                fees.setdefault(author, 0)
                if event.what == "lent":
                    loans[author] += 1
                else:
                    fees[author] += Fraction(event.amount) / len(authors)
            if event.what == "lent":
                all_loans += 1
            else:
                all_fees += event.amount
        if not loans:
            print("nothing happened")
            return
        rows = [
            [author, str(loans[author]), format_amount(fees[author])] for author in sorted(loans)
        ]
        rows.append(["total", str(all_loans), format_amount(all_fees)])
        print_table(["author", "loans", "fees"], rows, 1)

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
                [loan.member, loan.book.name, self.calendar.name(loan.due), str(days), format_amount(fee)]
            )
        rows.append(["total", "", "", str(all_days), format_amount(all_fees)])
        print_table(["member", "book", "due", "days", "fee"], rows, 2)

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

    def show_rates(self, fields: list[str]) -> None:
        if not self.kinds:
            print("no kinds")
            return
        groups = [self.groups[name] for name in sorted(self.groups)]
        rows: list[list[str]] = []
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            fees = [kind.fee] + [self.group_fee(kind, group) for group in groups]
            row = [name, str(kind.days), str(kind.times)]
            rows.append(row + [format_exact(fee) for fee in fees])
        titles = ["kind", "days", "times", "fee"] + [group.name for group in groups]
        print_table(titles, rows, 1)

    def show_money(self, fields: list[str]) -> None:
        if not self.members:
            print("no members")
            return
        titles = ["group", "members", "fees", "paid", "owed"]
        rows: list[list[str]] = []
        for name in sorted(self.groups):
            members = [m for m in self.members.values() if m.group == name]
            rows.append(self.money_row(name, members))
        everybody = list(self.members.values())
        rows.append(self.money_row("total", everybody))
        if any(member.waived for member in everybody):
            titles.append("waived")
        print_table(titles, [row[: len(titles)] for row in rows], 1)

    def money_row(self, title: str, members: list[Member]) -> list[str]:
        sums = [
            sum(member.fees for member in members),
            sum(member.paid for member in members),
            sum(member.debts() for member in members),
            sum(member.waived for member in members),
        ]
        return [title, str(len(members))] + [format_amount(amount) for amount in sums]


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
