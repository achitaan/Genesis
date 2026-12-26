"""Keep the books, members and loans of a library that lends books.

Money is counted exactly, as fractions of hundredths.  Days are numbers, and
are printed in the way that the command dates has chosen.

Library holds the books and members and carries out the commands on them.
Desk stands in front of it and can take commands back and do them again.
"""

import sys
from fractions import Fraction

LAST_DAY = 9999
WEEK = 7
HOLD_DAYS = 3
MAX_NAME = 12
MAX_AMOUNT = 999999
MAX_FEE_DAYS = 99
NO_MONEY = Fraction(0)
NO_AMOUNT = Fraction(-1)  # for a note that has no amount
MAX_AUTHORS = 5
ITEM_DAYS = 30  # an older open item stops a member from borrowing
UNDO_LIMIT = 20
ALL_KINDS = ""  # stands for the block that is for books of every kind
LATE_LIMIT = 10  # a return that is later than this blocks the member
BLOCK_DAYS = 14  # for so long, after a late return or a loss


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


def is_author_list(text: str) -> bool:
    names = text.split("+")
    return len(names) <= MAX_AUTHORS and all(is_name(name) for name in names)


def format_names(names: list[str]) -> str:
    """Write names with commas between them, but "and" before the last one."""
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def parse_amount(text: str) -> int:
    """Return the amount in hundredths, or -1 if the text is not an amount."""
    if is_number(text):
        return int(text) * 100
    if len(text) > 3 and text[-3] == "." and is_number(text[:-3]) and is_number(text[-2:]):
        return int(text[:-3]) * 100 + int(text[-2:])
    return -1


def is_fee(text: str) -> bool:
    """Tell if a text is AMOUNT or AMOUNT/N, a fee for one or for N days."""
    parts = text.split("/")
    if len(parts) > 2 or not 0 <= parse_amount(parts[0]) <= MAX_AMOUNT:
        return False
    return len(parts) == 1 or (is_number(parts[1]) and 1 <= int(parts[1]) <= MAX_FEE_DAYS)


def parse_fee(text: str) -> Fraction:
    """Return the fee for one day of a text that is_fee accepts."""
    parts = text.split("/")
    days = int(parts[1]) if len(parts) > 1 else 1
    return Fraction(parse_amount(parts[0]), days)


def format_amount(amount: Fraction) -> str:
    """Write the whole hundredths of an amount, which is rounded down."""
    whole = amount.numerator // amount.denominator
    return f"{whole // 100}.{whole % 100:02d}"


def format_exact(amount: Fraction) -> str:
    """Write whole hundredths, and behind a + what is left of one hundredth."""
    rest = amount - amount.numerator // amount.denominator
    text = format_amount(amount)
    return f"{text}+{rest}" if rest else text


def parse_day(text: str) -> int:
    """Return the day of a number or of wWEEK.WEEKDAY, or -1 if it is neither."""
    day = -1
    if is_number(text):
        day = int(text)
    elif text.startswith("w"):
        parts = text[1:].split(".")
        if len(parts) == 2 and is_number(parts[0]) and is_number(parts[1]):
            week = int(parts[0])
            weekday = int(parts[1])
            if week >= 1 and 1 <= weekday <= WEEK:
                day = (week - 1) * WEEK + weekday
    return day if 1 <= day <= LAST_DAY else -1


def format_day(day: int, weeks: bool) -> str:
    if weeks:
        return f"w{(day - 1) // WEEK + 1}.{(day - 1) % WEEK + 1}"
    return str(day)


class Field:
    """The form of one field: a name, names of authors, number, amount, day, one of some words, or any text."""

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
        if self.sort == "number":
            return is_number(text) and self.low <= int(text) <= self.high
        if self.sort == "amount":
            return self.low <= parse_amount(text) <= self.high
        if self.sort == "day":
            return parse_day(text) >= 0
        if self.sort == "fee":
            return is_fee(text)
        if self.sort == "choice":
            return text in self.words
        return True


class Form:
    """The fields of a command.

    The last one can be there several times if repeated, and as many of the
    last ones as optional says can be left out.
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
AUTHORS = Field("authors")
DAY = Field("day")
COUNT = Field("number", 1, 99)
AMOUNT = Field("amount", 0, MAX_AMOUNT)
POSITIVE_AMOUNT = Field("amount", 1, MAX_AMOUNT)

FORMS = {
    "kind": Form([NAME, Field("number", 1, 365), Field("number", 0, 9), Field("fee")]),
    "group": Form([NAME, COUNT, Field("number", 0, 100), AMOUNT]),
    "book": Form([NAME, NAME, AUTHORS, POSITIVE_AMOUNT, COUNT, ANY], repeated=True),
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
    "block": Form([NAME, Field("number", 1, 365), NAME], optional=1),
    "unblock": Form([NAME, NAME], optional=1),
    "blocked": Form([]),
    "credit": Form([NAME, NAME]),
    "author": Form([NAME]),
    "waive": Form([NAME, NAME]),
    "bill": Form([NAME]),
    "rates": Form([]),
    "undo": Form([]),
    "redo": Form([]),
    "log": Form([]),
    "report": Form([Field("choice", words="members authors"), DAY, DAY]),
    "dates": Form([Field("choice", words="weeks numbers")]),
}

# The commands of the library that can be taken back.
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
        self.fee = fee


class Group:
    def __init__(self, name: str, most: int, percent: int, limit: Fraction) -> None:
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
    def __init__(self, name: str, kind: str, authors: list[str], price: Fraction, title: str) -> None:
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
        """Tell if a word of a search is in the title or is one of the authors."""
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
    """A fee that is not yet settled."""

    def __init__(self, day: int, book: str, amount: Fraction) -> None:
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


def block_words(kind: str) -> str:
    return "blocked" if kind == ALL_KINDS else f"blocked for {kind}"


class Note:
    """One entry of the history of a member.

    It is kept in parts, because how days are printed can change later.  It
    reads: words, then the amount and tail if there is an amount, then the
    last day if until is not 0.
    """

    def __init__(
        self, day: int, words: str, until: int, amount: Fraction, tail: str
    ) -> None:
        self.day = day
        self.words = words
        self.until = until
        self.amount = amount
        self.tail = tail

    def text(self, weeks: bool) -> str:
        text = f"day {format_day(self.day, weeks)}: {self.words}"
        if self.amount >= 0:
            text += f" {format_amount(self.amount)}{self.tail}"
        if self.until > 0:
            text += f" until day {format_day(self.until, weeks)}"
        return text


def sum_left(items: list[Item]) -> Fraction:
    return sum((item.left for item in items), NO_MONEY)


class Member:
    def __init__(self, name: str, group: str) -> None:
        self.name = name
        self.group = group
        self.loans: dict[str, Loan] = {}
        self.borrowed: set[str] = set()
        self.history: list[Note] = []
        self.items: list[Item] = []  # the open ones, oldest first
        self.fees = NO_MONEY
        self.paid = NO_MONEY
        self.waived = NO_MONEY
        # the last day of each block that has not ended, by kind of books
        self.blocks: dict[str, int] = {}

    def debts(self) -> Fraction:
        return sum_left(self.items)

    def add_fee(self, day: int, book: str, amount: Fraction) -> None:
        self.fees += amount
        if amount > 0:
            self.items.append(Item(day, book, amount))

    def items_for(self, book: str) -> list[Item]:
        return [item for item in self.items if item.book == book]

    def pay_items(self, items: list[Item], amount: Fraction) -> None:
        """Use money for some of the open items, the oldest first."""
        self.paid += amount
        for item in items:
            part = min(amount, item.left)
            item.left -= part
            amount -= part
        self.items = [item for item in self.items if item.left > 0]

    def forgive_rest(self) -> Fraction:
        """Waive all debts if they are less than one hundredth, and return them."""
        debts = self.debts()
        if not 0 < debts < 1:
            return NO_MONEY
        self.waived += debts
        self.items = []
        return debts

    def waive_items(self, book: str) -> Fraction:
        """Take away the open items of a book, and return what was left of them."""
        amount = sum_left(self.items_for(book))
        self.items = [item for item in self.items if item.book != book]
        self.waived += amount
        return amount


class Calendar:
    """Knows the present day and the days on which the library is open."""

    def __init__(self) -> None:
        self.today = 1
        self.closed_weekdays: set[int] = set()
        self.holidays: set[int] = set()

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


# ---------------------------------------------------------------- reports


class Event:
    """Something that happened to a member, for the reports.

    The action is "lent", "returned", "lost", "fee", "paid", "waived" or
    "blocked".  Only some actions have a book or an amount.
    """

    def __init__(self, day: int, member: str, action: str, book: str, amount: Fraction) -> None:
        self.day = day
        self.member = member
        self.action = action
        self.book = book
        self.amount = amount


class Tally:
    """The sums of events for one line of the report on members."""

    def __init__(self) -> None:
        self.lent = 0
        self.returned = 0
        self.lost = 0
        self.blocks = 0
        self.fees = NO_MONEY
        self.paid = NO_MONEY
        self.waived = NO_MONEY

    def add(self, event: Event) -> None:
        if event.action == "lent":
            self.lent += 1
        elif event.action == "returned":
            self.returned += 1
        elif event.action == "lost":
            self.lost += 1
        elif event.action == "blocked":
            self.blocks += 1
        elif event.action == "fee":
            self.fees += event.amount
        elif event.action == "paid":
            self.paid += event.amount
        else:
            self.waived += event.amount

    def row(self, title: str) -> list[str]:
        return [
            title,
            str(self.lent),
            str(self.returned),
            str(self.lost),
            format_amount(self.fees),
            format_amount(self.paid),
            format_amount(self.waived),
            str(self.blocks),
        ]


# ---------------------------------------------------------------- tables


def format_ranges(days: list[int], weeks: bool) -> str:
    """Write rising days, with direct neighbours joined as FIRST-LAST."""
    parts: list[str] = []
    first = days[0]
    last = days[0]
    for day in days[1:] + [0]:
        if day == last + 1:
            last = day
            continue
        text = format_day(first, weeks)
        if last != first:
            text += f"-{format_day(last, weeks)}"
        parts.append(text)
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


# ---------------------------------------------------------------- library


class Library:
    def __init__(self) -> None:
        self.calendar = Calendar()
        self.kinds: dict[str, Kind] = {}
        self.groups: dict[str, Group] = {}
        self.books: dict[str, Book] = {}
        self.members: dict[str, Member] = {}
        self.prefix = ""
        self.weeks = False  # whether days are printed as wWEEK.WEEKDAY
        self.events: list[Event] = []
        self.quiet = False  # whether what commands say is left out
        self.handlers = {
            "kind": self.set_kind,
            "group": self.set_group,
            "book": self.add_book,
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
            "block": self.block,
            "unblock": self.unblock,
            "blocked": self.show_blocked,
            "credit": self.credit,
            "author": self.show_author,
            "waive": self.waive,
            "bill": self.show_bill,
            "rates": self.show_rates,
            "report": self.show_report,
            "dates": self.set_dates,
        }

    def say(self, text: str) -> None:
        if not self.quiet:
            print(text)

    def day_text(self, day: int) -> str:
        return format_day(day, self.weeks)

    def execute(self, words: list[str]) -> None:
        command = words[0]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        FORMS[command].check(words[1:])
        self.handlers[command](words[1:])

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
            raise CommandError(f"closed on day {self.day_text(today)}")

    def check_not_blocked(self, member: Member, book: Book) -> None:
        for kind in [ALL_KINDS, book.kind]:
            if kind in member.blocks:
                until = self.day_text(member.blocks[kind])
                raise CommandError(f"{member.name} is {block_words(kind)} until day {until}")

    # Rules

    def is_late(self, loan: Loan) -> bool:
        return loan.due < self.calendar.today

    def late_fee(self, loan: Loan) -> Fraction:
        """Return the fee for a loan if it ended today."""
        days = self.calendar.open_days_since(loan.due)
        fee = days * self.kinds[loan.book.kind].fee
        percent = self.groups[self.members[loan.member].group].percent
        return min(fee * percent / 100, loan.book.price)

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
        self.say(
            f"{self.prefix}copy {copy.number} of {book.name} held for "
            f"{copy.held_for} until day {self.day_text(copy.held_until)}"
        )

    def end_loan(self, member: Member, loan: Loan, action: str, fee: Fraction) -> None:
        book = loan.book
        del member.loans[book.name]
        book.loans_over += 1
        book.days_lent += self.calendar.today - loan.start
        member.add_fee(self.calendar.today, book.name, fee)
        self.note(member, f"{action} {book.name}")
        self.record(member, action, book.name)
        if fee > 0:
            self.record(member, "fee", book.name, fee)
            self.note(member, "fee", amount=fee, tail=f" for {book.name}")

    def record(
        self, member: Member, action: str, book: str = "", amount: Fraction = NO_MONEY
    ) -> None:
        self.events.append(Event(self.calendar.today, member.name, action, book, amount))

    def note(
        self,
        member: Member,
        words: str,
        until: int = 0,
        amount: Fraction = NO_AMOUNT,
        tail: str = "",
    ) -> None:
        member.history.append(Note(self.calendar.today, words, until, amount, tail))

    # Commands that change the stock, the members and the calendar

    def set_dates(self, fields: list[str]) -> None:
        self.weeks = fields[0] == "weeks"

    def set_kind(self, fields: list[str]) -> None:
        name = fields[0]
        self.kinds[name] = Kind(name, int(fields[1]), int(fields[2]), parse_fee(fields[3]))

    def set_group(self, fields: list[str]) -> None:
        name = fields[0]
        self.groups[name] = Group(name, int(fields[1]), int(fields[2]), Fraction(parse_amount(fields[3])))

    def add_book(self, fields: list[str]) -> None:
        name = fields[0]
        if name in self.books:
            raise CommandError(f"book {name} is there already")
        authors = fields[2].split("+")
        for i, author in enumerate(authors):
            if author in authors[:i]:
                raise CommandError(f"author {author} is there twice")
        kind = self.get_kind(fields[1])
        book = Book(name, kind.name, authors, Fraction(parse_amount(fields[3])), " ".join(fields[5:]))
        for _ in range(int(fields[4])):
            book.add_copy()
        self.books[name] = book

    def credit(self, fields: list[str]) -> None:
        book = self.get_book(fields[0])
        author = fields[1]
        if author in book.authors:
            raise CommandError(f"{author} is an author of {book.name} already")
        if len(book.authors) >= MAX_AUTHORS:
            raise CommandError(f"{book.name} has {MAX_AUTHORS} authors")
        book.authors.append(author)
        self.say(f"{book.name} is by {format_names(book.authors)}")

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

    def set_weekday(self, fields: list[str]) -> None:
        weekday = int(fields[0])
        if fields[1] == "closed":
            self.calendar.close_weekday(weekday)
        else:
            self.calendar.closed_weekdays.discard(weekday)

    def add_holiday(self, fields: list[str]) -> None:
        day = parse_day(fields[0])
        if day < self.calendar.today:
            raise CommandError(f"day {self.day_text(day)} is over")
        self.calendar.holidays.add(day)

    def show_calendar(self, fields: list[str]) -> None:
        days = self.calendar.next_open_days(self.calendar.today, int(fields[0]))
        self.say(f"open: {format_ranges(days, self.weeks)}")

    def go_to_day(self, fields: list[str]) -> None:
        target = parse_day(fields[0])
        if target <= self.calendar.today:
            raise CommandError(f"day {self.day_text(target)} is over")
        books = self.books_by_name()
        members = self.members_by_name()
        while self.calendar.today < target:
            self.calendar.today += 1
            self.prefix = f"day {self.day_text(self.calendar.today)}: "
            self.end_holds(books)
            self.report_new_late(members)
            self.report_ended_blocks(members)
        self.prefix = ""

    def end_holds(self, books: list[Book]) -> None:
        for book in books:
            for copy in book.copies:
                if copy.held_for != "" and copy.held_until < self.calendar.today:
                    self.say(f"{self.prefix}{copy.held_for} did not come for {book.name}")
                    self.release_copy(book, copy)

    def report_new_late(self, members: list[Member]) -> None:
        for member in members:
            for name in sorted(member.loans):
                if member.loans[name].due == self.calendar.today - 1:
                    self.say(f"{self.prefix}{name} of {member.name} is late")

    def report_ended_blocks(self, members: list[Member]) -> None:
        for member in members:
            for kind in sorted(member.blocks):
                if member.blocks[kind] == self.calendar.today - 1:
                    del member.blocks[kind]
                    what = "" if kind == ALL_KINDS else f" for {kind}"
                    self.say(f"{self.prefix}{member.name} is not blocked{what} any more")

    # Commands that block members

    def impose_block(self, member: Member, days: int, kind: str) -> None:
        """Block a member for some days, for one kind of books or for all."""
        until = self.calendar.today + days
        if kind in member.blocks:
            until = max(until, member.blocks[kind])
        member.blocks[kind] = until
        self.say(f"{block_words(kind)} until day {self.day_text(until)}")
        self.note(member, block_words(kind), until=until)
        self.record(member, "blocked")

    def block(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        kind = self.get_kind(fields[2]).name if len(fields) > 2 else ALL_KINDS
        self.impose_block(member, int(fields[1]), kind)

    def unblock(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        if len(fields) > 1:
            kind = self.get_kind(fields[1]).name
            if kind not in member.blocks:
                raise CommandError(f"{member.name} is not blocked for {kind}")
            del member.blocks[kind]
            self.note(member, f"unblocked for {kind}")
        else:
            if not member.blocks:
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
        self.note(member, f"lent {book.name}", until=due)
        self.record(member, "lent", book.name)
        self.say(f"copy {copy.number} until day {self.day_text(due)}")

    def check_may_borrow(self, member: Member, book: Book) -> None:
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member.debts() > group.limit:
            raise CommandError(f"{member.name} owes {format_amount(member.debts())}")
        if member.items and member.items[0].day + ITEM_DAYS < self.calendar.today:
            oldest = member.items[0]
            raise CommandError(
                f"{member.name} owes {format_amount(oldest.left)} "
                f"since day {self.day_text(oldest.day)}"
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
            self.say("in time")
        else:
            self.say(f"late by {days} days, fee {format_amount(fee)}")
        if days > LATE_LIMIT:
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
            raise CommandError(f"day {self.day_text(due)} is not later")
        loan.due = due
        loan.extended += 1
        self.note(member, f"extended {book.name}", until=due)
        self.say(f"until day {self.day_text(due)}")

    def lose(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        loan = self.get_loan(member, book)
        self.end_loan(member, loan, "lost", book.price)
        book.copies.remove(loan.copy)
        self.say(f"fee {format_amount(book.price)}")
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
        self.say(f"place {len(book.waiting)}")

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
        amount = Fraction(parse_amount(fields[1]))
        items = member.items
        purpose = ""
        if len(fields) > 2:
            book = self.get_book(fields[2])
            items = member.items_for(book.name)
            purpose = f" for {book.name}"
        owed = sum_left(items)
        if amount > owed:
            raise CommandError(f"{member.name} owes only {format_amount(owed)}{purpose}")
        member.pay_items(items, amount)
        forgiven = member.forgive_rest()
        self.note(member, "paid", amount=amount, tail=purpose)
        self.record(member, "paid", amount=amount)
        if forgiven > 0:
            self.record(member, "waived", amount=forgiven)
        self.say(f"{member.name} owes {format_amount(member.debts())}")

    def waive(self, fields: list[str]) -> None:
        self.check_open()
        member = self.get_member(fields[0])
        book = self.get_book(fields[1])
        if not member.items_for(book.name):
            raise CommandError(f"{member.name} owes nothing for {book.name}")
        amount = member.waive_items(book.name)
        self.note(member, "waived", amount=amount, tail=f" for {book.name}")
        self.record(member, "waived", book.name, amount)
        self.say(f"{format_amount(amount)} waived")

    # Commands that show one thing

    def show_book(self, fields: list[str]) -> None:
        book = self.get_book(fields[0])
        price = format_amount(book.price)
        self.say(f"{book.name}: {book.title}, by {format_names(book.authors)}, {book.kind}, {price}")
        for copy in book.copies:
            self.say(f"copy {copy.number}: {self.describe_copy(book, copy)}")
        if book.waiting:
            self.say(f"waiting: {', '.join(book.waiting)}")
        self.say(f"lent {book.times_lent} times")

    def describe_copy(self, book: Book, copy: Copy) -> str:
        if copy.held_for != "":
            return f"held for {copy.held_for} until day {self.day_text(copy.held_until)}"
        if copy.lent_to == "":
            return "on the shelf"
        loan = self.members[copy.lent_to].loans[book.name]
        late = ", late" if self.is_late(loan) else ""
        return f"lent to {copy.lent_to} until day {self.day_text(loan.due)}{late}"

    def show_account(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        first = f"{member.name}, {member.group}, owes {format_amount(member.debts())}"
        for kind in sorted(member.blocks):
            until = self.day_text(member.blocks[kind])
            first += f", {block_words(kind)} until day {until}"
        self.say(first)
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due, loan.book.name)):
            due = self.day_text(loan.due)
            text = f"{loan.book.name} copy {loan.copy.number} until day {due}"
            if loan.extended > 0:
                text += f", extended {loan.extended} times"
            if self.is_late(loan):
                days = self.calendar.open_days_since(loan.due)
                text += f", late by {days} days, fee {format_amount(self.late_fee(loan))}"
            self.say(text)
        for book in self.books_by_name():
            copy = book.copy_held_for(member.name)
            if copy is not None:
                self.say(f"{book.name} is held until day {self.day_text(copy.held_until)}")
            elif member.name in book.waiting:
                self.say(f"{book.name} is reserved, place {book.waiting.index(member.name) + 1}")

    def show_history(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        if not member.history:
            self.say("no history")
        for note in member.history:
            self.say(note.text(self.weeks))

    def show_bill(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        if not member.items:
            self.say("nothing to pay")
            return
        for item in member.items:
            day = self.day_text(item.day)
            text = f"day {day}: {format_exact(item.amount)} for {item.book}"
            if item.left < item.amount:
                text += f", {format_exact(item.left)} left"
            self.say(text)
        self.say(f"owes {format_exact(member.debts())}")

    # Searching

    def find(self, fields: list[str]) -> None:
        found = False
        for book in self.books_by_name():
            if all(book.fits(word) for word in fields):
                found = True
                shelf = book.shelf_count()
                self.say(
                    f"{book.name}: {book.title}, by {format_names(book.authors)}, "
                    f"{shelf} of {len(book.copies)} on the shelf"
                )
        if not found:
            self.say("nothing found")

    def show_author(self, fields: list[str]) -> None:
        author = fields[0]
        books = [book for book in self.books_by_name() if author in book.authors]
        if not books:
            raise CommandError(f"no author {author}")
        for book in books:
            text = f"{book.name}: {book.title}"
            others = [name for name in book.authors if name != author]
            if others:
                text += f", with {format_names(others)}"
            self.say(text)
        loans = sum(book.times_lent for book in books)
        self.say(f"{len(books)} books, lent {loans} times")

    def add_author_points(self, member: Member, points: dict[str, int]) -> None:
        """Give each new book a point for each author that the member knows."""
        known: set[str] = set()
        for name in member.borrowed:
            known.update(self.books[name].authors)
        for name, book in self.books.items():
            if name in member.borrowed:
                continue
            shared = sum(1 for author in book.authors if author in known)
            if shared > 0:
                points[name] = points.get(name, 0) + shared

    def advise(self, fields: list[str]) -> None:
        member = self.get_member(fields[0])
        points: dict[str, int] = {}
        for other in self.members.values():
            common = len(member.borrowed & other.borrowed)
            if common == 0:
                continue
            for name in other.borrowed - member.borrowed:
                points[name] = points.get(name, 0) + common
        self.add_author_points(member, points)
        if not points:
            self.say("no advice")
        for name in sorted(points, key=lambda name: (-points[name], name))[:3]:
            self.say(f"{name}: {points[name]}")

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
        self.say(chains.get(goal.name, "no trail"))

    # Tables

    def show_late(self, fields: list[str]) -> None:
        loans: list[Loan] = []
        for member in self.members.values():
            loans.extend(loan for loan in member.loans.values() if self.is_late(loan))
        if not loans:
            self.say("nothing late")
            return
        loans.sort(key=lambda loan: (loan.due, loan.member, loan.book.name))
        rows: list[list[str]] = []
        all_days = 0
        all_fees = NO_MONEY
        for loan in loans:
            days = self.calendar.open_days_since(loan.due)
            fee = self.late_fee(loan)
            all_days += days
            all_fees += fee
            rows.append(
                [loan.member, loan.book.name, self.day_text(loan.due), str(days), format_amount(fee)]
            )
        rows.append(["total", "", "", str(all_days), format_amount(all_fees)])
        print_table(["member", "book", "due", "days", "fee"], rows, 2)

    def show_blocked(self, fields: list[str]) -> None:
        rows: list[list[str]] = []
        for member in self.members_by_name():
            owes = format_amount(member.debts())
            for kind in sorted(member.blocks):
                what = "-" if kind == ALL_KINDS else kind
                rows.append([member.name, what, self.day_text(member.blocks[kind]), owes])
        if not rows:
            self.say("nobody is blocked")
            return
        print_table(["member", "kind", "until", "owes"], rows, 2)

    def show_rates(self, fields: list[str]) -> None:
        if not self.kinds:
            self.say("no kinds")
            return
        groups = [self.groups[name] for name in sorted(self.groups)]
        rows: list[list[str]] = []
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            row = [name, str(kind.days), str(kind.times), format_exact(kind.fee)]
            row.extend([format_exact(kind.fee * group.percent / 100) for group in groups])
            rows.append(row)
        titles = ["kind", "days", "times", "fee"] + [group.name for group in groups]
        print_table(titles, rows, 1)

    # Reports

    def show_report(self, fields: list[str]) -> None:
        first = parse_day(fields[1])
        last = parse_day(fields[2])
        if last < first:
            raise CommandError(f"day {self.day_text(last)} is before day {self.day_text(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if fields[0] == "members":
            self.report_members(events)
        else:
            self.report_authors(events)

    def report_members(self, events: list[Event]) -> None:
        if not events:
            self.say("nothing happened")
            return
        tallies: dict[str, Tally] = {}
        total = Tally()
        for event in events:
            if event.member not in tallies:
                tallies[event.member] = Tally()
            tallies[event.member].add(event)
            total.add(event)
        rows = [tallies[name].row(name) for name in sorted(tallies)]
        rows.append(total.row("total"))
        titles = ["member", "lent", "returned", "lost", "fees", "paid", "waived", "blocks"]
        print_table(titles, rows, 1)

    def report_authors(self, events: list[Event]) -> None:
        """Report loans and fees by the authors that the books have now."""
        loans: dict[str, int] = {}
        fees: dict[str, Fraction] = {}
        all_loans = 0
        all_fees = NO_MONEY
        for event in events:
            if event.action == "lent":
                all_loans += 1
                for author in self.books[event.book].authors:
                    loans[author] = loans.get(author, 0) + 1
            elif event.action == "fee":
                all_fees += event.amount
                authors = self.books[event.book].authors
                for author in authors:
                    fees[author] = fees.get(author, NO_MONEY) + event.amount / len(authors)
        names = sorted(set(loans) | set(fees))
        if not names:
            self.say("nothing happened")
            return
        rows = [
            [name, str(loans.get(name, 0)), format_amount(fees.get(name, NO_MONEY))]
            for name in names
        ]
        rows.append(["total", str(all_loans), format_amount(all_fees)])
        print_table(["author", "loans", "fees"], rows, 1)

    def show_shelf(self, fields: list[str]) -> None:
        if not self.books:
            self.say("no books")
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
            self.say("no loans")
            return
        books.sort(key=lambda book: (-book.times_lent, book.name))
        place = 1
        for i, book in enumerate(books):
            if book.times_lent != books[i - 1].times_lent:
                place = i + 1
            if place > int(fields[0]):
                break
            self.say(f"{place}. {book.name}, {book.times_lent} loans")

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
            self.say("no books")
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

    def show_money(self, fields: list[str]) -> None:
        if not self.members:
            self.say("no members")
            return
        everybody = list(self.members.values())
        with_waived = any(member.waived > 0 for member in everybody)
        rows: list[list[str]] = []
        for name in sorted(self.groups):
            members = [m for m in everybody if m.group == name]
            rows.append(self.money_row(name, members, with_waived))
        rows.append(self.money_row("total", everybody, with_waived))
        titles = ["group", "members", "fees", "paid", "owed"]
        if with_waived:
            titles.append("waived")
        print_table(titles, rows, 1)

    def money_row(self, title: str, members: list[Member], with_waived: bool) -> list[str]:
        row = [
            title,
            str(len(members)),
            format_amount(sum((member.fees for member in members), NO_MONEY)),
            format_amount(sum((member.paid for member in members), NO_MONEY)),
            format_amount(sum((member.debts() for member in members), NO_MONEY)),
        ]
        if with_waived:
            row.append(format_amount(sum((member.waived for member in members), NO_MONEY)))
        return row


# ---------------------------------------------------------------- undo


class Desk:
    """Takes the commands, and can take changing commands back.

    A command is taken back by building the library anew from all changing
    commands before it.  The command day cannot be taken back, so neither can
    any command before it.
    """

    def __init__(self) -> None:
        self.library = Library()
        self.done: list[list[str]] = []  # the changing commands that hold
        self.undone: list[list[str]] = []  # those taken back, the last one at the end
        self.undoable = 0  # how many of the last done ones can be taken back

    def execute(self, words: list[str]) -> None:
        command = words[0]
        if command == "undo" or command == "redo" or command == "log":
            FORMS[command].check(words[1:])
            if command == "undo":
                self.undo()
            elif command == "redo":
                self.redo()
            else:
                self.show_log()
            return
        self.library.execute(words)
        if command in CHANGING:
            self.add_done(words)
            self.undone.clear()

    def add_done(self, words: list[str]) -> None:
        self.done.append(words)
        if words[0] == "day":
            self.undoable = 0
        else:
            self.undoable = min(self.undoable + 1, UNDO_LIMIT)

    def undo(self) -> None:
        if self.done and self.done[-1][0] == "day":
            raise CommandError("the day cannot go back")
        if self.undoable == 0:
            raise CommandError("nothing to undo")
        words = self.done.pop()
        self.undone.append(words)
        self.undoable -= 1
        self.library = Library()
        self.library.quiet = True
        for earlier in self.done:
            self.library.execute(earlier)
        self.library.quiet = False
        print(f"undone: {' '.join(words)}")

    def redo(self) -> None:
        if not self.undone:
            raise CommandError("nothing to redo")
        words = self.undone.pop()
        self.library.quiet = True
        self.library.execute(words)
        self.library.quiet = False
        self.add_done(words)
        print(f"done again: {' '.join(words)}")

    def show_log(self) -> None:
        if self.undoable == 0:
            print("nothing to undo")
        for i in range(self.undoable):
            print(f"{i + 1}. {' '.join(self.done[len(self.done) - 1 - i])}")


def main() -> None:
    desk = Desk()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            desk.execute(words)
        except CommandError as error:
            print(f"line {number}: {error.message}")


if __name__ == "__main__":
    main()
