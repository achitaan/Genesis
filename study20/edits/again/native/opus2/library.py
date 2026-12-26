"""Keep the books, members and loans of a library that lends books."""
import sys

SMALL = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
NAME_CHARS = SMALL + DIGITS + "-"
LOAN_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel"]
FIELD_COUNTS = {
    "kind": 4, "group": 4, "copies": 2, "remove": 2, "member": 2, "weekday": 2,
    "holiday": 1, "calendar": 1, "day": 1, "lend": 2, "return": 2, "extend": 2,
    "lost": 2, "reserve": 2, "cancel": 2, "pay": 2, "look": 1, "account": 1,
    "history": 1, "advise": 1, "trail": 2, "late": 0, "shelf": 0, "popular": 1,
    "authors": 0, "kinds": 0, "money": 0, "pardon": 1,
}
# Commands that can have more fields than FIELD_COUNTS says, and how many.
MOST_FIELDS = {"kind": 5, "return": 3}
REPAIR_DAYS = 7
MOST_MISSED = 1


class Failure(Exception):
    """An error message for the user."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- fields

def read_name(field):
    if len(field) > 12 or field[0] not in SMALL:
        raise Failure(f"bad field {field}")
    for ch in field:
        if ch not in NAME_CHARS:
            raise Failure(f"bad field {field}")
    return field


def is_digits(field):
    if field == "":
        return False
    for ch in field:
        if ch not in DIGITS:
            return False
    return True


def read_number(field, low, high):
    if not is_digits(field):
        raise Failure(f"bad field {field}")
    value = int(field)
    if value < low or value > high:
        raise Failure(f"bad field {field}")
    return value


def read_amount(field, low):
    """An AMOUNT of money, in hundredths."""
    whole = field
    part = "00"
    point = field.find(".")
    if point >= 0:
        whole = field[:point]
        part = field[point + 1:]
    if not is_digits(whole) or not is_digits(part) or len(part) != 2:
        raise Failure(f"bad field {field}")
    value = int(whole) * 100 + int(part)
    if value < low or value > 999999:
        raise Failure(f"bad field {field}")
    return value


def money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def print_table(rows, names):
    """Print the rows; the first `names` columns are aligned to the left."""
    widths = [0] * len(rows[0])
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    for row in rows:
        cells = []
        for i, cell in enumerate(row):
            spaces = " " * (widths[i] - len(cell))
            if i < names:
                cells.append(cell + spaces)
            else:
                cells.append(spaces + cell)
        print(" ".join(cells).rstrip(" "))


def mean_text(days, loans):
    if loans == 0:
        return "-"
    tenths = days * 10 // loans
    return f"{tenths // 10}.{tenths % 10}"


# ---------------------------------------------------------------- things

class Kind:
    def __init__(self, name, days, times, fee, grace):
        self.name = name
        self.days = days
        self.times = times
        self.fee = fee
        self.grace = grace


class Group:
    def __init__(self, name, most, percent, limit):
        self.name = name
        self.most = most
        self.percent = percent
        self.limit = limit


class Member:
    def __init__(self, name, group):
        self.name = name
        self.group = group
        self.debt = 0
        self.fees = 0
        self.paid = 0
        # How often the member did not come for a held copy.
        self.missed = 0
        self.history = []
        self.borrowed = set()
        # The copy that the member has of each book.
        self.loans = {}


class Copy:
    def __init__(self, book, number):
        self.book = book
        self.number = number
        # The state is shelf, lent, held or repair.
        self.state = "shelf"
        self.member = None
        self.until = 0
        self.began = 0
        self.extended = 0


class Book:
    def __init__(self, name, kind, author, price, words):
        self.name = name
        self.kind = kind
        self.author = author
        self.price = price
        self.words = words
        self.copies = {}
        self.next_number = 1
        self.queue = []
        self.loans = 0
        self.ended = 0
        self.ended_days = 0

    def title(self):
        return " ".join(self.words)

    def count(self, state):
        total = 0
        for copy in self.copies.values():
            if copy.state == state:
                total += 1
        return total

    def shelf_copy(self):
        """The copy on the shelf with the lowest number."""
        for copy in self.copies.values():
            if copy.state == "shelf":
                return copy
        return None

    def held_for(self, member):
        for copy in self.copies.values():
            if copy.state == "held" and copy.member == member:
                return copy
        return None


class Library:
    def __init__(self):
        self.today = 1
        self.closed_weekdays = set()
        self.holidays = set()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}

    # ------------------------------------------------------------ days

    def is_open(self, day):
        weekday = (day - 1) % 7 + 1
        return weekday not in self.closed_weekdays and day not in self.holidays

    def next_open(self, day):
        while not self.is_open(day):
            day += 1
        return day

    def open_days_after(self, day):
        total = 0
        for other in range(day + 1, self.today + 1):
            if self.is_open(other):
                total += 1
        return total

    def is_late(self, copy):
        return copy.state == "lent" and copy.until < self.today

    def late_fee(self, copy):
        """The open days and the fee if the loan were ended today."""
        days = self.open_days_after(copy.until)
        if days <= copy.book.kind.grace:
            return days, 0
        member = copy.member
        fee = days * copy.book.kind.fee * member.group.percent // 100
        return days, min(fee, copy.book.price)

    # ------------------------------------------------------------ helpers

    def find_kind(self, name):
        if name not in self.kinds:
            raise Failure(f"no kind {name}")
        return self.kinds[name]

    def find_group(self, name):
        if name not in self.groups:
            raise Failure(f"no group {name}")
        return self.groups[name]

    def find_member(self, name):
        if name not in self.members:
            raise Failure(f"no member {name}")
        return self.members[name]

    def find_book(self, name):
        if name not in self.books:
            raise Failure(f"no book {name}")
        return self.books[name]

    def record(self, member, text):
        member.history.append(f"day {self.today}: {text}")

    def free(self, copy, prefix):
        """Hold a free copy for the next one who waits, or put it on the shelf."""
        book = copy.book
        if len(book.queue) == 0:
            copy.state = "shelf"
            copy.member = None
            return
        member = book.queue.pop(0)
        until = self.today
        for _ in range(3):
            until = self.next_open(until + 1)
        copy.state = "held"
        copy.member = member
        copy.until = until
        print(
            f"{prefix}copy {copy.number} of {book.name} "
            f"held for {member.name} until day {until}"
        )

    def add_copies(self, book, count):
        for _ in range(count):
            copy = Copy(book, book.next_number)
            book.copies[copy.number] = copy
            book.next_number += 1
            self.free(copy, "")

    # ------------------------------------------------------------ settings

    def set_kind(self, args):
        name = read_name(args[0])
        days = read_number(args[1], 1, 365)
        times = read_number(args[2], 0, 9)
        fee = read_amount(args[3], 0)
        grace = 0
        if len(args) > 4:
            grace = read_number(args[4], 0, 30)
        if name in self.kinds:
            kind = self.kinds[name]
            kind.days = days
            kind.times = times
            kind.fee = fee
            kind.grace = grace
        else:
            self.kinds[name] = Kind(name, days, times, fee, grace)

    def set_group(self, args):
        name = read_name(args[0])
        most = read_number(args[1], 1, 99)
        percent = read_number(args[2], 0, 100)
        limit = read_amount(args[3], 0)
        if name in self.groups:
            group = self.groups[name]
            group.most = most
            group.percent = percent
            group.limit = limit
        else:
            self.groups[name] = Group(name, most, percent, limit)

    def add_book(self, args):
        name = read_name(args[0])
        kind_name = read_name(args[1])
        author = read_name(args[2])
        price = read_amount(args[3], 1)
        count = read_number(args[4], 1, 99)
        if name in self.books:
            raise Failure(f"book {name} is there already")
        kind = self.find_kind(kind_name)
        book = Book(name, kind, author, price, args[5:])
        self.books[name] = book
        self.add_copies(book, count)

    def more_copies(self, args):
        name = read_name(args[0])
        count = read_number(args[1], 1, 99)
        self.add_copies(self.find_book(name), count)

    def remove_copy(self, args):
        name = read_name(args[0])
        number = read_number(args[1], 1, 9999)
        book = self.find_book(name)
        if number not in book.copies:
            raise Failure(f"no copy {number} of {name}")
        if book.copies[number].state != "shelf":
            raise Failure(f"copy {number} is not on the shelf")
        del book.copies[number]

    def set_member(self, args):
        name = read_name(args[0])
        group_name = read_name(args[1])
        group = self.find_group(group_name)
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def set_weekday(self, args):
        weekday = read_number(args[0], 1, 7)
        word = args[1]
        if word != "open" and word != "closed":
            raise Failure(f"bad field {word}")
        if word == "open":
            self.closed_weekdays.discard(weekday)
            return
        if weekday not in self.closed_weekdays and len(self.closed_weekdays) == 6:
            raise Failure("no weekday would be open")
        self.closed_weekdays.add(weekday)

    def set_holiday(self, args):
        day = read_number(args[0], 1, 9999)
        if day < self.today:
            raise Failure(f"day {day} is over")
        self.holidays.add(day)

    def calendar(self, args):
        count = read_number(args[0], 1, 99)
        runs = []
        day = self.today
        for _ in range(count):
            day = self.next_open(day)
            if len(runs) > 0 and runs[-1][1] == day - 1:
                runs[-1] = (runs[-1][0], day)
            else:
                runs.append((day, day))
            day += 1
        parts = []
        for first, last in runs:
            if first == last:
                parts.append(str(first))
            else:
                parts.append(f"{first}-{last}")
        print("open: " + ", ".join(parts))

    def go_to_day(self, args):
        target = read_number(args[0], 1, 9999)
        if target <= self.today:
            raise Failure(f"day {target} is over")
        names = sorted(self.books)
        while self.today < target:
            self.today += 1
            prefix = f"day {self.today}: "
            self.end_repairs(names, prefix)
            late = []
            for name in names:
                book = self.books[name]
                for copy in book.copies.values():
                    if copy.state == "held" and copy.until < self.today:
                        print(f"{prefix}{copy.member.name} did not come for {name}")
                        copy.member.missed += 1
                        self.free(copy, prefix)
                    elif copy.state == "lent" and copy.until == self.today - 1:
                        late.append((copy.member.name, name))
            for member_name, book_name in sorted(late):
                print(f"{prefix}{book_name} of {member_name} is late")

    def end_repairs(self, names, prefix):
        for name in names:
            for copy in self.books[name].copies.values():
                if copy.state == "repair" and copy.until == self.today:
                    self.free(copy, prefix)

    # ------------------------------------------------------------ loans

    def loan_command(self, word, args):
        member_name = read_name(args[0])
        book_name = read_name(args[1])
        damaged = len(args) > 2
        if damaged and args[2] != "damaged":
            raise Failure(f"bad field {args[2]}")
        if not self.is_open(self.today):
            raise Failure(f"closed on day {self.today}")
        member = self.find_member(member_name)
        book = self.find_book(book_name)
        if word == "lend":
            self.lend(member, book)
        elif word == "reserve":
            self.reserve(member, book)
        elif word == "cancel":
            self.cancel(member, book)
        else:
            if book.name not in member.loans:
                raise Failure(f"{member.name} does not have {book.name}")
            copy = member.loans[book.name]
            if word == "return":
                self.give_back(member, copy, damaged)
            elif word == "extend":
                self.extend(member, copy)
            else:
                self.lose(member, copy)

    def lend(self, member, book):
        if book.name in member.loans:
            raise Failure(f"{member.name} has {book.name} already")
        if member.debt > member.group.limit:
            raise Failure(f"{member.name} owes {money(member.debt)}")
        for other in member.loans.values():
            if self.is_late(other):
                raise Failure(f"{member.name} has late books")
        if len(member.loans) >= member.group.most:
            raise Failure(f"{member.name} has {len(member.loans)} books")
        copy = book.held_for(member)
        if copy is None:
            copy = book.shelf_copy()
        if copy is None:
            raise Failure(f"no copy of {book.name} is free")
        copy.state = "lent"
        copy.member = member
        copy.until = self.next_open(self.today + book.kind.days)
        copy.began = self.today
        copy.extended = 0
        member.loans[book.name] = copy
        member.borrowed.add(book.name)
        book.loans += 1
        self.record(member, f"lent {book.name} until day {copy.until}")
        print(f"copy {copy.number} until day {copy.until}")

    def end_loan(self, member, copy):
        del member.loans[copy.book.name]
        copy.book.ended += 1
        copy.book.ended_days += self.today - copy.began

    def charge(self, member, book, fee, reason):
        member.debt += fee
        member.fees += fee
        if fee > 0:
            self.record(member, f"{reason} {money(fee)} for {book.name}")

    def give_back(self, member, copy, damaged):
        days = 0
        fee = 0
        if self.is_late(copy):
            days, fee = self.late_fee(copy)
        self.end_loan(member, copy)
        self.record(member, f"returned {copy.book.name}")
        self.charge(member, copy.book, fee, "fee")
        if days == 0:
            print("in time")
        else:
            print(f"late by {days} days, fee {money(fee)}")
        if damaged:
            price = copy.book.price
            damage = min(price // 2, price - fee)
            self.charge(member, copy.book, damage, "damage")
            print(f"damage {money(damage)}")
            self.repair(copy)
        else:
            self.free(copy, "")

    def repair(self, copy):
        copy.state = "repair"
        copy.member = None
        copy.until = self.next_open(self.today + REPAIR_DAYS)

    def extend(self, member, copy):
        book = copy.book
        if self.is_late(copy):
            raise Failure(f"{book.name} is late")
        if len(book.queue) > 0:
            raise Failure(f"{len(book.queue)} members wait for {book.name}")
        if copy.extended >= book.kind.times:
            raise Failure(f"extended {copy.extended} times already")
        until = self.next_open(self.today + book.kind.days)
        if until <= copy.until:
            raise Failure(f"day {until} is not later")
        copy.until = until
        copy.extended += 1
        self.record(member, f"extended {book.name} until day {until}")
        print(f"until day {until}")

    def lose(self, member, copy):
        book = copy.book
        self.end_loan(member, copy)
        del book.copies[copy.number]
        self.record(member, f"lost {book.name}")
        self.charge(member, book, book.price, "fee")
        print(f"fee {money(book.price)}")

    def reserve(self, member, book):
        if member.missed > MOST_MISSED:
            raise Failure(f"{member.name} did not come {member.missed} times")
        if book.name in member.loans:
            raise Failure(f"{member.name} has {book.name} already")
        if member in book.queue or book.held_for(member) is not None:
            raise Failure(f"{member.name} has reserved {book.name} already")
        if book.shelf_copy() is not None:
            raise Failure(f"a copy of {book.name} is free")
        book.queue.append(member)
        print(f"place {len(book.queue)}")

    def cancel(self, member, book):
        if member in book.queue:
            book.queue.remove(member)
            return
        copy = book.held_for(member)
        if copy is None:
            raise Failure(f"{member.name} has not reserved {book.name}")
        self.free(copy, "")

    def pay(self, args):
        member_name = read_name(args[0])
        amount = read_amount(args[1], 1)
        if not self.is_open(self.today):
            raise Failure(f"closed on day {self.today}")
        member = self.find_member(member_name)
        if amount > member.debt:
            raise Failure(f"{member.name} owes only {money(member.debt)}")
        member.debt -= amount
        member.paid += amount
        self.record(member, f"paid {money(amount)}")
        print(f"{member.name} owes {money(member.debt)}")

    def pardon(self, args):
        member_name = read_name(args[0])
        if not self.is_open(self.today):
            raise Failure(f"closed on day {self.today}")
        member = self.find_member(member_name)
        if member.missed == 0:
            raise Failure(f"{member.name} always came")
        print(f"{member.missed} times forgiven")
        member.missed = 0

    # ------------------------------------------------------------ questions

    def look(self, book):
        print(
            f"{book.name}: {book.title()}, by {book.author}, "
            f"{book.kind.name}, {money(book.price)}"
        )
        for copy in book.copies.values():
            start = f"copy {copy.number}: "
            if copy.state == "shelf":
                print(start + "on the shelf")
            elif copy.state == "held":
                print(f"{start}held for {copy.member.name} until day {copy.until}")
            elif copy.state == "repair":
                print(f"{start}in repair until day {copy.until}")
            else:
                late = ""
                if self.is_late(copy):
                    late = ", late"
                print(f"{start}lent to {copy.member.name} until day {copy.until}{late}")
        if len(book.queue) > 0:
            print("waiting: " + ", ".join([member.name for member in book.queue]))
        print(f"lent {book.loans} times")

    def account(self, member):
        missed = ""
        if member.missed > 0:
            missed = f", did not come {member.missed} times"
        print(f"{member.name}, {member.group.name}, owes {money(member.debt)}{missed}")
        loans = sorted(member.loans.values(), key=lambda c: (c.until, c.book.name))
        for copy in loans:
            text = f"{copy.book.name} copy {copy.number} until day {copy.until}"
            if copy.extended > 0:
                text += f", extended {copy.extended} times"
            if self.is_late(copy):
                days, fee = self.late_fee(copy)
                text += f", late by {days} days, fee {money(fee)}"
            print(text)
        for name in sorted(self.books):
            book = self.books[name]
            held = book.held_for(member)
            if held is not None:
                print(f"{name} is held until day {held.until}")
            elif member in book.queue:
                print(f"{name} is reserved, place {book.queue.index(member) + 1}")

    def history(self, member):
        for line in member.history:
            print(line)
        if len(member.history) == 0:
            print("no history")

    def find(self, patterns):
        found = False
        for name in sorted(self.books):
            book = self.books[name]
            words = [word.lower() for word in book.words]
            words.append(book.author)
            if all([self.fits(pattern.lower(), words) for pattern in patterns]):
                print(
                    f"{name}: {book.title()}, by {book.author}, "
                    f"{book.count('shelf')} of {len(book.copies)} on the shelf"
                )
                found = True
        if not found:
            print("nothing found")

    def fits(self, pattern, words):
        if pattern.endswith("*"):
            start = pattern[:-1]
            return any([word.startswith(start) for word in words])
        return pattern in words

    def advise(self, member):
        points = {}
        for other in self.members.values():
            if other == member:
                continue
            common = len(other.borrowed & member.borrowed)
            if common == 0:
                continue
            for name in other.borrowed:
                if name not in member.borrowed:
                    points[name] = points.get(name, 0) + common
        if len(points) == 0:
            print("no advice")
            return
        best = sorted(points, key=lambda n: (-points[n], n))
        for name in best[:3]:
            print(f"{name}: {points[name]}")

    def trail(self, first, last):
        if first == last:
            print(first.name)
            return
        borrowers = {}
        for name in sorted(self.members):
            for book_name in self.members[name].borrowed:
                if book_name not in borrowers:
                    borrowers[book_name] = []
                borrowers[book_name].append(name)
        chains = {first.name: first.name}
        todo = [first.name]
        position = 0
        while position < len(todo):
            current = todo[position]
            position += 1
            for book_name in sorted(self.members[current].borrowed):
                for name in borrowers[book_name]:
                    if name not in chains:
                        chains[name] = f"{chains[current]} > {book_name} > {name}"
                        todo.append(name)
            if last.name in chains:
                print(chains[last.name])
                return
        print("no trail")

    # ------------------------------------------------------------ tables

    def late_table(self):
        entries = []
        for book in self.books.values():
            for copy in book.copies.values():
                if self.is_late(copy):
                    entries.append((copy.until, copy.member.name, book.name, copy))
        if len(entries) == 0:
            print("nothing late")
            return
        entries.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
        rows = [["member", "book", "due", "days", "fee"]]
        total_days = 0
        total_fee = 0
        for due, member_name, book_name, copy in entries:
            days, fee = self.late_fee(copy)
            total_days += days
            total_fee += fee
            rows.append([member_name, book_name, str(due), str(days), money(fee)])
        rows.append(["total", "", "", str(total_days), money(total_fee)])
        print_table(rows, 2)

    def shelf_table(self):
        if len(self.books) == 0:
            print("no books")
            return
        titles = ["copies", "shelf", "lent", "held", "waiting"]
        in_repair = any([book.count("repair") > 0 for book in self.books.values()])
        if in_repair:
            titles.append("repair")
        rows = [["book"] + titles]
        totals = [0] * len(titles)
        for name in sorted(self.books):
            book = self.books[name]
            numbers = [
                len(book.copies), book.count("shelf"), book.count("lent"),
                book.count("held"), len(book.queue),
            ]
            if in_repair:
                numbers.append(book.count("repair"))
            for i, number in enumerate(numbers):
                totals[i] += number
            rows.append([name] + [str(n) for n in numbers])
        rows.append(["total"] + [str(n) for n in totals])
        print_table(rows, 1)

    def summary_table(self, title):
        """The tables of authors and of kinds."""
        if len(self.books) == 0:
            print("no books")
            return
        grouped = {}
        for book in self.books.values():
            if title == "author":
                key = book.author
            else:
                key = book.kind.name
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(book)
        rows = [[title, "books", "copies", "loans", "mean"]]
        for key in sorted(grouped):
            copies = 0
            loans = 0
            ended = 0
            days = 0
            for book in grouped[key]:
                copies += len(book.copies)
                loans += book.loans
                ended += book.ended
                days += book.ended_days
            rows.append([
                key, str(len(grouped[key])), str(copies), str(loans),
                mean_text(days, ended),
            ])
        print_table(rows, 1)

    def money_table(self):
        if len(self.members) == 0:
            print("no members")
            return
        rows = [["group", "members", "fees", "paid", "owed"]]
        all_fees = 0
        all_paid = 0
        all_owed = 0
        for name in sorted(self.groups):
            count = 0
            fees = 0
            paid = 0
            owed = 0
            for member in self.members.values():
                if member.group.name == name:
                    count += 1
                    fees += member.fees
                    paid += member.paid
                    owed += member.debt
            all_fees += fees
            all_paid += paid
            all_owed += owed
            rows.append([name, str(count), money(fees), money(paid), money(owed)])
        rows.append([
            "total", str(len(self.members)), money(all_fees), money(all_paid),
            money(all_owed),
        ])
        print_table(rows, 1)

    def popular(self, args):
        last_place = read_number(args[0], 1, 99)
        lent = [book for book in self.books.values() if book.loans > 0]
        if len(lent) == 0:
            print("no loans")
            return
        lent.sort(key=lambda book: (-book.loans, book.name))
        place = 1
        for i, book in enumerate(lent):
            if book.loans < lent[place - 1].loans:
                place = i + 1
            if place > last_place:
                break
            print(f"{place}. {book.name}, {book.loans} loans")

    # ------------------------------------------------------------ commands

    def command(self, word, args):
        if word == "book":
            if len(args) < 6:
                raise Failure("wrong number of fields")
            self.add_book(args)
            return
        if word == "find":
            if len(args) == 0:
                raise Failure("wrong number of fields")
            self.find(args)
            return
        if word not in FIELD_COUNTS:
            raise Failure(f"unknown command {word}")
        fewest = FIELD_COUNTS[word]
        if len(args) < fewest or len(args) > MOST_FIELDS.get(word, fewest):
            raise Failure("wrong number of fields")
        if word in LOAN_COMMANDS:
            self.loan_command(word, args)
        elif word == "kind":
            self.set_kind(args)
        elif word == "group":
            self.set_group(args)
        elif word == "copies":
            self.more_copies(args)
        elif word == "remove":
            self.remove_copy(args)
        elif word == "member":
            self.set_member(args)
        elif word == "weekday":
            self.set_weekday(args)
        elif word == "holiday":
            self.set_holiday(args)
        elif word == "calendar":
            self.calendar(args)
        elif word == "day":
            self.go_to_day(args)
        elif word == "pay":
            self.pay(args)
        elif word == "pardon":
            self.pardon(args)
        elif word == "look":
            self.look(self.find_book(read_name(args[0])))
        elif word == "account":
            self.account(self.find_member(read_name(args[0])))
        elif word == "history":
            self.history(self.find_member(read_name(args[0])))
        elif word == "advise":
            self.advise(self.find_member(read_name(args[0])))
        elif word == "trail":
            first_name = read_name(args[0])
            last_name = read_name(args[1])
            first = self.find_member(first_name)
            last = self.find_member(last_name)
            self.trail(first, last)
        elif word == "late":
            self.late_table()
        elif word == "shelf":
            self.shelf_table()
        elif word == "popular":
            self.popular(args)
        elif word == "authors":
            self.summary_table("author")
        elif word == "kinds":
            self.summary_table("kind")
        else:
            self.money_table()


def main():
    library = Library()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if len(words) == 0 or words[0].startswith("#"):
            continue
        try:
            library.command(words[0], words[1:])
        except Failure as failure:
            print(f"line {number}: {failure.message}")


main()
