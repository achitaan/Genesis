"""Match applicants to hospital posts with deferred acceptance.

Input lines:

    hospital NAME CAPACITY: applicant applicant ...
    applicant NAME: hospital hospital ...
    propose applicants|hospitals     choose which side proposes and match
    check NAME=HOSPITAL ...          test a hand-made matching for stability
    why APPLICANT HOSPITAL           explain why a pair was not matched

Preference lists run from most to least wanted; anybody missing from a list
is unacceptable.  Matching works on pairs that find each other acceptable.
"""

import sys
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass


class InputError(Exception):
    pass


@dataclass(frozen=True)
class Hospital:
    name: str
    capacity: int
    ranking: Mapping[str, int]


@dataclass(frozen=True)
class Applicant:
    name: str
    ranking: Mapping[str, int]


@dataclass(frozen=True)
class Market:
    """Both sides, with rankings reduced to mutually acceptable pairs."""

    hospitals: Mapping[str, Hospital]
    applicants: Mapping[str, Applicant]


# A matching maps each placed applicant to a hospital.
Matching = dict[str, str]


@dataclass(frozen=True)
class BlockingPair:
    applicant: str
    hospital: str
    reason: str


def rank(names: Iterable[str]) -> dict[str, int]:
    return {name: position for position, name in enumerate(names, 1)}


def build_market(
    capacities: Mapping[str, int],
    hospital_lists: Mapping[str, list[str]],
    applicant_lists: Mapping[str, list[str]],
) -> Market:
    hospitals = {
        name: Hospital(
            name,
            capacity,
            rank(
                a
                for a in hospital_lists[name]
                if name in applicant_lists.get(a, ())
            ),
        )
        for name, capacity in capacities.items()
    }
    applicants = {
        name: Applicant(
            name,
            rank(h for h in wanted if name in hospital_lists.get(h, ())),
        )
        for name, wanted in applicant_lists.items()
    }
    return Market(hospitals, applicants)


# --- Algorithms ------------------------------------------------------------


def staff_of(matching: Matching) -> dict[str, list[str]]:
    staff: dict[str, list[str]] = {}
    for applicant, hospital in matching.items():
        staff.setdefault(hospital, []).append(applicant)
    return staff


def match_applicants_proposing(market: Market) -> tuple[Matching, int]:
    """Return the applicant-optimal matching and the number of proposals."""
    remaining = {
        name: deque(applicant.ranking)
        for name, applicant in market.applicants.items()
    }
    accepted: dict[str, list[str]] = {name: [] for name in market.hospitals}
    waiting = deque(market.applicants)
    proposals = 0

    while waiting:
        applicant = waiting.popleft()
        if not remaining[applicant]:
            continue
        hospital = market.hospitals[remaining[applicant].popleft()]
        proposals += 1
        staff = accepted[hospital.name]
        staff.append(applicant)
        if len(staff) > hospital.capacity:
            worst = max(staff, key=hospital.ranking.__getitem__)
            staff.remove(worst)
            waiting.append(worst)

    matching = {
        applicant: hospital
        for hospital, staff in accepted.items()
        for applicant in staff
    }
    return matching, proposals


def match_hospitals_proposing(market: Market) -> tuple[Matching, int]:
    """Return the hospital-optimal matching and the number of offers."""
    remaining = {
        name: deque(hospital.ranking)
        for name, hospital in market.hospitals.items()
    }
    vacancies = {name: h.capacity for name, h in market.hospitals.items()}
    matching: Matching = {}
    waiting = deque(market.hospitals)
    offers = 0

    while waiting:
        hospital = waiting.popleft()
        while vacancies[hospital] and remaining[hospital]:
            applicant = remaining[hospital].popleft()
            offers += 1
            current = matching.get(applicant)
            ranking = market.applicants[applicant].ranking
            if current is not None:
                if ranking[current] < ranking[hospital]:
                    continue
                vacancies[current] += 1
                waiting.append(current)
            matching[applicant] = hospital
            vacancies[hospital] -= 1
    return matching, offers


def find_blocking_pairs(
    market: Market, matching: Matching
) -> list[BlockingPair]:
    """List pairs who would both rather have each other."""
    staff = staff_of(matching)
    pairs = []
    for applicant in market.applicants.values():
        current = matching.get(applicant.name)
        for name in applicant.ranking:
            if name == current:
                break
            hospital = market.hospitals[name]
            employed = staff.get(name, [])
            if len(employed) < hospital.capacity:
                pairs.append(
                    BlockingPair(applicant.name, name, "has a free post")
                )
                continue
            if not employed:
                continue
            worst = max(employed, key=hospital.ranking.__getitem__)
            if hospital.ranking[applicant.name] < hospital.ranking[worst]:
                pairs.append(
                    BlockingPair(applicant.name, name, f"prefers them to {worst}")
                )
    return pairs


def validate_matching(market: Market, matching: Matching) -> None:
    for applicant, hospital in matching.items():
        if hospital not in market.applicants[applicant].ranking:
            raise InputError(f"{applicant} and {hospital} do not accept each other")
    for name, staff in staff_of(matching).items():
        capacity = market.hospitals[name].capacity
        if len(staff) > capacity:
            raise InputError(f"{name} has {len(staff)} people for {capacity} posts")


# --- Reports ---------------------------------------------------------------


def print_matching(market: Market, matching: Matching) -> None:
    staff = staff_of(matching)
    for hospital in market.hospitals.values():
        employed = sorted(
            staff.get(hospital.name, []), key=hospital.ranking.__getitem__
        )
        people = ", ".join(f"{a} (#{hospital.ranking[a]})" for a in employed)
        filled = f"{len(employed)}/{hospital.capacity}"
        print(f"  {hospital.name:10} {filled:>5}  {people or '-'}")

    unplaced = [name for name in market.applicants if name not in matching]
    print(f"  unplaced: {', '.join(unplaced) or 'none'}")
    if matching:
        choices = [
            market.applicants[a].ranking[h] for a, h in matching.items()
        ]
        average = sum(choices) / len(choices)
        first = choices.count(1)
        print(f"  first choices: {first}, average choice: {average:.2f}")


def explain(
    market: Market, matching: Matching, applicant: str, hospital: str
) -> str:
    current = matching.get(applicant)
    if current == hospital:
        return f"{applicant} is matched to {hospital}"
    wanted = market.applicants[applicant].ranking
    if hospital not in wanted:
        return f"{applicant} and {hospital} do not accept each other"
    if current is not None and wanted[current] < wanted[hospital]:
        return f"{applicant} prefers {current} to {hospital}"
    ranking = market.hospitals[hospital].ranking
    if market.hospitals[hospital].capacity == 0:
        return f"{hospital} has no posts"
    worst = max(staff_of(matching)[hospital], key=ranking.__getitem__)
    return f"{hospital} is full and prefers {worst} to {applicant}"


# --- Commands --------------------------------------------------------------


class Session:
    """Collects the lists and answers the commands."""

    def __init__(self) -> None:
        self.capacities: dict[str, int] = {}
        self.hospital_lists: dict[str, list[str]] = {}
        self.applicant_lists: dict[str, list[str]] = {}
        self.matching: Matching | None = None

    @property
    def market(self) -> Market:
        return build_market(
            self.capacities, self.hospital_lists, self.applicant_lists
        )

    def declare(self, header: list[str], choices: list[str]) -> None:
        if len(set(choices)) != len(choices):
            raise InputError("a preference list names somebody twice")
        match header:
            case ["hospital", name, capacity]:
                if not capacity.isdecimal():
                    raise InputError(f"bad capacity '{capacity}'")
                self.require_new(name)
                self.capacities[name] = int(capacity)
                self.hospital_lists[name] = choices
            case ["applicant", name]:
                self.require_new(name)
                self.applicant_lists[name] = choices
            case _:
                raise InputError(f"cannot declare '{' '.join(header)}'")
        self.matching = None

    def require_new(self, name: str) -> None:
        if name in self.capacities or name in self.applicant_lists:
            raise InputError(f"{name} is already declared")

    def require_pair(self, applicant: str, hospital: str) -> None:
        if applicant not in self.applicant_lists:
            raise InputError(f"unknown applicant '{applicant}'")
        if hospital not in self.capacities:
            raise InputError(f"unknown hospital '{hospital}'")

    def warn_unknown_names(self) -> None:
        for owner, choices in self.hospital_lists.items():
            for name in choices:
                if name not in self.applicant_lists:
                    print(f"  note: {owner} lists unknown applicant {name}")
        for owner, choices in self.applicant_lists.items():
            for name in choices:
                if name not in self.capacities:
                    print(f"  note: {owner} lists unknown hospital {name}")

    def propose(self, side: str) -> None:
        market = self.market
        match side:
            case "applicants":
                self.matching, count = match_applicants_proposing(market)
            case "hospitals":
                self.matching, count = match_hospitals_proposing(market)
            case _:
                raise InputError(f"'{side}' cannot propose")
        print(f"{side} propose ({count} proposals):")
        self.warn_unknown_names()
        print_matching(market, self.matching)

    def check(self, assignments: list[str]) -> None:
        matching: Matching = {}
        for assignment in assignments:
            applicant, equals, hospital = assignment.partition("=")
            if not equals:
                raise InputError(f"expected NAME=HOSPITAL, found '{assignment}'")
            self.require_pair(applicant, hospital)
            if applicant in matching:
                raise InputError(f"{applicant} is assigned twice")
            matching[applicant] = hospital
        market = self.market
        validate_matching(market, matching)

        pairs = find_blocking_pairs(market, matching)
        print(f"check: {'unstable' if pairs else 'stable'}")
        for pair in pairs:
            print(f"  {pair.applicant} wants {pair.hospital}, which {pair.reason}")

    def why(self, applicant: str, hospital: str) -> None:
        self.require_pair(applicant, hospital)
        if self.matching is None:
            raise InputError("nothing has been matched yet")
        print("why:", explain(self.market, self.matching, applicant, hospital))

    def execute(self, line: str) -> None:
        header, colon, choices = line.partition(":")
        if colon:
            self.declare(header.split(), choices.split())
            return
        match line.split():
            case ["propose", side]:
                self.propose(side)
            case ["check", *assignments]:
                self.check(assignments)
            case ["why", applicant, hospital]:
                self.why(applicant, hospital)
            case _:
                raise InputError(f"cannot understand '{line}'")


def main() -> None:
    session = Session()
    for line_number, raw_line in enumerate(sys.stdin, 1):
        line = raw_line.partition("#")[0].strip()
        if not line:
            continue
        try:
            session.execute(line)
        except InputError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
