"""Keep the books, members and loans of a library."""
import re
import sys
from fractions import Fraction

KEEP = 3      # open days for which a copy is held
AUTHORS = 5   # most authors of one book
PATIENCE = 30 # days for which a member can owe something and still borrow
STEPS = 20    # commands that can be taken back
TOO_LATE = 10 # open days that a loan can be late without a block
PENALTY = 14  # days of a block that comes by itself


class Problem(Exception):
    pass


def money(cents):
    return "%d.%02d" % divmod(int(cents), 100)


def exact(cents):
    """An amount, with the part of a hundredth that is left over."""
    return money(cents) + ("+%s" % (cents % 1) if cents % 1 else "")


def join(items):
    return ", ".join(map(str, items))


def listed(names):
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


class Kind:
    def __init__(self, days, times, fee):
        self.days, self.times, self.fee = days, times, fee


class Group:
    def __init__(self, most, percent, limit):
        self.most, self.percent, self.limit = most, percent, limit


class Copy:
    def __init__(self, book, number):
        self.book, self.number = book, number
        self.loan = None
        self.holder = None     # the member for whom it is held
        self.until = 0


class Book:
    def __init__(self, name, kind, authors, price, title):
        self.name, self.kind, self.authors, self.price, self.title = name, kind, authors, price, title
        self.copies = []
        self.next_number = 1
        self.waiting = []
        self.loans = 0
        self.days = []         # how long the finished loans took

    def add(self, count):
        new = [Copy(self, self.next_number + k) for k in range(count)]
        self.copies += new
        self.next_number += count
        return new

    def on_shelf(self):
        return [copy for copy in self.copies if not copy.loan and not copy.holder]

    def held_for(self, member):
        for copy in self.copies:
            if copy.holder is member:
                return copy
        return None


class Loan:
    def __init__(self, member, copy, day, due):
        self.member, self.copy, self.day, self.due = member, copy, day, due
        self.extended = 0


class Item:
    """Something a member has to pay for a book."""
    def __init__(self, day, title, amount):
        self.day, self.title, self.amount, self.left = day, title, amount, amount


class Member:
    def __init__(self, name, group):
        self.name, self.group = name, group
        self.loans = {}        # by the name of the book
        self.read = {}         # books that were ever lent, in order
        self.items = []        # what he has to pay, the oldest first
        self.charged = self.paid = self.waived = 0
        self.events = []
        self.deeds = []        # (day, what, amount or 1, book or None) for the reports
        self.blocks = {}       # the last day of each block, by kind, "" for all kinds

    def owes(self, title=None):
        return sum(item.left for item in self.items if title in (None, item.title))

    @property
    def debt(self):
        return self.owes()

    def settle(self, cents, title=None):
        """Takes the money off the oldest items, or only off those for one book."""
        for item in self.items:
            if title in (None, item.title):
                part = min(cents, item.left)
                item.left -= part
                cents -= part
        self.items = [item for item in self.items if item.left]


def number(low, high):
    return lambda field: int(field) if re.fullmatch("[0-9]+", field) and low <= int(field) <= high else None


def name(field):
    return field if re.fullmatch("[a-z][a-z0-9-]{0,11}", field) else None


def authors(field):
    names = field.split("+")
    return names if len(names) <= AUTHORS and all(map(name, names)) else None


def amount(low):
    def read(field):
        if not re.fullmatch(r"[0-9]+(\.[0-9][0-9])?", field):
            return None
        whole, _, rest = field.partition(".")
        value = 100 * int(whole) + int(rest or 0)
        return value if low <= value <= 999999 else None
    return read


def rate(field):
    """A fee for one day, or AMOUNT/DAYS."""
    whole, slash, days = field.partition("/")
    cents, days = amount(0)(whole), number(1, 99)(days) if slash else 1
    return None if cents is None or days is None else Fraction(cents, days)


def word_of(*words):
    return lambda field: field if field in words else None


def day_field(field):
    """A number, or wWEEK.WEEKDAY."""
    match = re.fullmatch(r"w([0-9]+)\.([0-9]+)", field)
    if not match:
        return number(1, 9999)(field)
    week, day = map(int, match.groups())
    return number(1, 9999)(str(7 * week - 7 + day)) if week and 1 <= day <= 7 else None


DAY = day_field
FORMS = {
    "kind": (name, number(1, 365), number(0, 9), rate), "group": (name, number(1, 99), number(0, 100), amount(0)),
    "book": (name, name, authors, amount(1), number(1, 99), None), "member": (name, name), "copies": (name, number(1, 99)),
    "remove": (name, number(1, 9999)), "holiday": (DAY,), "weekday": (number(1, 7), word_of("open", "closed")), "day": (DAY,),
    "lend": (name, name), "return": (name, name), "extend": (name, name), "lost": (name, name), "reserve": (name, name),
    "cancel": (name, name), "pay": (name, amount(1)), "look": (name,), "account": (name,), "history": (name,), "late": (),
    "shelf": (), "popular": (number(1, 99),), "authors": (), "kinds": (), "money": (), "find": (None,), "calendar": (number(1, 99),),
    "advise": (name,), "trail": (name, name), "block": (name, number(1, 365)), "unblock": (name,), "blocked": (),
    "author": (name,), "credit": (name, name), "bill": (name,), "waive": (name, name),
}
FORMS.update({"undo": (), "redo": (), "log": (), "rates": (), "report": (word_of("members", "authors"), DAY, DAY)})
FORMS["dates"] = (word_of("weeks", "numbers"),)
DEEDS = ("lent", "returned", "lost", "fees", "paid", "waived", "blocks")
CHANGING = ("kind group book copies remove member weekday holiday day lend return extend lost reserve cancel pay "
            "block unblock credit waive dates").split()
OPTIONAL = {"pay": (name,), "block": (name,), "unblock": (name,)}


class Library:
    def __init__(self):
        self.out = []
        self.done = []         # all changing commands that have not been taken back
        self.undone = []       # those taken back that can be done again
        self.steps = 0         # how many of the done ones can be taken back
        self.reset()

    def reset(self):
        self.kinds, self.groups, self.books, self.members = {}, {}, {}, {}
        self.day = 1
        self.weeks = False     # whether days are printed as week and weekday
        self.closed = set()
        self.holidays = set()

    def date(self, day):
        return "w%d.%d" % ((day - 1) // 7 + 1, (day - 1) % 7 + 1) if self.weeks else str(day)

    def say(self, text):
        self.out.append(text)

    def run(self, text):
        for line, raw in enumerate(text.split("\n"), 1):
            words = raw.split()
            if not words or words[0][0] == "#":
                continue
            try:
                self.command(words)
                if words[0] in CHANGING:
                    self.done.append(words)
                    self.undone = []
                    self.steps = min(self.steps + 1, STEPS) if words[0] != "day" else 0
            except Problem as problem:
                self.say("line %d: %s" % (line, problem))

    def command(self, words):
        word, fields = words[0], words[1:]
        if word not in FORMS:
            raise Problem("unknown command " + word)
        form = FORMS[word]
        if len(fields) > len(form):
            form += OPTIONAL.get(word, ())
        if len(fields) < len(form) or (len(fields) > len(form) and form[-1:] != (None,)):
            raise Problem("wrong number of fields")
        values = []
        for field, read in zip(fields, form):
            value = field if read is None else read(field)
            if value is None:
                raise Problem("bad field " + field)
            values.append(value)
        getattr(self, "do_" + word)(*values, *fields[len(form):])

    # ------------------------------------------------------------ help
    @staticmethod
    def known(things, kind, title):
        if title not in things:
            raise Problem("no %s %s" % (kind, title))
        return things[title]

    def both(self, member, book, desk=True):
        if desk:
            self.at_desk()
        return self.known(self.members, "member", member), self.known(self.books, "book", book)

    def is_open(self, day):
        return (day - 1) % 7 + 1 not in self.closed and day not in self.holidays

    def open_from(self, day):
        while not self.is_open(day):
            day += 1
        return day

    def at_desk(self):
        if not self.is_open(self.day):
            raise Problem("closed on day " + self.date(self.day))

    def blocks(self, member):
        """The blocks that hold now, the one for all kinds first."""
        return [(kind, until) for kind, until in sorted(member.blocks.items()) if until >= self.day]

    def not_blocked(self, member, book):
        for kind, until in self.blocks(member):
            if kind in ("", book.kind):
                raise Problem("%s is %s" % (member.name, self.block_text(kind, until)))

    @staticmethod
    def for_kind(kind):
        return " for " + kind if kind else ""

    def block_text(self, kind, until):
        return "blocked%s until day %s" % (self.for_kind(kind), self.date(until))

    def block(self, member, days, kind):
        until = max(member.blocks.get(kind, 0), self.day + days)
        member.blocks[kind] = until
        self.event(member, "blocked%s until day " % self.for_kind(kind), until)
        self.deed(member, "blocks")
        self.say(self.block_text(kind, until))

    def event(self, member, text, until=None):
        """What a member did; until is a day to be printed at the end."""
        member.events.append((self.day, text, until))

    def deed(self, member, what, value=1, book=None):
        member.deeds.append((self.day, what, value, book))

    def by_name(self, things):
        return [things[title] for title in sorted(things)]

    def loan(self, member, book):
        if book.name not in member.loans:
            raise Problem("%s does not have %s" % (member.name, book.name))
        return member.loans[book.name]

    def late_fee(self, loan):
        """Open days after the due day, and the fee for them."""
        book = loan.copy.book
        days = sum(self.is_open(day) for day in range(loan.due + 1, self.day + 1))
        return days, min(days * self.daily(self.kinds[book.kind], self.groups[loan.member.group]), book.price)

    @staticmethod
    def daily(kind, group):
        return kind.fee * group.percent / 100

    def charge(self, member, fee, text):
        if fee:
            member.items.append(Item(self.day, text, fee))
            member.charged += fee
            self.deed(member, "fees", fee, self.books[text])
            self.event(member, "fee %s for %s" % (money(fee), text))

    def all_loans(self):
        return [loan for member in self.by_name(self.members) for _, loan in sorted(member.loans.items())]

    def offer(self, copy, start=""):
        """A copy has become free: it is held for the first one who waits."""
        copy.loan = copy.holder = None
        if copy.book.waiting:
            copy.holder = copy.book.waiting.pop(0)
            day = self.day
            for _ in range(KEEP):
                day = self.open_from(day + 1)
            copy.until = day
            self.say("%scopy %d of %s held for %s until day %s" % (start, copy.number, copy.book.name, copy.holder.name, self.date(day)))

    # -------------------------------------------------------- taking back
    def silently(self, commands):
        out, self.out = self.out, []
        for words in commands:
            self.command(words)
        self.out = out

    def do_undo(self):
        if self.done and self.done[-1][0] == "day":
            raise Problem("the day cannot go back")
        if not self.steps:
            raise Problem("nothing to undo")
        self.steps -= 1
        self.undone.append(self.done.pop())
        self.reset()
        self.silently(self.done)
        self.say("undone: " + " ".join(self.undone[-1]))

    def do_redo(self):
        if not self.undone:
            raise Problem("nothing to redo")
        self.steps += 1
        self.done.append(self.undone.pop())
        self.silently(self.done[-1:])
        self.say("done again: " + " ".join(self.done[-1]))

    def do_log(self):
        for k in range(1, self.steps + 1):
            self.say("%d. %s" % (k, " ".join(self.done[-k])))
        if not self.steps:
            self.say("nothing to undo")

    # ------------------------------------------------------ what is there
    def do_kind(self, title, days, times, fee):
        self.kinds[title] = Kind(days, times, fee)

    def do_group(self, title, most, percent, limit):
        self.groups[title] = Group(most, percent, limit)

    def do_book(self, title, kind, authors, price, copies, *words):
        if title in self.books:
            raise Problem("book %s is there already" % title)
        for k, author in enumerate(authors):
            if author in authors[:k]:
                raise Problem("author %s is there twice" % author)
        self.known(self.kinds, "kind", kind)
        self.books[title] = Book(title, kind, authors, price, " ".join(words))
        self.books[title].add(copies)

    def do_credit(self, title, author):
        book = self.known(self.books, "book", title)
        if author in book.authors:
            raise Problem("%s is an author of %s already" % (author, title))
        if len(book.authors) >= AUTHORS:
            raise Problem("%s has %d authors" % (title, AUTHORS))
        book.authors.append(author)
        self.say("%s is by %s" % (title, listed(book.authors)))

    def do_member(self, title, group):
        self.known(self.groups, "group", group)
        if title in self.members:
            self.members[title].group = group
        else:
            self.members[title] = Member(title, group)

    def do_copies(self, title, count):
        for copy in self.known(self.books, "book", title).add(count):
            self.offer(copy)

    def do_remove(self, title, which):
        book = self.known(self.books, "book", title)
        for copy in book.copies:
            if copy.number == which:
                if copy not in book.on_shelf():
                    raise Problem("copy %d is not on the shelf" % which)
                book.copies.remove(copy)
                return
        raise Problem("no copy %d of %s" % (which, title))

    # ------------------------------------------------------------ time
    def do_dates(self, word):
        self.weeks = word == "weeks"

    def do_holiday(self, day):
        if day < self.day:
            raise Problem("day %s is over" % self.date(day))
        self.holidays.add(day)

    def do_weekday(self, which, word):
        if word == "open":
            self.closed.discard(which)
        elif len(self.closed | {which}) == 7:
            raise Problem("no weekday would be open")
        else:
            self.closed.add(which)

    def do_day(self, day):
        if day <= self.day:
            raise Problem("day %s is over" % self.date(day))
        while self.day < day:
            self.day += 1
            start = "day %s: " % self.date(self.day)
            for book in self.by_name(self.books):
                for copy in book.copies:
                    if copy.holder and copy.until < self.day:
                        self.say("%s%s did not come for %s" % (start, copy.holder.name, book.name))
                        self.offer(copy, start)
            for loan in self.all_loans():
                if loan.due + 1 == self.day:
                    self.say("%s%s of %s is late" % (start, loan.copy.book.name, loan.member.name))
            for member in self.by_name(self.members):
                for kind, until in sorted(member.blocks.items()):
                    if until + 1 == self.day:
                        self.say("%s%s is not blocked%s any more" % (start, member.name, self.for_kind(kind)))

    def do_calendar(self, count):
        days, day = [], self.day
        for _ in range(count):
            days.append(self.open_from(day))
            day = days[-1] + 1
        runs = []
        for day in days:
            if runs and runs[-1][1] == day - 1:
                runs[-1][1] = day
            else:
                runs.append([day, day])
        self.say("open: " + join("-".join(map(self.date, run if run[0] < run[1] else run[:1])) for run in runs))

    # --------------------------------------------------------- the desk
    def do_lend(self, who, title):
        member, book = self.both(who, title)
        self.not_blocked(member, book)
        group = self.groups[member.group]
        if title in member.loans:
            raise Problem("%s has %s already" % (who, title))
        if member.debt > group.limit:
            raise Problem("%s owes %s" % (who, money(member.debt)))
        if member.items and member.items[0].day + PATIENCE < self.day:
            raise Problem("%s owes %s since day %s" % (who, money(member.items[0].left), self.date(member.items[0].day)))
        if any(loan.due < self.day for loan in member.loans.values()):
            raise Problem("%s has late books" % who)
        if len(member.loans) >= group.most:
            raise Problem("%s has %d books" % (who, len(member.loans)))
        copy = book.held_for(member) or (book.on_shelf() or [None])[0]
        if not copy:
            raise Problem("no copy of %s is free" % title)
        due = self.open_from(self.day + self.kinds[book.kind].days)
        copy.holder = None
        copy.loan = member.loans[title] = Loan(member, copy, self.day, due)
        member.read[title] = True
        book.loans += 1
        self.event(member, "lent %s until day " % title, due)
        self.deed(member, "lent", 1, book)
        self.say("copy %d until day %s" % (copy.number, self.date(due)))

    def finish(self, loan):
        del loan.member.loans[loan.copy.book.name]
        loan.copy.book.days.append(self.day - loan.day)

    def do_return(self, who, title):
        member, book = self.both(who, title)
        loan = self.loan(member, book)
        days, fee = self.late_fee(loan)
        self.event(member, "returned " + title)
        self.deed(member, "returned")
        self.charge(member, fee, title)
        self.say("late by %d days, fee %s" % (days, money(fee)) if days else "in time")
        if days > TOO_LATE:
            self.block(member, PENALTY, book.kind)
        self.finish(loan)
        self.offer(loan.copy)

    def do_extend(self, who, title):
        member, book = self.both(who, title)
        loan, kind = self.loan(member, book), self.kinds[book.kind]
        if loan.due < self.day:
            raise Problem("%s is late" % title)
        if book.waiting:
            raise Problem("%d members wait for %s" % (len(book.waiting), title))
        if loan.extended >= kind.times:
            raise Problem("extended %d times already" % loan.extended)
        due = self.open_from(self.day + kind.days)
        if due <= loan.due:
            raise Problem("day %s is not later" % self.date(due))
        loan.due = due
        loan.extended += 1
        self.event(member, "extended %s until day " % title, due)
        self.say("until day " + self.date(due))

    def do_lost(self, who, title):
        member, book = self.both(who, title)
        loan = self.loan(member, book)
        self.event(member, "lost " + title)
        self.deed(member, "lost")
        self.charge(member, book.price, title)
        self.say("fee " + money(book.price))
        self.block(member, PENALTY, book.kind)
        self.finish(loan)
        book.copies.remove(loan.copy)

    def do_reserve(self, who, title):
        member, book = self.both(who, title)
        self.not_blocked(member, book)
        if title in member.loans:
            raise Problem("%s has %s already" % (who, title))
        if member in book.waiting or book.held_for(member):
            raise Problem("%s has reserved %s already" % (who, title))
        if book.on_shelf():
            raise Problem("a copy of %s is free" % title)
        book.waiting.append(member)
        self.say("place %d" % len(book.waiting))

    def do_cancel(self, who, title):
        member, book = self.both(who, title)
        copy = book.held_for(member)
        if copy:
            self.offer(copy)
        elif member in book.waiting:
            book.waiting.remove(member)
        else:
            raise Problem("%s has not reserved %s" % (who, title))

    def do_pay(self, who, cents, title=None):
        self.at_desk()
        member = self.known(self.members, "member", who)
        if title:
            self.known(self.books, "book", title)
        what = " for " + title if title else ""
        if cents > member.owes(title):
            raise Problem("%s owes only %s%s" % (who, money(member.owes(title)), what))
        member.settle(cents, title)
        member.paid += cents
        self.event(member, "paid %s%s" % (money(cents), what))
        self.deed(member, "paid", cents)
        if 0 < member.debt < 1:
            member.waived += member.debt
            self.deed(member, "waived", member.debt)
            member.items = []
        self.say("%s owes %s" % (who, money(member.debt)))

    def do_waive(self, who, title):
        member, _ = self.both(who, title)
        cents = member.owes(title)
        if not cents:
            raise Problem("%s owes nothing for %s" % (who, title))
        member.settle(cents, title)
        member.waived += cents
        self.event(member, "waived %s for %s" % (money(cents), title))
        self.deed(member, "waived", cents)
        self.say(money(cents) + " waived")

    # ---------------------------------------------------------- blocks
    def do_block(self, who, days, kind=""):
        member = self.known(self.members, "member", who)
        if kind:
            self.known(self.kinds, "kind", kind)
        self.block(member, days, kind)

    def do_unblock(self, who, kind=""):
        member = self.known(self.members, "member", who)
        if kind:
            self.known(self.kinds, "kind", kind)
        if kind not in ["", *dict(self.blocks(member))] or not self.blocks(member):
            raise Problem("%s is not blocked%s" % (who, self.for_kind(kind)))
        if kind:
            del member.blocks[kind]
        else:
            member.blocks = {}
        self.event(member, "unblocked" + self.for_kind(kind))

    def do_blocked(self):
        rows = [[member.name, kind or "-", self.date(until), money(member.debt)] for member in self.by_name(self.members) for kind, until in self.blocks(member)]
        if rows:
            self.table([["member", "kind", "until", "owes"]] + rows, 2)
        else:
            self.say("nobody is blocked")

    # ------------------------------------------------------ one of them
    def do_look(self, title):
        book = self.known(self.books, "book", title)
        self.say("%s: %s, by %s, %s, %s" % (title, book.title, listed(book.authors), book.kind, money(book.price)))
        for copy in book.copies:
            text = "on the shelf"
            if copy.loan:
                late = ", late" if copy.loan.due < self.day else ""
                text = "lent to %s until day %s%s" % (copy.loan.member.name, self.date(copy.loan.due), late)
            elif copy.holder:
                text = "held for %s until day %s" % (copy.holder.name, self.date(copy.until))
            self.say("copy %d: %s" % (copy.number, text))
        if book.waiting:
            self.say("waiting: " + join(member.name for member in book.waiting))
        self.say("lent %d times" % book.loans)

    def do_account(self, who):
        member = self.known(self.members, "member", who)
        blocked = "".join(", " + self.block_text(*block) for block in self.blocks(member))
        self.say("%s, %s, owes %s%s" % (who, member.group, money(member.debt), blocked))
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due, loan.copy.book.name)):
            text = "%s copy %d until day %s" % (loan.copy.book.name, loan.copy.number, self.date(loan.due))
            if loan.extended:
                text += ", extended %d times" % loan.extended
            if loan.due < self.day:
                text += ", late by %d days, fee %s" % (self.late_fee(loan)[0], money(self.late_fee(loan)[1]))
            self.say(text)
        for book in self.by_name(self.books):
            copy = book.held_for(member)
            if copy:
                self.say("%s is held until day %s" % (book.name, self.date(copy.until)))
            elif member in book.waiting:
                self.say("%s is reserved, place %d" % (book.name, book.waiting.index(member) + 1))

    def do_bill(self, who):
        member = self.known(self.members, "member", who)
        for item in member.items:
            left = ", %s left" % exact(item.left) if item.left < item.amount else ""
            self.say("day %s: %s for %s%s" % (self.date(item.day), exact(item.amount), item.title, left))
        self.say("owes " + exact(member.debt) if member.items else "nothing to pay")

    def do_history(self, who):
        events = self.known(self.members, "member", who).events
        for day, text, until in events:
            self.say("day %s: %s%s" % (self.date(day), text, self.date(until) if until else ""))
        if not events:
            self.say("no history")

    def do_find(self, *words):
        wanted = [word.lower() for word in words]
        found = False
        for book in self.by_name(self.books):
            title = book.title.lower().split(" ")
            hits = [any(self.fits(word, part) for part in title + book.authors) for word in wanted]
            if all(hits):
                found = True
                self.say("%s: %s, by %s, %d of %d on the shelf" % (book.name, book.title, listed(book.authors), len(book.on_shelf()), len(book.copies)))
        if not found:
            self.say("nothing found")

    def do_author(self, author):
        books = [book for book in self.by_name(self.books) if author in book.authors]
        if not books:
            raise Problem("no author " + author)
        for book in books:
            others = [other for other in book.authors if other != author]
            self.say("%s: %s%s" % (book.name, book.title, ", with " + listed(others) if others else ""))
        self.say("%d books, lent %d times" % (len(books), sum(book.loans for book in books)))

    @staticmethod
    def fits(wanted, part):
        return part.startswith(wanted[:-1]) if wanted.endswith("*") else part == wanted

    def do_advise(self, who):
        member = self.known(self.members, "member", who)
        liked = {author for title in member.read for author in self.books[title].authors}
        scores = {book.name: len(liked & set(book.authors)) for book in self.books.values() if book.name not in member.read}
        for other in self.members.values():
            common = sum(title in member.read for title in other.read)
            for title in other.read:
                if title not in member.read:
                    scores[title] += common
        best = sorted((-score, title) for title, score in scores.items() if score)[:3]
        for score, title in best:
            self.say("%s: %d" % (title, -score))
        if not best:
            self.say("no advice")

    def do_trail(self, one, two):
        """The shortest chain of members who have read the same books."""
        first, last = (self.known(self.members, "member", who) for who in (one, two))
        ways, todo = {one: one}, [first]
        for member in todo:
            for title in sorted(member.read):
                for other in self.by_name(self.members):
                    if title in other.read and other.name not in ways:
                        ways[other.name] = "%s > %s > %s" % (ways[member.name], title, other.name)
                        todo.append(other)
        self.say(ways.get(last.name, "no trail"))

    # ---------------------------------------------------------- reports
    def table(self, rows, left):
        """Prints rows of texts in columns; the first ones left-aligned."""
        widths = [max(len(row[k]) for row in rows) for k in range(len(rows[0]))]
        for row in rows:
            cells = [cell.ljust(width) if k < left else cell.rjust(width) for k, (cell, width) in enumerate(zip(row, widths))]
            self.say(" ".join(cells).rstrip())

    def do_late(self):
        late = [(loan, *self.late_fee(loan)) for loan in self.all_loans() if loan.due < self.day]
        late.sort(key=lambda item: item[0].due)
        if not late:
            self.say("nothing late")
            return
        rows = [["member", "book", "due", "days", "fee"]]
        rows += [[loan.member.name, loan.copy.book.name, self.date(loan.due), str(days), money(fee)] for loan, days, fee in late]
        rows.append(["total", "", "", str(sum(days for _, days, _ in late)), money(sum(fee for _, _, fee in late))])
        self.table(rows, 2)

    def do_shelf(self):
        if not self.books:
            self.say("no books")
            return
        rows, total = [["book", "copies", "shelf", "lent", "held", "waiting"]], [0] * 5
        for book in self.by_name(self.books):
            lent = sum(copy.loan is not None for copy in book.copies)
            held = sum(copy.holder is not None for copy in book.copies)
            numbers = [len(book.copies), len(book.on_shelf()), lent, held, len(book.waiting)]
            total = [a + b for a, b in zip(total, numbers)]
            rows.append([book.name] + list(map(str, numbers)))
        self.table(rows + [["total"] + list(map(str, total))], 1)

    def do_popular(self, count):
        books = sorted((book for book in self.books.values() if book.loans), key=lambda book: (-book.loans, book.name))
        place = 0
        for k, book in enumerate(books, 1):
            if k == 1 or book.loans < books[k - 2].loans:
                place = k
            if place > count:
                break
            self.say("%d. %s, %d loans" % (place, book.name, book.loans))
        if not books:
            self.say("no loans")

    @staticmethod
    def mean(days):
        return "%d.%d" % divmod(10 * sum(days) // len(days), 10) if days else "-"

    def summary(self, keys, title):
        """A table of all books that have a key in common together."""
        if not self.books:
            self.say("no books")
            return
        rows = [[title, "books", "copies", "loans", "mean"]]
        for value in sorted({key for book in self.books.values() for key in keys(book)}):
            books = [book for book in self.books.values() if value in keys(book)]
            rows.append([value, str(len(books)), str(sum(len(book.copies) for book in books)), str(sum(book.loans for book in books)),
                         self.mean([days for book in books for days in book.days])])
        self.table(rows, 1)

    def do_authors(self):
        self.summary(lambda book: book.authors, "author")

    def do_kinds(self):
        self.summary(lambda book: [book.kind], "kind")

    def do_rates(self):
        if not self.kinds:
            self.say("no kinds")
            return
        rows = [["kind", "days", "times", "fee"] + sorted(self.groups)]
        for title in sorted(self.kinds):
            kind = self.kinds[title]
            rows.append([title, str(kind.days), str(kind.times), exact(kind.fee)] + [exact(self.daily(kind, group)) for group in self.by_name(self.groups)])
        self.table(rows, 1)

    def do_report(self, what, first, last):
        if last < first:
            raise Problem("day %s is before day %s" % (self.date(last), self.date(first)))
        deeds = {member.name: [deed[1:] for deed in member.deeds if first <= deed[0] <= last] for member in self.members.values()}
        rows = self.report_members(deeds) if what == "members" else self.report_authors(sum(deeds.values(), []))
        if len(rows) > 2:
            self.table(rows, 1)
        else:
            self.say("nothing happened")

    @staticmethod
    def report_members(deeds):
        rows, total = [["member", *DEEDS]], dict.fromkeys(DEEDS, 0)

        def row(title, sums):
            return [title] + [(money if what in ("fees", "paid", "waived") else str)(sums[what]) for what in DEEDS]
        for title in sorted(deeds):
            sums = dict.fromkeys(DEEDS, 0)
            for what, value, _ in deeds[title]:
                sums[what] += value
                total[what] += value
            if deeds[title]:
                rows.append(row(title, sums))
        return rows + [row("total", total)]

    @staticmethod
    def report_authors(deeds):
        loans, fees = {}, {}
        for what, value, book in deeds:
            if what in ("lent", "fees"):
                for author in book.authors:
                    loans[author] = loans.get(author, 0) + (what == "lent")
                    fees[author] = fees.get(author, 0) + (Fraction(value) / len(book.authors) if what == "fees" else 0)
        rows = [["author", "loans", "fees"]] + [[author, str(loans[author]), money(fees[author])] for author in sorted(loans)]
        return rows + [["total", str(sum(what == "lent" for what, _, _ in deeds)), money(sum(value for what, value, _ in deeds if what == "fees"))]]

    def do_money(self):
        if not self.members:
            self.say("no members")
            return
        rows, total = [["group", "members", "fees", "paid", "owed", "waived"]], [0] * 5
        for title in sorted(self.groups):
            members = [member for member in self.members.values() if member.group == title]
            numbers = [len(members), sum(m.charged for m in members), sum(m.paid for m in members), sum(m.debt for m in members),
                       sum(m.waived for m in members)]
            total = [a + b for a, b in zip(total, numbers)]
            rows.append([title, str(numbers[0])] + list(map(money, numbers[1:])))
        rows.append(["total", str(total[0])] + list(map(money, total[1:])))
        self.table(rows if total[-1] else [row[:-1] for row in rows], 1)


def main():
    library = Library()
    library.run(sys.stdin.read())
    if library.out:
        print("\n".join(library.out))


main()
