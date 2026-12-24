# Convert dates between calendars and do date arithmetic.
#
# Every calendar is a pair of plain functions to and from a "day number"
# (the proleptic Gregorian ordinal, where 0001-01-01 is day 1), so any
# conversion is just the composition of two of them.
#
# Request lines:
#     DATE                      show the date in every calendar
#     DATE -> CALENDAR          convert to one calendar
#     DATE + N days|weeks|months|years      (also with -)
#     DATE to DATE              the difference
#     cal YEAR-MONTH            print a month
#     easter YEAR [YEAR]        western and orthodox Easter
#     every WEEKDAY nth N YEAR  e.g. "every thu nth 4 2024", N may be -1
#     repeat DATE RULE COUNT    RULE is like 2w, 1m, 10d or 1y
#
# A DATE is CALENDAR:Y-M-D, or Y-M-D for Gregorian, or iso:Y-W-D, or day:N.

import sys
from datetime import date

GREGORIAN_MONTHS = ("January February March April May June July August "
                    "September October November December").split()
HEBREW_MONTHS = ("Nisan Iyar Sivan Tammuz Av Elul Tishrei Marheshvan Kislev "
                 "Tevet Shevat Adar AdarII").split()
ISLAMIC_MONTHS = ("Muharram Safar Rabi-I Rabi-II Jumada-I Jumada-II Rajab "
                  "Shaban Ramadan Shawwal Dhu-al-Qada Dhu-al-Hijja").split()
WEEKDAYS = "Mon Tue Wed Thu Fri Sat Sun".split()

ISLAMIC_EPOCH = 227015      # 16 July 622 Julian
HEBREW_EPOCH = -1373427     # 1 Tishrei of year 1
MAYA_EPOCH = -1137142       # 11 August 3114 BCE, long count 0.0.0.0.0
LAST_DAY = 3652059          # 9999-12-31
LAST_YEAR = 13760           # of any calendar; the Hebrew one is furthest ahead


# ---- Gregorian and Julian -------------------------------------------------

def is_leap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def solar_month_length(year, month, leap):
    if month == 2:
        return 29 if leap(year) else 28
    return 30 if month in (4, 6, 9, 11) else 31


def check(value, low, high, what):
    if not low <= value <= high:
        raise ValueError(f"{what} {value} is not between {low} and {high}")


def gregorian_to_day(year, month, day):
    check(year, 1, 9999, "year")
    check(month, 1, 12, "month")
    check(day, 1, solar_month_length(year, month, is_leap), "day")
    return date(year, month, day).toordinal()


def gregorian_from_day(n):
    d = date.fromordinal(n)
    return d.year, d.month, d.day


def julian_to_day(year, month, day):
    check(year, 1, 9999, "year")
    check(month, 1, 12, "month")
    check(day, 1, solar_month_length(year, month, lambda y: y % 4 == 0), "day")
    # Count from March so that the leap day comes last.
    y, m = (year, month - 3) if month > 2 else (year - 1, month + 9)
    return 365 * y + y // 4 + (153 * m + 2) // 5 + day - 308


def julian_from_day(n):
    c = n + 307
    y = (4 * c + 3) // 1461
    rest = c - 1461 * y // 4
    m = (5 * rest + 2) // 153
    day = rest - (153 * m + 2) // 5 + 1
    return (y, m + 3, day) if m < 10 else (y + 1, m - 9, day)


# ---- ISO weeks ------------------------------------------------------------

def iso_to_day(year, week, day):
    check(year, 1, 9999, "year")
    check(day, 1, 7, "weekday")
    longest = date(year, 12, 28).isocalendar().week
    check(week, 1, longest, "week")
    return date.fromisocalendar(year, week, day).toordinal()


def iso_from_day(n):
    return tuple(date.fromordinal(n).isocalendar())


# ---- Islamic (tabular) ----------------------------------------------------

def islamic_leap(year):
    return (11 * year + 14) % 30 < 11


def islamic_to_day(year, month, day):
    check(year, 1, LAST_YEAR, "year")
    check(month, 1, 12, "month")
    check(day, 1, 30 if month % 2 or (month == 12 and islamic_leap(year)) else 29, "day")
    return (ISLAMIC_EPOCH - 1 + 354 * (year - 1) + (11 * year + 3) // 30
            + 29 * (month - 1) + month // 2 + day)


def islamic_from_day(n):
    if n < ISLAMIC_EPOCH:
        raise ValueError("before the Islamic calendar")
    year = (30 * (n - ISLAMIC_EPOCH) + 10646) // 10631
    month = 12
    while n < islamic_to_day(year, month, 1):
        month -= 1
    return year, month, n - islamic_to_day(year, month, 1) + 1


# ---- Hebrew ---------------------------------------------------------------

def hebrew_leap(year):
    return (7 * year + 1) % 19 < 7


def hebrew_elapsed(year):
    """Days from the epoch to 1 Tishrei, before the last two postponements."""
    months = (235 * year - 234) // 19
    parts = 12084 + 13753 * months
    day = 29 * months + parts // 25920
    return day + 1 if 3 * (day + 1) % 7 < 3 else day


def hebrew_new_year(year):
    before, here, after = map(hebrew_elapsed, (year - 1, year, year + 1))
    shift = 2 if after - here == 356 else 1 if here - before == 382 else 0
    return HEBREW_EPOCH + here + shift


def hebrew_month_length(year, month):
    size = hebrew_new_year(year + 1) - hebrew_new_year(year)
    if month == 8:
        return 30 if size % 10 == 5 else 29
    if month == 9:
        return 29 if size % 10 == 3 else 30
    if month == 12:
        return 30 if hebrew_leap(year) else 29
    return 30 if month in (1, 3, 5, 7, 11) else 29


def hebrew_order(year):
    """Months in the order they fall within the year, which starts in Tishrei."""
    return [*range(7, 14 if hebrew_leap(year) else 13), *range(1, 7)]


def hebrew_to_day(year, month, day):
    check(year, 1, LAST_YEAR, "year")
    check(month, 1, 13 if hebrew_leap(year) else 12, "month")
    check(day, 1, hebrew_month_length(year, month), "day")
    order = hebrew_order(year)
    earlier = order[:order.index(month)]
    return hebrew_new_year(year) + sum(hebrew_month_length(year, m) for m in earlier) + day - 1


def hebrew_from_day(n):
    year = (n - HEBREW_EPOCH) * 98496 // 35975351
    while hebrew_new_year(year + 1) <= n:
        year += 1
    rest = n - hebrew_new_year(year)
    for month in hebrew_order(year):
        length = hebrew_month_length(year, month)
        if rest < length:
            return year, month, rest + 1
        rest -= length


# ---- Maya long count (output only) ----------------------------------------

def maya_from_day(n):
    rest = n - MAYA_EPOCH
    digits = []
    for base in (20, 18, 20, 20):
        rest, digit = divmod(rest, base)
        digits.append(digit)
    return (rest, *reversed(digits))


# ---- The registry ---------------------------------------------------------

def named(months):
    return lambda y, m, d: f"{d} {months[m - 1]} {y}"


CALENDARS = {
    # name: (to day, from day, formatter)
    "gregorian": (gregorian_to_day, gregorian_from_day, named(GREGORIAN_MONTHS)),
    "julian": (julian_to_day, julian_from_day, named(GREGORIAN_MONTHS)),
    "iso": (iso_to_day, iso_from_day, "{:04d}-W{:02d}-{}".format),
    "islamic": (islamic_to_day, islamic_from_day, named(ISLAMIC_MONTHS)),
    "hebrew": (hebrew_to_day, hebrew_from_day, named(HEBREW_MONTHS)),
    "maya": (None, maya_from_day, "{}.{}.{}.{}.{}".format),
    "day": (lambda n: n, lambda n: (n,), str),
}


def parse_date(text):
    name, colon, rest = text.partition(":")
    if not colon:
        name, rest = "gregorian", text
    to_day = CALENDARS.get(name, (None,))[0]
    if to_day is None:
        raise ValueError(f"cannot read dates in calendar {name!r}")
    try:
        fields = [int(part) for part in rest.split("-")]
        if len(fields) != (1 if name == "day" else 3):
            raise ValueError
    except ValueError:
        raise ValueError(f"malformed date {text!r}") from None
    return in_range(to_day(*fields))


def in_range(n):
    if not 1 <= n <= LAST_DAY:
        raise ValueError("date outside the years 1 to 9999")
    return n


def format_day(n, name="gregorian"):
    if name not in CALENDARS:
        raise ValueError(f"unknown calendar {name!r}")
    _, from_day, form = CALENDARS[name]
    return form(*from_day(n))


def with_weekday(n):
    return f"{WEEKDAYS[(n - 1) % 7]} {format_day(n)}"


def day_and_month(n):
    return format_day(n).rpartition(" ")[0]


def whole(text):
    try:
        return int(text)
    except ValueError:
        raise ValueError(f"{text!r} is not a whole number") from None


def shift(n, count, unit):
    """Add days, weeks, months or years; month ends are clipped."""
    if unit in ("d", "day", "days"):
        return in_range(n + count)
    if unit in ("w", "week", "weeks"):
        return in_range(n + 7 * count)
    if unit in ("y", "year", "years"):
        count *= 12
    elif unit not in ("m", "month", "months"):
        raise ValueError(f"unknown unit {unit!r}")
    year, month, day = gregorian_from_day(n)
    year, month = divmod(12 * year + month - 1 + count, 12)
    check(year, 1, 9999, "year")
    month += 1
    return gregorian_to_day(year, month, min(day, solar_month_length(year, month, is_leap)))


def difference(a, b):
    """Whole years, months and days from a to b, with a <= b."""
    (y1, m1, d1), (y2, m2, d2) = gregorian_from_day(a), gregorian_from_day(b)
    months = 12 * (y2 - y1) + m2 - m1 - (d1 > d2)
    return *divmod(months, 12), b - shift(a, months, "m")


def easter(year):
    """Western (Gregorian) and Orthodox (Julian) Easter as day numbers."""
    a, century = year % 19, year // 100
    moon = (19 * a + century - century // 4 - (8 * century + 13) // 25 + 15) % 30
    moon -= moon // 28 * (1 - 29 // (moon + 1) * ((21 - a) // 11))
    full = gregorian_to_day(year, 3, 21) + moon
    western = full + 7 - full % 7
    full = julian_to_day(year, 3, 21) + (19 * a + 15) % 30
    return western, full + 7 - full % 7


def month_page(year, month):
    first = gregorian_to_day(year, month, 1)
    yield f"{GREGORIAN_MONTHS[month - 1]} {year}".center(23).rstrip()
    yield "Wk " + " ".join(name[:2] for name in WEEKDAYS)
    length = solar_month_length(year, month, is_leap)
    for monday in range(first - (first - 1) % 7, first + length, 7):
        cells = (f"{n - first + 1:2}" if first <= n < first + length else "  "
                 for n in range(monday, monday + 7))
        week = iso_from_day(max(monday, 1))[1]
        yield f"{week:2} {' '.join(cells)}".rstrip()


def nth_weekday(name, nth, year):
    """The nth (or, if negative, nth from last) such weekday of each month."""
    names = [w.lower() for w in WEEKDAYS]
    if name.lower() not in names:
        raise ValueError(f"unknown weekday {name!r}")
    wanted = names.index(name.lower())
    for month in range(1, 13):
        first = gregorian_to_day(year, month, 1)
        length = solar_month_length(year, month, is_leap)
        hits = [d for d in range(1, length + 1) if (first + d - 2) % 7 == wanted]
        if 0 < abs(nth) <= len(hits):
            yield f"{GREGORIAN_MONTHS[month - 1][:3]} {hits[nth - 1 if nth > 0 else nth]}"


def answer(words):
    """Yield the output lines for one request."""
    if words[0] == "cal" and len(words) == 2:
        year, _, month = words[1].partition("-")
        yield from month_page(whole(year), whole(month))
    elif words[0] == "easter" and len(words) in (2, 3):
        for year in range(whole(words[1]), whole(words[-1]) + 1):
            west, east = easter(year)
            yield f"{year}: western {day_and_month(west)}, orthodox {day_and_month(east)}"
    elif words[0] == "every" and len(words) == 5 and words[2] == "nth":
        yield ", ".join(nth_weekday(words[1], whole(words[3]), whole(words[4]))) or "never"
    elif words[0] == "repeat" and len(words) == 4:
        start, rule, count = parse_date(words[1]), words[2], whole(words[3])
        check(count, 1, 50, "count")
        yield ", ".join(format_day(shift(start, k * whole(rule[:-1]), rule[-1]))
                        for k in range(count))
    elif len(words) == 1:
        n = parse_date(words[0])
        yield with_weekday(n)
        for name in list(CALENDARS)[1:]:
            try:
                yield f"{name:>9}: {format_day(n, name)}"
            except ValueError as error:
                yield f"{name:>9}: {error}"
    elif len(words) == 3 and words[1] == "->":
        yield format_day(parse_date(words[0]), words[2])
    elif len(words) == 3 and words[1] == "to":
        a, b = parse_date(words[0]), parse_date(words[2])
        years, months, days = difference(min(a, b), max(a, b))
        yield f"{b - a} days ({years}y {months}m {days}d{' back' if b < a else ''})"
    elif len(words) == 4 and words[1] in "+-":
        yield with_weekday(shift(parse_date(words[0]), whole(words[1] + words[2]), words[3]))
    else:
        raise ValueError("request not understood")


for line in sys.stdin:
    request = line.split("#")[0].split()
    if not request:
        continue
    print("::", *request)
    try:
        for text in answer(request):
            print("  ", text)
    except ValueError as problem:
        print("   !", problem)
