"""Summarise a foodborne outbreak line list.

Input has two sections of comma-separated values:

    [cases]
    id,age,sex,onset,ill,foods
    P01,34,F,2026-03-02 18:00,yes,salad;chicken
    [meal]
    2026-03-02 12:00

"ill" is yes or no, "foods" is a semicolon-separated list and "onset" is
empty for people who stayed well. The report gives a case summary, an
epidemic curve, incubation times and food-specific risk ratios.
"""
import csv
import math
import statistics
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

TIME_FORMAT = "%Y-%m-%d %H:%M"
BIN_HOURS = 6
AGE_BANDS = ((0, 17), (18, 39), (40, 64), (65, 120))
FIELDS = ["id", "age", "sex", "onset", "ill", "foods"]


@dataclass(frozen=True)
class Person:
    ident: str
    age: int
    sex: str
    onset: datetime | None
    ill: bool
    foods: frozenset


@dataclass(frozen=True)
class FoodRisk:
    food: str
    exposed_ill: int
    exposed: int
    unexposed_ill: int
    unexposed: int

    @property
    def attack_exposed(self):
        return self.exposed_ill / self.exposed if self.exposed else None

    @property
    def attack_unexposed(self):
        return self.unexposed_ill / self.unexposed if self.unexposed else None

    def risk_ratio(self):
        """Return (ratio, low, high) with a 95% interval, or None."""
        a, c = self.exposed_ill, self.unexposed_ill
        n1, n0 = self.exposed, self.unexposed
        if not n1 or not n0:
            return None
        if a == 0 or c == 0:
            # Haldane correction keeps the logarithm finite.
            a, c, n1, n0 = a + 0.5, c + 0.5, n1 + 1, n0 + 1
        ratio = (a / n1) / (c / n0)
        spread = 1.96 * math.sqrt(1 / a - 1 / n1 + 1 / c - 1 / n0)
        return ratio, ratio * math.exp(-spread), ratio * math.exp(spread)


def parse_time(text):
    try:
        return datetime.strptime(text, TIME_FORMAT)
    except ValueError:
        raise ValueError(f"bad date/time '{text}'") from None


def parse_person(row):
    if len(row) != len(FIELDS):
        raise ValueError(f"expected {len(FIELDS)} fields, found {len(row)}")
    ident, age_text, sex, onset_text, ill_text, foods = (c.strip() for c in row)
    if not ident:
        raise ValueError("missing id")
    if not age_text.isdigit() or int(age_text) > 120:
        raise ValueError(f"bad age '{age_text}'")
    if sex.upper() not in ("F", "M", "U"):
        raise ValueError(f"bad sex '{sex}'")
    if ill_text.lower() not in ("yes", "no"):
        raise ValueError(f"ill must be yes or no, not '{ill_text}'")
    ill = ill_text.lower() == "yes"
    onset = parse_time(onset_text) if onset_text else None
    if onset and not ill:
        raise ValueError(f"{ident} has an onset but is not ill")
    eaten = frozenset(f.strip().lower() for f in foods.split(";") if f.strip())
    return Person(ident, int(age_text), sex.upper(), onset, ill, eaten)


def load(lines):
    people, meal, problems = {}, None, []
    section = None
    for number, line in enumerate(lines, 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        if text.startswith("["):
            section = text.strip("[]").lower()
            if section not in ("cases", "meal"):
                problems.append(f"line {number}: unknown section {text}")
            continue
        try:
            if section == "meal":
                meal = parse_time(text)
            elif section == "cases":
                row = next(csv.reader([text]))
                if [c.strip().lower() for c in row] == FIELDS:
                    continue
                person = parse_person(row)
                if person.ident in people:
                    raise ValueError(f"duplicate id {person.ident}")
                people[person.ident] = person
            else:
                raise ValueError("data outside a known section")
        except ValueError as error:
            problems.append(f"line {number}: {error}")
    return list(people.values()), meal, problems


def print_summary(people):
    cases = [p for p in people if p.ill]
    print(f"Interviewed: {len(people)}   Ill: {len(cases)}   "
          f"Attack rate: {len(cases) / len(people):.1%}")
    ages = [p.age for p in cases]
    if ages:
        print(f"Case ages: median {statistics.median(ages):g}, "
              f"range {min(ages)}-{max(ages)}")
    sexes = Counter(p.sex for p in cases)
    print("Case sex: " + (", ".join(
        f"{sex}={count}" for sex, count in sorted(sexes.items())) or "none"))
    print("\nAttack rate by age")
    for low, high in AGE_BANDS:
        band = [p for p in people if low <= p.age <= high]
        if band:
            ill = sum(p.ill for p in band)
            print(f"  {low:>3}-{high:<3} {ill:3}/{len(band):<3} "
                  f"{ill / len(band):6.1%}")


def print_curve(onsets):
    print(f"\nEpidemic curve ({BIN_HOURS}-hour bins)")
    if not onsets:
        print("  no onset times recorded")
        return
    first = min(onsets)
    start = first.replace(hour=first.hour - first.hour % BIN_HOURS, minute=0)
    width = timedelta(hours=BIN_HOURS)
    bins = Counter((onset - start) // width for onset in onsets)
    for index in range(max(bins) + 1):
        label = (start + index * width).strftime("%m-%d %H:%M")
        print(f"  {label} | {'#' * bins[index]}")


def print_incubation(onsets, meal):
    print("\nIncubation")
    if meal is None:
        print("  meal time unknown")
        return
    hours = sorted((t - meal) / timedelta(hours=1) for t in onsets)
    early = sum(h < 0 for h in hours)
    if early:
        print(f"  {early} onset(s) before the meal excluded")
    hours = [h for h in hours if h >= 0]
    if not hours:
        print("  no usable onsets")
        return
    median = statistics.median(hours)
    print(f"  min {hours[0]:.1f} h, median {median:.1f} h, "
          f"max {hours[-1]:.1f} h")
    if median < 8:
        suggestion = "preformed toxin (e.g. S. aureus, B. cereus)"
    elif median < 16:
        suggestion = "C. perfringens"
    elif median <= 48:
        suggestion = "norovirus or Salmonella"
    else:
        suggestion = "Campylobacter, E. coli or parasites"
    print(f"  timing is compatible with: {suggestion}")


def food_risks(people):
    foods = sorted(set().union(*(p.foods for p in people)))
    for food in foods:
        ate = [p for p in people if food in p.foods]
        rest = [p for p in people if food not in p.foods]
        yield FoodRisk(food, sum(p.ill for p in ate), len(ate),
                       sum(p.ill for p in rest), len(rest))


def percent(value):
    return "   -  " if value is None else f"{value:6.1%}"


def print_food_table(people):
    print("\nFood-specific attack rates")
    print(f"  {'food':<12} {'ate':>7} {'not':>7}     RR  (95% CI)")
    ranked = []
    for risk in food_risks(people):
        estimate = risk.risk_ratio()
        ranked.append((-(estimate[0] if estimate else 0), risk.food,
                       risk, estimate))
    suspects = []
    for _, food, risk, estimate in sorted(ranked, key=lambda r: r[:2]):
        row = (f"  {food:<12} {percent(risk.attack_exposed):>7} "
               f"{percent(risk.attack_unexposed):>7}")
        if estimate is None:
            print(row + "     not estimable")
            continue
        ratio, low, high = estimate
        print(row + f" {ratio:6.2f}  ({low:.2f}-{high:.2f})")
        total_ill = risk.exposed_ill + risk.unexposed_ill
        if low > 1 and total_ill and risk.exposed_ill / total_ill >= 0.5:
            suspects.append(food)
    print("\nLikely vehicle: " + (", ".join(suspects) or "none identified"))


def main():
    people, meal, problems = load(sys.stdin)
    if problems:
        print("Rejected lines")
        for problem in problems:
            print(f"  {problem}")
        print()
    if not people:
        print("No usable records.")
        return
    print_summary(people)
    onsets = [p.onset for p in people if p.onset]
    print_curve(onsets)
    print_incubation(onsets, meal)
    print_food_table(people)


if __name__ == "__main__":
    main()
