"""The forms of the values: texts, people, labels, dates, numbers and lists."""

LOWER = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
NAME_REST = LOWER + DIGITS + "-"
STATUSES = ["open", "active", "done", "dropped"]
MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def made_of(text, chars):
    if text == "":
        return False
    for char in text:
        if char not in chars:
            return False
    return True


def normalize(text):
    """Drop outer white space and turn runs of it into one space."""
    return " ".join(text.split())


def is_name(text):
    """Whether `text` can name a person or a label."""
    return text != "" and text != "none" and text[0] in LOWER and made_of(text, NAME_REST)


def is_date(text):
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    if not made_of(text[0:4] + text[5:7] + text[8:10], DIGITS):
        return False
    year = int(text[0:4])
    month = int(text[5:7])
    day = int(text[8:10])
    if year < 1 or month < 1 or month > 12:
        return False
    last = MONTH_DAYS[month - 1]
    if month == 2 and year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        last = 29
    return day >= 1 and day <= last


def day_number(date):
    """The days from a fixed day long ago to `date`, to count with."""
    year = int(date[0:4])
    month = int(date[5:7])
    days = year * 365 + sum(MONTH_DAYS[0:month - 1]) + int(date[8:10])
    leap_years = year if month > 2 else year - 1
    return days + leap_years // 4 - leap_years // 100 + leap_years // 400


def parse_number(text):
    """A number from 1 to 9999 without leading zeros, or 0 if it is none."""
    if len(text) > 4 or not made_of(text, DIGITS) or text[0] == "0":
        return 0
    return int(text)


def parse_priority(text):
    value = parse_number(text)
    if value > 5:
        return 0
    return value


def split_list(text):
    """The parts of a comma separated list, without outer white space."""
    if text.strip() == "":
        return []
    return [part.strip() for part in text.split(",")]


def parse_names(text):
    """A list of people or labels as written, or None."""
    parts = split_list(text)
    for part in parts:
        if not is_name(part):
            return None
    return parts


def parse_labels(text):
    """A sorted list of labels without repeats, or None."""
    parts = parse_names(text)
    if parts is None:
        return None
    return sorted(set(parts))


def parse_ids(text):
    """A sorted list of issue numbers without repeats, or None."""
    numbers = set()
    for part in split_list(text):
        number = parse_number(part)
        if number == 0:
            return None
        numbers.add(number)
    return sorted(numbers)


def id_list(numbers):
    return ", ".join(["#" + str(number) for number in numbers])


def number_list(numbers):
    return ", ".join([str(number) for number in numbers])
