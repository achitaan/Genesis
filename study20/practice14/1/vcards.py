"""Read an address book in vCard format, check it, merge duplicates, list it.

Input is a stream of vCards (versions 3.0 and 4.0).  Folded lines, property
groups, parameters and backslash escapes are understood.  Cards which share an
e-mail address or a telephone number are taken to be the same contact.

The output has three parts: the problems found, the merged contacts in
alphabetical order, and a short summary.
"""

import re
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field

SUPPORTED_VERSIONS = {"3.0", "4.0"}
SINGLE_VALUED = {"FN", "N", "BDAY", "ORG", "TITLE", "VERSION", "UID"}
KNOWN = SINGLE_VALUED | {"TEL", "EMAIL", "ADR", "NOTE", "CATEGORIES", "URL", "NICKNAME"}
DAYS_IN_MONTH = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
MONTH_NAMES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class CardError(Exception):
    """A line or value that does not follow the vCard format."""


@dataclass(frozen=True)
class Problem:
    line: int
    text: str


@dataclass
class Property:
    name: str
    value: str
    line: int
    group: str = ""
    params: dict[str, list[str]] = field(default_factory=dict)

    @property
    def types(self) -> list[str]:
        """The TYPE parameter in lower case, without the preference marker."""
        return sorted({t.lower() for t in self.params.get("TYPE", [])} - {"pref"})

    @property
    def preference(self) -> int:
        """1 is most preferred, 100 is unmarked."""
        if any(t.lower() == "pref" for t in self.params.get("TYPE", [])):
            return 1
        level = self.params.get("PREF", ["100"])[0]
        return int(level) if level.isdecimal() else 100


@dataclass(frozen=True)
class Reachable:
    """An e-mail address or telephone number with its labels."""

    value: str
    types: tuple[str, ...]
    preference: int


@dataclass
class Contact:
    name: str
    line: int
    sort_name: str
    birthday: str = ""
    organisation: str = ""
    title: str = ""
    emails: list[Reachable] = field(default_factory=list)
    phones: list[Reachable] = field(default_factory=list)
    addresses: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    merged_from: int = 1

    def keys(self) -> set[str]:
        """The values which identify the person behind the card."""
        return {r.value.lower() for r in self.emails + self.phones}


# ---------------------------------------------------------------- reading


def unfold(text: str) -> Iterator[tuple[int, str]]:
    """Yield (line number, logical line), joining continuation lines."""
    start, current = 0, ""
    for number, raw in enumerate(text.splitlines(), 1):
        if raw[:1] in (" ", "\t") and current:
            current += raw[1:]
            continue
        if current:
            yield start, current
        start, current = number, raw.rstrip()
    if current:
        yield start, current


def split_outside(text: str, separator: str, quote: str = "") -> list[str]:
    """Split at separators which are neither escaped nor between quotes."""
    parts, current = [], ""
    quoted = escaped = False
    for ch in text:
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif quote and ch == quote:
            quoted = not quoted
        elif ch == separator and not quoted:
            parts.append(current)
            current = ""
            continue
        current += ch
    if quoted:
        raise CardError("quote is never closed")
    return parts + [current]


def unescape(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        return "\n" if match[1] in "nN" else match[1]

    return re.sub(r"\\(.)", replace, text).strip()


def parse_property(line: int, text: str) -> Property:
    # The value may hold any number of colons and quotes, so look for the
    # first colon outside quotes instead of splitting the whole line.
    match = re.match(r'((?:[^":]|"[^"]*")*):(.*)$', text)
    if not match:
        raise CardError(f"no colon in {text[:30]!r}")
    head, value = match.groups()
    name, *raw_params = split_outside(head, ";", '"')
    group, _, name = name.rpartition(".")
    if not re.fullmatch(r"[A-Za-z0-9-]+", name):
        raise CardError(f"bad property name {name!r}")

    params: dict[str, list[str]] = {}
    for raw in raw_params:
        key, equals, setting = raw.partition("=")
        if not equals:  # the old short form, as in TEL;HOME:
            key, setting = "TYPE", raw
        # A quoted parameter value may itself hold a comma separated list.
        params.setdefault(key.upper(), []).extend(setting.replace('"', "").split(","))
    return Property(name.upper(), value, line, group, params)


def read_cards(text: str, problems: list[Problem]) -> Iterator[tuple[int, list[Property]]]:
    """Yield the starting line and the properties of each complete card."""
    card: list[Property] | None = None
    start = 0
    for number, line in unfold(text):
        try:
            prop = parse_property(number, line)
        except CardError as error:
            problems.append(Problem(number, str(error)))
            continue
        marker = (prop.name, prop.value.strip().upper())
        if marker == ("BEGIN", "VCARD"):
            if card is not None:
                problems.append(Problem(start, "card is never ended; dropped"))
            card, start = [], number
        elif card is None:
            problems.append(Problem(number, f"{prop.name} outside a card"))
        elif marker == ("END", "VCARD"):
            yield start, card
            card = None
        else:
            card.append(prop)
    if card is not None:
        problems.append(Problem(start, "card is never ended; dropped"))


# ------------------------------------------------------- understanding values


def parse_email(value: str) -> str:
    value = unescape(value)
    if not re.fullmatch(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+", value):
        raise CardError(f"bad e-mail address {value!r}")
    local, _, domain = value.rpartition("@")
    return f"{local}@{domain.lower()}"


def parse_phone(value: str) -> str:
    """Reduce a number to digits, with a leading + if it is international."""
    text = unescape(value).removeprefix("tel:")
    if text.startswith(("+", "00")):
        text = text.replace("(0)", "")  # only dialled within the country
    digits = re.sub(r"[\s().\-/]", "", text)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if not re.fullmatch(r"\+?\d{5,15}", digits):
        raise CardError(f"bad telephone number {text!r}")
    return digits


def parse_birthday(value: str) -> str:
    """Accept 1980-02-29, 19800229 and the yearless --02-29."""
    match = re.fullmatch(r"(\d{4}|--)-?(\d\d)-?(\d\d)(T.*)?", value.strip())
    if not match:
        raise CardError(f"bad birthday {value!r}")
    year, month, day = match[1], int(match[2]), int(match[3])
    if not 1 <= month <= 12 or not 1 <= day <= DAYS_IN_MONTH[month - 1]:
        raise CardError(f"no such day {value!r}")
    if year != "--" and (month, day) == (2, 29):
        y = int(year)
        if y % 4 or (y % 100 == 0 and y % 400):
            raise CardError(f"no such day {value!r}")
    text = f"{day} {MONTH_NAMES[month - 1]}"
    return text if year == "--" else f"{text} {year}"


def parse_address(value: str) -> str:
    parts = [unescape(p).replace("\n", ", ") for p in split_outside(value, ";")]
    if len(parts) != 7:
        raise CardError(f"address has {len(parts)} parts instead of 7")
    box, extra, street, city, region, code, country = parts
    town = " ".join(p for p in (code, city) if p)
    return ", ".join(p for p in (box, extra, street, town, region, country) if p)


def names_from(props: dict[str, list[Property]]) -> tuple[str, str]:
    """Return the display name and the name to sort by."""
    family = given = ""
    if "N" in props:
        parts = [unescape(p) for p in split_outside(props["N"][0].value, ";")]
        family, given = (parts + [""])[:2]
    shown = unescape(props["FN"][0].value) if "FN" in props else ""
    shown = shown or f"{given} {family}".strip()
    if not shown:
        raise CardError("card has no name; dropped")
    if not family:
        given, _, family = shown.rpartition(" ")
    return shown, f"{family} {given}".strip().casefold()


def build_contact(start: int, card: list[Property], problems: list[Problem]) -> Contact:
    props: dict[str, list[Property]] = {}
    for prop in card:
        if prop.name in SINGLE_VALUED and prop.name in props:
            problems.append(Problem(prop.line, f"second {prop.name} ignored"))
        elif prop.name not in KNOWN and not prop.name.startswith("X-"):
            problems.append(Problem(prop.line, f"unknown property {prop.name}"))
        else:
            props.setdefault(prop.name, []).append(prop)

    if "VERSION" not in props:
        problems.append(Problem(start, "card has no VERSION"))
    elif (version := props["VERSION"][0].value.strip()) not in SUPPORTED_VERSIONS:
        raise CardError(f"version {version} is not supported; card dropped")

    name, sort_name = names_from(props)
    contact = Contact(name, start, sort_name)
    for prop in (p for group in props.values() for p in group):
        try:
            fill_in(contact, prop)
        except CardError as error:
            problems.append(Problem(prop.line, str(error)))
    return contact


def fill_in(contact: Contact, prop: Property) -> None:
    """Store one property in the contact; names were handled before."""
    match prop.name:
        case "EMAIL":
            entry = Reachable(parse_email(prop.value), tuple(prop.types), prop.preference)
            contact.emails.append(entry)
        case "TEL":
            entry = Reachable(parse_phone(prop.value), tuple(prop.types), prop.preference)
            contact.phones.append(entry)
        case "BDAY":
            contact.birthday = parse_birthday(prop.value)
        case "ORG":
            units = [unescape(p) for p in split_outside(prop.value, ";")]
            contact.organisation = " / ".join(u for u in units if u)
        case "TITLE":
            contact.title = unescape(prop.value)
        case "ADR":
            contact.addresses.append(parse_address(prop.value))
        case "CATEGORIES":
            contact.categories += [unescape(p) for p in split_outside(prop.value, ",")]
        case "NOTE":
            contact.notes.append(unescape(prop.value))


# ---------------------------------------------------------------- merging


def merge_reachables(first: list[Reachable], second: list[Reachable]) -> list[Reachable]:
    merged = {r.value.lower(): r for r in first}
    for item in second:
        key = item.value.lower()
        if key in merged:
            old = merged[key]
            types = tuple(sorted({*old.types, *item.types}))
            item = Reachable(old.value, types, min(old.preference, item.preference))
        merged[key] = item
    return list(merged.values())


def merge_into(target: Contact, other: Contact, problems: list[Problem]) -> None:
    """Add what the other card knows; the target wins any disagreement."""
    for attribute in ("birthday", "organisation", "title"):
        ours, theirs = getattr(target, attribute), getattr(other, attribute)
        if not ours:
            setattr(target, attribute, theirs)
        elif theirs and theirs != ours:
            text = f"{attribute} of {target.name}: kept {ours!r}, not {theirs!r}"
            problems.append(Problem(other.line, text))
    target.emails = merge_reachables(target.emails, other.emails)
    target.phones = merge_reachables(target.phones, other.phones)
    for attribute in ("addresses", "categories", "notes"):
        both = getattr(target, attribute) + getattr(other, attribute)
        setattr(target, attribute, list(dict.fromkeys(both)))
    if len(other.name) > len(target.name):
        target.name, target.sort_name = other.name, other.sort_name
    target.merged_from += other.merged_from


def merge_duplicates(contacts: list[Contact], problems: list[Problem]) -> list[Contact]:
    merged: list[Contact] = []
    for contact in contacts:
        # One card can connect several contacts that looked separate so far.
        same = [c for c in merged if c.keys() & contact.keys()]
        if not same:
            merged.append(contact)
            continue
        target, *rest = same
        for other in [*rest, contact]:
            merge_into(target, other, problems)
        merged = [c for c in merged if not any(c is r for r in rest)]
    return merged


# ---------------------------------------------------------------- output


def describe(contact: Contact) -> Iterator[str]:
    suffix = f"  [{contact.merged_from} cards]" if contact.merged_from > 1 else ""
    yield contact.name + suffix
    job = ", ".join(p for p in (contact.title, contact.organisation) if p)
    if job:
        yield f"  work      {job}"
    for label, entries in (("email", contact.emails), ("phone", contact.phones)):
        for entry in sorted(entries, key=lambda r: (r.preference, r.value)):
            types = f" ({', '.join(entry.types)})" if entry.types else ""
            yield f"  {label:<9} {entry.value}{types}"
    for address in contact.addresses:
        yield f"  address   {address}"
    if contact.birthday:
        yield f"  birthday  {contact.birthday}"
    if contact.categories:
        yield f"  groups    {', '.join(sorted(contact.categories))}"
    for note in contact.notes:
        first, *others = note.split("\n")
        yield f"  note      {first}"
        yield from (f"            {line}" for line in others)


def main() -> None:
    problems: list[Problem] = []
    contacts = []
    card_count = 0
    for start, card in read_cards(sys.stdin.read(), problems):
        card_count += 1
        try:
            contacts.append(build_contact(start, card, problems))
        except CardError as error:
            problems.append(Problem(start, str(error)))
    merged = merge_duplicates(contacts, problems)

    if problems:
        print("PROBLEMS")
        for problem in sorted(problems, key=lambda p: p.line):
            print(f"  line {problem.line}: {problem.text}")
        print()

    print("CONTACTS")
    for contact in sorted(merged, key=lambda c: c.sort_name):
        print("\n".join(describe(contact)))
    print()

    print("SUMMARY")
    print(f"  cards read      {card_count}")
    print(f"  cards dropped   {card_count - len(contacts)}")
    print(f"  contacts        {len(merged)}")
    groups = Counter(g for contact in merged for g in contact.categories)
    for group, count in sorted(groups.items()):
        print(f"  group {group}: {count}")


if __name__ == "__main__":
    main()
