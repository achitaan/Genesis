"""Read vCard-like contact cards, validate them, merge duplicates and print an address book.

Input is a stream of BEGIN:VCARD ... END:VCARD blocks.  Folded lines (a leading
space or tab) continue the previous line.  Problems are reported with the line
number on which the offending property started.
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field

SUPPORTED_VERSIONS = ("3.0", "4.0")
KNOWN_PROPERTIES = {
    "VERSION", "FN", "N", "TEL", "EMAIL", "ORG", "TITLE", "BDAY", "NOTE",
    "ADR", "CATEGORIES",
}
SINGLE_VALUED = {"VERSION", "FN", "N", "BDAY", "ORG", "TITLE"}
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
DATE_PATTERN = re.compile(r"^(\d{4}|--)-?(\d{2})-?(\d{2})$")
DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
ESCAPES = {"n": "\n", "N": "\n", ",": ",", ";": ";", "\\": "\\"}


@dataclass(frozen=True)
class Property:
    name: str
    params: dict[str, list[str]]
    value: str
    line: int


@dataclass
class Contact:
    name: str
    line: int
    family: str = ""
    given: str = ""
    org: str = ""
    title: str = ""
    birthday: tuple[int | None, int, int] | None = None
    phones: dict[str, set[str]] = field(default_factory=dict)
    emails: dict[str, set[str]] = field(default_factory=dict)
    addresses: list[str] = field(default_factory=list)
    categories: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)
    merged_from: int = 1


class Diagnostics:
    """Collects warnings and errors so they can be printed in line order."""

    def __init__(self) -> None:
        self.entries: list[tuple[int, str, str]] = []

    def error(self, line: int, message: str) -> None:
        self.entries.append((line, "error", message))

    def warn(self, line: int, message: str) -> None:
        self.entries.append((line, "warning", message))

    def count(self, severity: str) -> int:
        return sum(1 for _, kind, _ in self.entries if kind == severity)

    def lines(self) -> Iterator[str]:
        for line, kind, message in sorted(self.entries, key=lambda e: e[0]):
            yield f"line {line}: {kind}: {message}"


def unfold(text: str) -> Iterator[tuple[int, str]]:
    """Yield logical lines with the number of their first physical line."""
    pending: str | None = None
    start = 0
    for number, raw in enumerate(text.splitlines(), 1):
        if raw[:1] in (" ", "\t") and pending is not None:
            pending += raw[1:]
            continue
        if pending is not None and pending.strip():
            yield start, pending
        pending, start = raw, number
    if pending is not None and pending.strip():
        yield start, pending


def split_unescaped(value: str, separator: str) -> list[str]:
    """Split on a separator, honouring backslash escapes and decoding them."""
    parts = [""]
    chars = iter(value)
    for char in chars:
        if char == "\\":
            following = next(chars, "")
            parts[-1] += ESCAPES.get(following, "\\" + following)
        elif char == separator:
            parts.append("")
        else:
            parts[-1] += char
    return parts


def unescape(value: str) -> str:
    return ";".join(split_unescaped(value, ";"))


def parse_property(line: int, text: str, diagnostics: Diagnostics) -> Property | None:
    head, colon, value = text.partition(":")
    if not colon:
        diagnostics.error(line, f"missing ':' in {text.strip()!r}")
        return None
    name, *raw_params = head.split(";")
    params: dict[str, list[str]] = defaultdict(list)
    for raw in raw_params:
        key, equals, param_value = raw.partition("=")
        if not equals:
            # Bare parameters such as TEL;CELL are an old shorthand for TYPE.
            key, param_value = "TYPE", raw
        params[key.upper()].extend(v.lower() for v in param_value.split(",") if v)
    # A leading "item1." group prefix carries no meaning for us.
    name = name.rsplit(".", 1)[-1].upper().strip()
    return Property(name, dict(params), value.strip(), line)


def read_cards(text: str, diagnostics: Diagnostics) -> Iterator[tuple[int, list[Property]]]:
    current: list[Property] | None = None
    start = 0
    for line, content in unfold(text):
        marker = content.strip().upper()
        if marker == "BEGIN:VCARD":
            if current is not None:
                diagnostics.error(start, "card not closed before the next BEGIN; discarded")
            current, start = [], line
        elif marker == "END:VCARD":
            if current is None:
                diagnostics.error(line, "END:VCARD without BEGIN:VCARD")
            else:
                yield start, current
                current = None
        elif current is None:
            diagnostics.warn(line, "text outside any card ignored")
        else:
            prop = parse_property(line, content, diagnostics)
            if prop is not None:
                current.append(prop)
    if current is not None:
        diagnostics.error(start, "card not closed at end of input; discarded")


def normalise_phone(raw: str) -> str | None:
    """Return digits with an optional leading '+', or None if implausible."""
    cleaned = re.sub(r"[\s().-]", "", raw.removeprefix("tel:"))
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    digits = cleaned.removeprefix("+")
    if not digits.isdigit() or not 5 <= len(digits) <= 15:
        return None
    return cleaned


def parse_birthday(raw: str) -> tuple[int | None, int, int] | None:
    match = DATE_PATTERN.match(raw)
    if not match:
        return None
    year_text, month, day = match[1], int(match[2]), int(match[3])
    year = None if year_text == "--" else int(year_text)
    if not 1 <= month <= 12 or not 1 <= day <= DAYS_IN_MONTH[month - 1]:
        return None
    if month == 2 and day == 29 and year is not None:
        if year % 4 or (year % 100 == 0 and year % 400):
            return None
    return year, month, day


def apply_property(contact: Contact, prop: Property, diagnostics: Diagnostics) -> None:
    kinds = set(prop.params.get("TYPE", ())) or {"other"}
    match prop.name:
        case "N":
            family, given, *_ = split_unescaped(prop.value, ";") + [""]
            contact.family, contact.given = family.strip(), given.strip()
        case "ORG":
            contact.org = ", ".join(p for p in split_unescaped(prop.value, ";") if p)
        case "TITLE":
            contact.title = unescape(prop.value)
        case "TEL":
            number = normalise_phone(prop.value)
            if number is None:
                diagnostics.warn(prop.line, f"bad phone number {prop.value!r}")
            else:
                contact.phones.setdefault(number, set()).update(kinds)
        case "EMAIL":
            address = prop.value.lower()
            if EMAIL_PATTERN.match(address):
                contact.emails.setdefault(address, set()).update(kinds)
            else:
                diagnostics.warn(prop.line, f"bad email address {prop.value!r}")
        case "BDAY":
            contact.birthday = parse_birthday(prop.value)
            if contact.birthday is None:
                diagnostics.warn(prop.line, f"bad birthday {prop.value!r}")
        case "ADR":
            parts = [p.strip() for p in split_unescaped(prop.value, ";")]
            joined = ", ".join(p for p in parts if p)
            if joined:
                contact.addresses.append(joined)
        case "CATEGORIES":
            contact.categories.update(
                c.strip().lower() for c in split_unescaped(prop.value, ",") if c.strip()
            )
        case "NOTE":
            contact.notes.append(unescape(prop.value))


def build_contact(start: int, props: list[Property], diagnostics: Diagnostics) -> Contact | None:
    counts = Counter(p.name for p in props)
    version = next((p.value for p in props if p.name == "VERSION"), None)
    if version not in SUPPORTED_VERSIONS:
        diagnostics.error(start, f"unsupported or missing VERSION {version!r}; card skipped")
        return None
    full_name = next((unescape(p.value) for p in props if p.name == "FN"), "").strip()
    if not full_name:
        diagnostics.error(start, "card has no FN; card skipped")
        return None

    contact = Contact(" ".join(full_name.split()), start)
    seen: set[str] = set()
    for prop in props:
        if prop.name not in KNOWN_PROPERTIES:
            if not prop.name.startswith("X-"):
                diagnostics.warn(prop.line, f"unknown property {prop.name}")
            continue
        if prop.name in SINGLE_VALUED and prop.name in seen:
            diagnostics.warn(prop.line, f"{prop.name} repeated {counts[prop.name]} times; first kept")
            continue
        seen.add(prop.name)
        apply_property(contact, prop, diagnostics)
    if not contact.family and not contact.given:
        *given, family = contact.name.split()
        contact.family, contact.given = family, " ".join(given)
    return contact


class DisjointSet:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, item: int) -> int:
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def match_keys(contact: Contact) -> Iterator[tuple[str, str]]:
    """Keys that, when shared, mark two cards as the same person."""
    for address in contact.emails:
        yield "email", address
    # A shared phone is only evidence when the names agree: households share landlines.
    for number in contact.phones:
        yield "phone", f"{number}|{contact.name.casefold()}"


def absorb(target: Contact, other: Contact, diagnostics: Diagnostics) -> None:
    for attribute in ("org", "title", "birthday"):
        mine, theirs = getattr(target, attribute), getattr(other, attribute)
        if not mine:
            setattr(target, attribute, theirs)
        elif theirs and theirs != mine:
            diagnostics.warn(other.line, f"{attribute} conflicts with card at line {target.line}")
    for source, destination in ((other.phones, target.phones), (other.emails, target.emails)):
        for key, kinds in source.items():
            destination.setdefault(key, set()).update(kinds)
    target.addresses += [a for a in other.addresses if a not in target.addresses]
    target.notes += [n for n in other.notes if n not in target.notes]
    target.categories |= other.categories
    target.merged_from += other.merged_from


def merge_duplicates(contacts: list[Contact], diagnostics: Diagnostics) -> list[Contact]:
    groups = DisjointSet(len(contacts))
    owners: dict[tuple[str, str], int] = {}
    for index, contact in enumerate(contacts):
        for key in match_keys(contact):
            groups.union(index, owners.setdefault(key, index))
    merged: dict[int, Contact] = {}
    for index, contact in enumerate(contacts):
        root = groups.find(index)
        if root == index:
            merged[root] = contact
        else:
            absorb(merged[root], contact, diagnostics)
    return list(merged.values())


def format_birthday(birthday: tuple[int | None, int, int]) -> str:
    year, month, day = birthday
    return f"{'-' if year is None else year}-{month:02}-{day:02}"


def format_entry(contact: Contact) -> Iterator[str]:
    suffix = f"  [merged {contact.merged_from} cards]" if contact.merged_from > 1 else ""
    yield f"{contact.family}, {contact.given}".rstrip(", ") + suffix
    if contact.org or contact.title:
        yield "  work: " + " / ".join(p for p in (contact.title, contact.org) if p)
    for label, table in (("tel", contact.phones), ("mail", contact.emails)):
        for value, kinds in sorted(table.items()):
            yield f"  {label}: {value} ({', '.join(sorted(kinds))})"
    for address in contact.addresses:
        yield f"  addr: {address}"
    if contact.birthday:
        yield f"  born: {format_birthday(contact.birthday)}"
    if contact.categories:
        yield f"  tags: {', '.join(sorted(contact.categories))}"
    for note in contact.notes:
        for part in note.split("\n"):
            yield f"  note: {part}"


def report(contacts: list[Contact], diagnostics: Diagnostics) -> Iterator[str]:
    ordered = sorted(contacts, key=lambda c: (c.family.casefold(), c.given.casefold(), c.line))
    yield f"ADDRESS BOOK ({len(ordered)} contacts)"
    yield "=" * 40
    for contact in ordered:
        yield from format_entry(contact)
    yield ""
    yield "Birthdays by month"
    by_day = sorted(
        (c.birthday[1], c.birthday[2], c.name) for c in ordered if c.birthday
    )
    for month, day, name in by_day:
        yield f"  {month:02}/{day:02}  {name}"
    yield ""
    yield "Tags"
    tags = Counter(tag for c in ordered for tag in c.categories)
    for tag, total in sorted(tags.items(), key=lambda t: (-t[1], t[0])):
        yield f"  {tag}: {total}"
    yield ""
    yield f"Diagnostics: {diagnostics.count('error')} errors, {diagnostics.count('warning')} warnings"
    yield from diagnostics.lines()


def main() -> None:
    diagnostics = Diagnostics()
    contacts = []
    for start, props in read_cards(sys.stdin.read(), diagnostics):
        contact = build_contact(start, props, diagnostics)
        if contact is not None:
            contacts.append(contact)
    merged = merge_duplicates(contacts, diagnostics)
    print("\n".join(report(merged, diagnostics)))


if __name__ == "__main__":
    main()
