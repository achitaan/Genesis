#!/usr/bin/env python3
"""Scale recipes, convert units, cost them and schedule the cooking.

    price INGREDIENT AMOUNT UNIT COST
    recipe NAME serves N
      item AMOUNT UNIT INGREDIENT
      step ID MINUTES RESOURCE [after ID,ID] : description
    end
    cook NAME
    shop NAME:SERVINGS ...
"""
from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from decimal import ROUND_CEILING, Decimal
from fractions import Fraction
from functools import cache, reduce, wraps
from graphlib import CycleError, TopologicalSorter
from itertools import groupby
from operator import add, attrgetter
from typing import NamedTuple


class KitchenError(Exception):
    pass


class UnitMismatch(KitchenError):
    def __init__(self, ingredient: str, left: str, right: str) -> None:
        super().__init__(f"{ingredient}: cannot mix {left} and {right}")
        self.ingredient = ingredient
        self.dimensions = (left, right)


class ParseError(KitchenError):
    def __init__(self, line_no: int, message: str) -> None:
        super().__init__(f"line {line_no}: {message}")


class Unit(NamedTuple):
    name: str
    dimension: str
    factor: Fraction


UNITS = {
    name: Unit(name, dimension, Fraction(factor))
    for dimension, table in {
        "mass": {"g": 1, "kg": 1000, "oz": "28.35", "lb": "453.6"},
        "volume": {"ml": 1, "l": 1000, "tsp": 5, "tbsp": 15, "cup": 240},
        "count": {"pc": 1, "dozen": 12},
    }.items()
    for name, factor in table.items()
}


class Quantity(NamedTuple):
    """An amount held in the base unit of its dimension."""

    base: Fraction
    dimension: str

    @classmethod
    def of(cls, amount: str, unit: str) -> Quantity:
        if unit not in UNITS:
            raise KitchenError(f"unknown unit {unit!r}")
        try:
            value = sum(map(Fraction, amount.split("+")))
        except (ValueError, ZeroDivisionError):
            raise KitchenError(f"bad amount {amount!r}") from None
        if value <= 0:
            raise KitchenError(f"amount must be positive, got {amount}")
        return cls(value * UNITS[unit].factor, UNITS[unit].dimension)

    def combine(self, other: Quantity, name: str) -> Quantity:
        if self.dimension != other.dimension:
            raise UnitMismatch(name, self.dimension, other.dimension)
        return self._replace(base=self.base + other.base)

    def times(self, ratio: Fraction) -> Quantity:
        return self._replace(base=self.base * ratio)

    def __str__(self) -> str:
        unit = best_unit(self.dimension, self.base)
        return f"{mixed(self.base / unit.factor)} {unit.name}"


PREFERRED = {"mass": ("kg", "g"), "count": ("dozen", "pc"),
             "volume": ("l", "cup", "tbsp", "tsp", "ml")}


@cache
def best_unit(dimension: str, base: Fraction) -> Unit:
    """Largest unit giving at least 1 and a tidy denominator."""
    options = [UNITS[n] for n in PREFERRED[dimension]]
    for unit in options:
        value = base / unit.factor
        if value >= 1 and value.denominator <= 8:
            return unit
    return options[-1]


def mixed(value: Fraction) -> str:
    if value.denominator > 16:
        return f"{float(value):.1f}"
    whole, rest = divmod(value.numerator, value.denominator)
    if not rest:
        return str(whole)
    part = f"{rest}/{value.denominator}"
    return f"{whole} {part}" if whole else part


def duration(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return f"{hours}h {rest:02}m" if hours else f"{rest}m"


@dataclass(frozen=True)
class Step:
    ident: str
    minutes: int
    resource: str
    after: tuple[str, ...]
    text: str


class Slot(NamedTuple):
    start: int
    end: int
    step: Step


@dataclass
class Recipe:
    name: str
    serves: int
    items: dict[str, Quantity] = field(default_factory=dict)
    steps: dict[str, Step] = field(default_factory=dict)

    def add_item(self, name: str, quantity: Quantity) -> None:
        if name in self.items:
            quantity = self.items[name].combine(quantity, name)
        self.items[name] = quantity

    def scaled(self, servings: int) -> Recipe:
        if servings < 1:
            raise KitchenError("servings must be at least 1")
        ratio = Fraction(servings, self.serves)
        items = {n: q.times(ratio) for n, q in self.items.items()}
        return replace(self, serves=servings, items=items)

    def schedule(self, capacity: dict[str, int]) -> Iterator[Slot]:
        """Greedy list scheduling, longest ready step first."""
        sorter = TopologicalSorter(
            {s.ident: s.after for s in self.steps.values()})
        for step in self.steps.values():
            if missing := set(step.after) - self.steps.keys():
                raise KitchenError(
                    f"step {step.ident} waits for unknown {min(missing)}")
        try:
            sorter.prepare()
        except CycleError as exc:
            raise KitchenError(f"steps form a cycle: "
                               f"{' -> '.join(exc.args[1])}") from None
        free = {res: [0] * n for res, n in capacity.items()}
        finished: dict[str, int] = {}
        ready: list[str] = []
        while sorter.is_active():
            ready.extend(sorter.get_ready())
            ready.sort(key=lambda i: (-self.steps[i].minutes, i))
            step = self.steps[ready.pop(0)]
            lanes = free.setdefault(step.resource, [0])
            lane = min(range(len(lanes)), key=lanes.__getitem__)
            earliest = max((finished[i] for i in step.after), default=0)
            start = max(earliest, lanes[lane])
            lanes[lane] = finished[step.ident] = start + step.minutes
            sorter.done(step.ident)
            yield Slot(start, start + step.minutes, step)


class Price(NamedTuple):
    pack: Quantity
    cost: Decimal

    def packs_for(self, need: Quantity, name: str) -> int:
        if need.dimension != self.pack.dimension:
            raise UnitMismatch(name, need.dimension, self.pack.dimension)
        ratio = need.base / self.pack.base
        return -(-ratio.numerator // ratio.denominator)


def money(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_CEILING):>8}"


@contextmanager
def section(title: str) -> Iterator[None]:
    print(f"\n{title}\n{'=' * len(title)}")
    try:
        yield
    finally:
        print("-" * len(title))


class Kitchen:
    capacity = {"cook": 1, "oven": 1, "hob": 4, "none": 99}

    def __init__(self) -> None:
        self.recipes: dict[str, Recipe] = {}
        self.prices: dict[str, Price] = {}
        self.draft: Recipe | None = None

    def recipe(self, name: str) -> Recipe:
        try:
            return self.recipes[name]
        except KeyError:
            raise KitchenError(f"no recipe {name!r}") from None

    def price(self, ingredient: str, amount: str, unit: str,
              cost: str) -> None:
        self.prices[ingredient] = Price(Quantity.of(amount, unit),
                                        Decimal(cost))

    def cook(self, name: str) -> None:
        recipe = self.recipe(name)
        slots = sorted(recipe.schedule(self.capacity),
                       key=lambda s: (s.start, s.step.ident))
        if not slots:
            raise KitchenError(f"{name} has no steps")
        makespan = max(map(attrgetter("end"), slots))
        with section(f"Plan for {name} ({duration(makespan)})"):
            scale = max(1, -(-makespan // 40))
            for start, end, step in slots:
                bar = " " * (start // scale) + "#" * max(
                    1, (end - start) // scale)
                print(f"{start:>4}-{end:<4}{step.resource:<5}|{bar:<40}| "
                      f"{step.text}")

    def shop(self, *orders: str) -> None:
        if not orders:
            raise KitchenError("nothing ordered")
        needs: list[tuple[str, Quantity]] = []
        for order in orders:
            name, _, servings = order.partition(":")
            base = self.recipe(name)
            scaled = base.scaled(int(servings or base.serves))
            needs.extend(scaled.items.items())
        needs.sort(key=lambda pair: pair[0])
        with section("Shopping list"):
            grand = Decimal(0)
            for item, group in groupby(needs, key=lambda pair: pair[0]):
                try:
                    total = reduce(lambda a, b: a.combine(b, item),
                                   (q for _, q in group))
                    if (price := self.prices.get(item)) is None:
                        print(f"[ ] {item:<14}{str(total):>12}  unpriced")
                        continue
                    packs = price.packs_for(total, item)
                except UnitMismatch as exc:
                    print(f"[!] {exc}")
                    continue
                cost = price.cost * packs
                grand = add(grand, cost)
                print(f"[ ] {item:<14}{str(total):>12}{packs:>4} x "
                      f"{str(price.pack):<8}{money(cost)}")
            print(f"{'to pay':<39}{money(grand)}")

    # Lines that only make sense inside a recipe block.
    def item(self, amount: str, unit: str, *name: str) -> None:
        if not name:
            raise KitchenError("item needs a name")
        self.draft.add_item(" ".join(name), Quantity.of(amount, unit))

    def step(self, ident: str, minutes: str, resource: str,
             *rest: str) -> None:
        head, sep, text = " ".join(rest).partition(":")
        if not sep:
            raise KitchenError("step needs ': description'")
        after: tuple[str, ...] = ()
        match head.split():
            case ["after", names]:
                after = tuple(names.split(","))
            case []:
                pass
            case other:
                raise KitchenError(f"unexpected {' '.join(other)!r}")
        if ident in self.draft.steps:
            raise KitchenError(f"duplicate step {ident}")
        self.draft.steps[ident] = Step(ident, int(minutes), resource, after,
                                       text.strip())

    def begin(self, name: str, keyword: str, serves: str) -> None:
        if keyword != "serves" or int(serves) < 1:
            raise KitchenError("expected: recipe NAME serves N")
        self.draft = Recipe(name, int(serves))

    def end(self) -> None:
        self.recipes[self.draft.name] = self.draft
        print(f"stored {self.draft.name}: {len(self.draft.items)} items, "
              f"{len(self.draft.steps)} steps")
        self.draft = None


def inside(expected: bool) -> Callable:
    def decorate(method: Callable) -> Callable:
        @wraps(method)
        def check(kitchen: Kitchen, *args: str) -> None:
            if (kitchen.draft is not None) != expected:
                where = "inside" if expected else "outside"
                raise KitchenError(
                    f"'{method.__name__}' only works {where} a recipe")
            method(kitchen, *args)
        return check
    return decorate


DISPATCH: dict[str, Callable] = {
    **{n: inside(False)(getattr(Kitchen, n))
       for n in ("price", "cook", "shop")},
    **{n: inside(True)(getattr(Kitchen, n)) for n in ("item", "step", "end")},
    "recipe": inside(False)(Kitchen.begin),
}


def run(lines: Iterable[str]) -> None:
    kitchen = Kitchen()
    for line_no, line in enumerate(lines, 1):
        words = line.split()
        if not words or words[0] == "#":
            continue
        verb, *args = words
        try:
            if (handler := DISPATCH.get(verb)) is None:
                raise ParseError(line_no, f"unknown keyword {verb!r}")
            handler(kitchen, *args)
        except ParseError as exc:
            print(exc)
        except KitchenError as exc:
            print(ParseError(line_no, str(exc)))
        except (TypeError, ValueError, ArithmeticError):
            print(ParseError(line_no, f"malformed '{verb}' line"))
    if kitchen.draft:
        print(f"unterminated recipe {kitchen.draft.name}")


if __name__ == "__main__":
    run(sys.stdin)
