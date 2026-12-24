"""Brewery planner: recipes, ingredient stock and fermenter bookings.

Input is a series of blocks (ingredients and recipes) followed by orders.
"""

import sys
from dataclasses import dataclass, field


class BrewError(Exception):
    pass


@dataclass
class Malt:
    name: str
    points: float  # gravity points per kg per litre
    colour: float  # EBC
    price: float
    stock: float = 0.0
    unit = "kg"


@dataclass
class Hop:
    name: str
    alpha: float  # percent
    price: float
    stock: float = 0.0
    unit = "g"


@dataclass
class Yeast:
    name: str
    attenuation: float  # percent
    days: int
    price: float
    stock: float = 0.0
    unit = "pkt"


@dataclass
class Recipe:
    name: str
    litres: float = 100.0
    malts: list = field(default_factory=list)  # (Malt, kg)
    hops: list = field(default_factory=list)  # (Hop, grams, boil minutes)
    yeast: Yeast | None = None
    efficiency: float = 0.72

    def check(self):
        if not self.malts:
            raise BrewError(f"recipe {self.name} has no malt")
        if self.yeast is None:
            raise BrewError(f"recipe {self.name} has no yeast")

    @property
    def original_gravity(self):
        points = sum(m.points * kg for m, kg in self.malts)
        return 1 + points * self.efficiency / self.litres / 1000

    @property
    def final_gravity(self):
        excess = self.original_gravity - 1
        return 1 + excess * (1 - self.yeast.attenuation / 100)

    @property
    def abv(self):
        return (self.original_gravity - self.final_gravity) * 131.25

    @property
    def bitterness(self):
        """International bitterness units by a simplified Tinseth formula."""
        bigness = 1.65 * 0.000125 ** (self.original_gravity - 1)
        total = 0.0
        for hop, grams, minutes in self.hops:
            time_factor = (1 - 2.718281828 ** (-0.04 * minutes)) / 4.15
            total += bigness * time_factor * hop.alpha * grams * 10 / self.litres
        return total

    @property
    def colour(self):
        mcu = sum(m.colour * kg for m, kg in self.malts) / self.litres
        return 7.9 * mcu ** 0.69

    def bill(self, scale):
        """Total quantity of each ingredient for a scaled brew."""
        needed = {}
        for malt, kg in self.malts:
            needed[malt.name] = needed.get(malt.name, 0) + kg * scale
        for hop, grams, _ in self.hops:
            needed[hop.name] = needed.get(hop.name, 0) + grams * scale
        packets = max(1, -int(-self.litres * scale // 100))
        needed[self.yeast.name] = needed.get(self.yeast.name, 0) + packets
        return needed


class Pantry:
    def __init__(self):
        self.items = {}

    def define(self, item):
        if item.name in self.items:
            raise BrewError(f"ingredient {item.name} defined twice")
        self.items[item.name] = item

    def get(self, name, kind=None):
        item = self.items.get(name)
        if item is None:
            raise BrewError(f"unknown ingredient {name}")
        if kind is not None and not isinstance(item, kind):
            raise BrewError(f"{name} is not a {kind.__name__.lower()}")
        return item

    def shortages(self, bill):
        return {name: amount - self.items[name].stock
                for name, amount in bill.items()
                if amount > self.items[name].stock + 1e-9}

    def take(self, bill):
        cost = 0.0
        for name, amount in bill.items():
            item = self.items[name]
            item.stock -= amount
            cost += amount * item.price
        return cost


@dataclass
class Booking:
    recipe: Recipe
    start: int
    end: int
    litres: float
    cost: float


class Fermenter:
    def __init__(self, name, capacity):
        self.name = name
        self.capacity = capacity
        self.bookings = []

    def earliest_start(self, day, length):
        for booking in sorted(self.bookings, key=lambda b: b.start):
            if day + length <= booking.start:
                break
            day = max(day, booking.end)
        return day


class Brewery:
    def __init__(self):
        self.pantry = Pantry()
        self.recipes = {}
        self.fermenters = []
        self.spent = 0.0

    def recipe(self, name):
        if name not in self.recipes:
            raise BrewError(f"unknown recipe {name}")
        return self.recipes[name]

    def schedule(self, recipe, litres, day):
        scale = litres / recipe.litres
        length = recipe.yeast.days
        fitting = [f for f in self.fermenters if f.capacity >= litres]
        if not fitting:
            raise BrewError(f"no fermenter holds {litres:g} L")
        bill = recipe.bill(scale)
        short = self.pantry.shortages(bill)
        if short:
            detail = ", ".join(
                f"{amount:.1f} {self.pantry.items[n].unit} {n}"
                for n, amount in sorted(short.items()))
            raise BrewError(f"short of {detail}")
        # Prefer the earliest start, then the snuggest vessel.
        start, _, _, vessel = min(
            (f.earliest_start(day, length), f.capacity, f.name, f) for f in fitting)
        cost = self.pantry.take(bill)
        self.spent += cost
        vessel.bookings.append(Booking(recipe, start, start + length, litres, cost))
        return vessel, vessel.bookings[-1]


class Reader:
    """Turns input lines into brewery actions."""

    def __init__(self, brewery, out):
        self.brewery = brewery
        self.out = out
        self.open_recipe = None

    def say(self, text):
        self.out.write(text + "\n")

    def handle(self, words):
        if self.open_recipe is not None:
            self.recipe_line(words)
            return
        match words:
            case ["malt", name, points, colour, price]:
                self.brewery.pantry.define(
                    Malt(name, amount(points), amount(colour), amount(price)))
            case ["hop", name, alpha, price]:
                self.brewery.pantry.define(Hop(name, amount(alpha), amount(price)))
            case ["yeast", name, attenuation, days, price]:
                if not 0 < amount(attenuation) <= 100:
                    raise BrewError("attenuation must be between 0 and 100")
                self.brewery.pantry.define(Yeast(
                    name, amount(attenuation), whole(days), amount(price)))
            case ["buy", name, quantity]:
                item = self.brewery.pantry.get(name)
                item.stock += amount(quantity)
                self.say(f"stock {name}: {item.stock:.1f} {item.unit}")
            case ["fermenter", name, capacity]:
                if any(f.name == name for f in self.brewery.fermenters):
                    raise BrewError(f"fermenter {name} already exists")
                self.brewery.fermenters.append(Fermenter(name, amount(capacity)))
            case ["recipe", name, litres]:
                if amount(litres) == 0:
                    raise BrewError("recipe volume must be positive")
                self.open_recipe = Recipe(name, amount(litres))
            case ["card", name]:
                self.card(self.brewery.recipe(name))
            case ["brew", name, litres, "day", day]:
                self.brew(name, amount(litres), whole(day))
            case ["pantry"]:
                self.pantry()
            case _:
                raise BrewError(f"cannot understand '{' '.join(words)}'")

    def recipe_line(self, words):
        recipe, pantry = self.open_recipe, self.brewery.pantry
        match words:
            case ["grain", name, kg]:
                recipe.malts.append((pantry.get(name, Malt), amount(kg)))
            case ["boil", name, grams, minutes]:
                recipe.hops.append(
                    (pantry.get(name, Hop), amount(grams), amount(minutes)))
            case ["pitch", name]:
                recipe.yeast = pantry.get(name, Yeast)
            case ["efficiency", percent]:
                recipe.efficiency = amount(percent) / 100
            case ["end"]:
                self.open_recipe = None
                recipe.check()
                self.brewery.recipes[recipe.name] = recipe
                self.say(f"recipe {recipe.name} saved")
            case _:
                raise BrewError(f"unexpected line in recipe {recipe.name}")

    def card(self, recipe):
        self.say(f"[{recipe.name}] {recipe.litres:g} L")
        self.say(f"  OG {recipe.original_gravity:.3f}  FG {recipe.final_gravity:.3f}"
                 f"  ABV {recipe.abv:.1f}%")
        self.say(f"  IBU {recipe.bitterness:.0f}  EBC {recipe.colour:.0f}")
        for malt, kg in recipe.malts:
            self.say(f"  {kg:6.1f} kg  {malt.name}")
        for hop, grams, minutes in sorted(recipe.hops, key=lambda h: -h[2]):
            self.say(f"  {grams:6.0f} g   {hop.name} @ {minutes:g} min")

    def brew(self, name, litres, day):
        if litres == 0:
            raise BrewError("brew volume must be positive")
        recipe = self.brewery.recipe(name)
        vessel, booking = self.brewery.schedule(recipe, litres, day)
        delay = booking.start - day
        note = f" (delayed {delay} d)" if delay else ""
        self.say(f"brew {name} {litres:g} L in {vessel.name}: days "
                 f"{booking.start}-{booking.end}{note}, cost {booking.cost:.2f}")

    def pantry(self):
        self.say("pantry:")
        for name, item in sorted(self.brewery.pantry.items.items()):
            self.say(f"  {name:<12}{item.stock:8.1f} {item.unit}")

    def report(self):
        self.say("=== schedule ===")
        for vessel in self.brewery.fermenters:
            self.say(f"{vessel.name} ({vessel.capacity:g} L)")
            for b in sorted(vessel.bookings, key=lambda b: b.start):
                self.say(f"  {b.start:>4}-{b.end:<4} {b.recipe.name} {b.litres:g} L")
            if not vessel.bookings:
                self.say("  idle")
        self.say(f"ingredients used: {self.brewery.spent:.2f}")


def amount(text):
    try:
        value = float(text)
    except ValueError:
        raise BrewError(f"'{text}' is not a number") from None
    if not 0 <= value < float("inf"):
        raise BrewError(f"'{text}' is out of range")
    return value


def whole(text):
    if not text.isdigit():
        raise BrewError(f"'{text}' is not a whole number")
    return int(text)


def main():
    reader = Reader(Brewery(), sys.stdout)
    for number, line in enumerate(sys.stdin, 1):
        words = line.partition(";")[0].split()
        if not words:
            continue
        try:
            reader.handle(words)
        except BrewError as error:
            reader.say(f"! line {number}: {error}")
    if reader.open_recipe is not None:
        reader.say(f"! recipe {reader.open_recipe.name} was never closed")
    reader.report()


if __name__ == "__main__":
    main()
