"""Keep the books of an apiary: hives, queens, inspections and honey.

Every input line starts with an ISO date and records one event:

    DATE hive NAME QUEEN_YEAR           a new colony
    DATE inspect NAME frames=N [mites=N] [queen=yes|no] [temper=1..5]
    DATE treat NAME PRODUCT             blocks harvests for some days
    DATE feed NAME KILOS
    DATE harvest NAME KILOS
    DATE split NAME NEW_NAME
    DATE requeen NAME QUEEN_YEAR
    DATE lost NAME REASON...
    DATE sell KILOS PRICE_PER_KILO
    DATE report

Dates must not go backwards.  Rejected events leave the books unchanged.
"""

import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

# Days to wait after a treatment before honey may be taken.
WAITING_DAYS = {"thymol": 14, "formic": 7, "oxalic": 0, "amitraz": 42}

MITE_THRESHOLD = 9
INSPECTION_INTERVAL = timedelta(days=21)
MAX_QUEEN_AGE = 3
MIN_FRAMES_TO_SPLIT = 8
MAX_FRAMES = 30
CENT = Decimal("0.01")


class BookError(Exception):
    """An event that cannot be entered in the books."""


@dataclass(frozen=True)
class Inspection:
    day: date
    frames: int
    mites: int | None
    queen_seen: bool
    temper: int | None


@dataclass
class Hive:
    name: str
    queen_year: int
    founded: date
    parent: str | None = None
    inspections: list[Inspection] = field(default_factory=list)
    honey_allowed_from: date = date.min
    harvested: Decimal = Decimal(0)
    fed: Decimal = Decimal(0)
    lost_on: date | None = None
    lost_reason: str = ""

    @property
    def last_inspection(self) -> Inspection | None:
        return self.inspections[-1] if self.inspections else None

    @property
    def frames(self) -> int:
        """Frames of bees at the last inspection (0 when never inspected)."""
        return self.last_inspection.frames if self.last_inspection else 0

    def advice(self, today: date) -> list[str]:
        """List what the beekeeper should do about this hive."""
        advice = []
        last = self.last_inspection
        seen = last.day if last else self.founded
        if today - seen > INSPECTION_INTERVAL:
            advice.append(f"inspect (last seen {(today - seen).days} days ago)")
        if last and last.mites is not None and last.mites >= MITE_THRESHOLD:
            advice.append(f"treat against mites ({last.mites} counted)")
        if last and not last.queen_seen:
            advice.append("look for the queen")
        if today.year - self.queen_year >= MAX_QUEEN_AGE:
            advice.append(f"replace the queen of {self.queen_year}")
        if len(self.inspections) >= 2:
            before, now = self.inspections[-2:]
            if now.frames * 3 <= before.frames * 2:
                advice.append(
                    f"colony is shrinking ({before.frames} to {now.frames})"
                )
        return advice


# --- Parsing of values -----------------------------------------------------


def parse_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise BookError(f"'{text}' is not a date") from None


def parse_int(text: str, low: int, high: int) -> int:
    if not text.isdecimal() or not low <= int(text) <= high:
        raise BookError(f"'{text}' is not a number from {low} to {high}")
    return int(text)


def parse_amount(text: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise BookError(f"'{text}' is not an amount") from None
    if not amount.is_finite() or amount <= 0:
        raise BookError(f"'{text}' is not a positive amount")
    return amount


def parse_details(words: list[str]) -> dict[str, str]:
    details = {}
    for word in words:
        key, equals, value = word.partition("=")
        if not equals or key not in {"frames", "mites", "queen", "temper"}:
            raise BookError(f"unexpected detail '{word}'")
        if key in details:
            raise BookError(f"{key} is given twice")
        details[key] = value
    return details


def parse_inspection(day: date, words: list[str]) -> Inspection:
    details = parse_details(words)
    if "frames" not in details:
        raise BookError("an inspection must count the frames")
    queen = details.get("queen", "yes")
    if queen not in ("yes", "no"):
        raise BookError(f"queen must be yes or no, not '{queen}'")
    mites = details.get("mites")
    temper = details.get("temper")
    return Inspection(
        day=day,
        frames=parse_int(details["frames"], 0, MAX_FRAMES),
        mites=None if mites is None else parse_int(mites, 0, 10_000),
        queen_seen=queen == "yes",
        temper=None if temper is None else parse_int(temper, 1, 5),
    )


# --- The books -------------------------------------------------------------


class Apiary:
    """All hives and the honey store."""

    def __init__(self) -> None:
        self.hives: dict[str, Hive] = {}
        self.honey_in_store = Decimal(0)
        self.honey_sold = Decimal(0)
        self.income = Decimal(0)
        self.today = date.min
        self.handlers: dict[str, Callable[[list[str]], None]] = {
            "hive": self.add_hive,
            "inspect": self.inspect,
            "treat": self.treat,
            "feed": self.feed,
            "harvest": self.harvest,
            "split": self.split,
            "requeen": self.requeen,
            "lost": self.lose,
            "sell": self.sell,
            "report": self.report,
        }

    def record(self, line: str) -> None:
        day_text, *words = line.split()
        day = parse_date(day_text)
        if day < self.today:
            raise BookError(f"{day} is before {self.today}")
        if not words:
            raise BookError("nothing happened on this day")
        event, *arguments = words
        if event not in self.handlers:
            raise BookError(f"unknown event '{event}'")
        self.today = day
        self.handlers[event](arguments)

    @property
    def living_hives(self) -> list[Hive]:
        return [hive for hive in self.hives.values() if hive.lost_on is None]

    def find_hive(self, name: str) -> Hive:
        hive = self.hives.get(name)
        if hive is None:
            raise BookError(f"there is no hive '{name}'")
        if hive.lost_on is not None:
            raise BookError(f"hive {name} was lost on {hive.lost_on}")
        return hive

    def require_new_name(self, name: str) -> None:
        if name in self.hives:
            raise BookError(f"the name {name} is already used")

    def parse_queen_year(self, text: str) -> int:
        return parse_int(text, self.today.year - 6, self.today.year)

    # --- Events ------------------------------------------------------------

    def add_hive(self, arguments: list[str]) -> None:
        name, year = expect(arguments, 2)
        self.require_new_name(name)
        queen_year = self.parse_queen_year(year)
        self.hives[name] = Hive(name, queen_year, self.today)

    def inspect(self, arguments: list[str]) -> None:
        if not arguments:
            raise BookError("which hive was inspected?")
        name, *details = arguments
        hive = self.find_hive(name)
        hive.inspections.append(parse_inspection(self.today, details))

    def treat(self, arguments: list[str]) -> None:
        name, product = expect(arguments, 2)
        hive = self.find_hive(name)
        if product not in WAITING_DAYS:
            known = ", ".join(sorted(WAITING_DAYS))
            raise BookError(f"unknown product '{product}' (use {known})")
        allowed = self.today + timedelta(days=WAITING_DAYS[product])
        hive.honey_allowed_from = max(hive.honey_allowed_from, allowed)

    def feed(self, arguments: list[str]) -> None:
        name, kilos = expect(arguments, 2)
        hive = self.find_hive(name)
        hive.fed += parse_amount(kilos)

    def harvest(self, arguments: list[str]) -> None:
        name, kilos = expect(arguments, 2)
        hive = self.find_hive(name)
        amount = parse_amount(kilos)
        if self.today < hive.honey_allowed_from:
            raise BookError(
                f"honey of {name} may not be taken "
                f"before {hive.honey_allowed_from}"
            )
        hive.harvested += amount
        self.honey_in_store += amount

    def split(self, arguments: list[str]) -> None:
        """Move half of the frames, without the queen, to a new hive."""
        name, new_name = expect(arguments, 2)
        hive = self.find_hive(name)
        self.require_new_name(new_name)
        if hive.frames < MIN_FRAMES_TO_SPLIT:
            raise BookError(
                f"{name} has {hive.frames} frames, "
                f"a split needs {MIN_FRAMES_TO_SPLIT}"
            )
        moved = hive.frames // 2
        stays = Inspection(self.today, hive.frames - moved, None, True, None)
        goes = Inspection(self.today, moved, None, False, None)
        # The old counts say nothing about the smaller colony.
        hive.inspections = [stays]
        self.hives[new_name] = Hive(
            new_name,
            self.today.year,
            self.today,
            parent=name,
            inspections=[goes],
            honey_allowed_from=hive.honey_allowed_from,
        )

    def requeen(self, arguments: list[str]) -> None:
        name, year = expect(arguments, 2)
        hive = self.find_hive(name)
        hive.queen_year = self.parse_queen_year(year)

    def lose(self, arguments: list[str]) -> None:
        if len(arguments) < 2:
            raise BookError("a loss needs a hive and a reason")
        name, *reason = arguments
        hive = self.find_hive(name)
        hive.lost_on = self.today
        hive.lost_reason = " ".join(reason)

    def sell(self, arguments: list[str]) -> None:
        kilos, price = map(parse_amount, expect(arguments, 2))
        if kilos > self.honey_in_store:
            raise BookError(
                f"cannot sell {kilos} kg, only {self.honey_in_store} kg in store"
            )
        self.honey_in_store -= kilos
        self.honey_sold += kilos
        self.income += (kilos * price).quantize(CENT)

    # --- Reports -----------------------------------------------------------

    def report(self, arguments: list[str]) -> None:
        expect(arguments, 0)
        print(f"=== Apiary on {self.today}")
        print("hive      queen  frames  honey kg  fed kg")
        for hive in self.living_hives:
            print(
                f"{hive.name:9} {hive.queen_year:5} {hive.frames:7} "
                f"{hive.harvested:9.2f} {hive.fed:7.2f}"
            )
            for advice in hive.advice(self.today):
                print(f"    - {advice}")
        print()

    def print_closing(self) -> None:
        print("=== Closing summary")
        lost = [hive for hive in self.hives.values() if hive.lost_on]
        print(f"hives: {len(self.living_hives)} alive, {len(lost)} lost")
        for hive in lost:
            print(f"  {hive.name}: {hive.lost_reason} ({hive.lost_on})")

        for hive in self.hives.values():
            if hive.parent is None:
                self.print_offspring(hive, depth=1)

        harvested = self.honey_in_store + self.honey_sold
        print(f"honey harvested: {harvested:.2f} kg")
        print(f"honey in store:  {self.honey_in_store:.2f} kg")
        print(f"honey sold:      {self.honey_sold:.2f} kg for {self.income:.2f}")
        best = max(self.hives.values(), key=lambda h: h.harvested, default=None)
        if best and best.harvested:
            print(f"best hive:       {best.name} ({best.harvested:.2f} kg)")

    def print_offspring(self, hive: Hive, depth: int) -> None:
        mark = "" if hive.lost_on is None else " (lost)"
        print(f"{'  ' * depth}{hive.name}{mark}")
        for child in self.hives.values():
            if child.parent == hive.name:
                self.print_offspring(child, depth + 1)


def expect(arguments: list[str], count: int) -> list[str]:
    if len(arguments) != count:
        raise BookError(f"expected {count} values, found {len(arguments)}")
    return arguments


def main() -> None:
    apiary = Apiary()
    for line_number, raw_line in enumerate(sys.stdin, 1):
        line = raw_line.partition("#")[0].strip()
        if not line:
            continue
        try:
            apiary.record(line)
        except BookError as error:
            print(f"line {line_number}: {error}")
    apiary.print_closing()


if __name__ == "__main__":
    main()
