"""A small food-web simulation on a wrapping grid.

Settings, one per line:
    size WIDTH HEIGHT        seed N        steps N        every N
    species NAME key=value ...   (kind=plant|grazer|hunter)
    map ... endmap           rows of species symbols, '.' is open water
    scatter NAME COUNT
    drought STEP LENGTH      plants do not spread during it
Randomness comes from a fixed linear congruential generator.
"""

from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass, fields
from typing import ClassVar, Iterator, Optional


class Lcg:
    MODULUS = 2**31 - 1

    def __init__(self, seed: int) -> None:
        self.state = seed % self.MODULUS or 1

    def below(self, bound: int) -> int:
        self.state = self.state * 48271 % self.MODULUS
        return self.state * bound // self.MODULUS

    def shuffle(self, items: list) -> None:
        for i in range(len(items) - 1, 0, -1):
            j = self.below(i + 1)
            items[i], items[j] = items[j], items[i]


@dataclass(frozen=True)
class Traits:
    name: str
    symbol: str
    kind: str
    spread: int = 15      # plants: percent chance to seed a neighbour
    energy: int = 10      # animals: starting energy
    meal: int = 5         # energy gained per meal
    breed: int = 18       # energy needed to reproduce
    lifespan: int = 40
    eats: str = ""


class SettingError(Exception):
    pass


Spot = tuple[int, int]


class Organism(ABC):
    registry: ClassVar[dict[str, type[Organism]]] = {}
    layer: ClassVar[int]

    def __init_subclass__(cls, kind: Optional[str] = None, **kwargs) -> None:
        super().__init_subclass__(**kwargs)
        if kind:
            cls.registry[kind] = cls

    def __init__(self, traits: Traits) -> None:
        self.traits = traits
        self.age = 0
        self.alive = True

    @abstractmethod
    def act(self, pond: Pond, spot: Spot) -> None:
        """Do one step's worth of living."""


class Plant(Organism, kind="plant"):
    layer = 0

    def act(self, pond: Pond, spot: Spot) -> None:
        if pond.dry or pond.rng.below(100) >= self.traits.spread:
            return
        free = [n for n in pond.neighbours(spot) if n not in pond.plants]
        if free:
            target = free[pond.rng.below(len(free))]
            pond.put(target, Plant(self.traits))
            pond.tally[self.traits.name, "born"] += 1


class Animal(Organism):
    layer = 1

    def __init__(self, traits: Traits) -> None:
        super().__init__(traits)
        self.energy = traits.energy

    def prey_at(self, pond: Pond, spot: Spot) -> Optional[Organism]:
        for layer in (pond.animals, pond.plants):
            prey = layer.get(spot)
            if prey and prey is not self and prey.traits.name in self.traits.eats.split(","):
                return prey
        return None

    def act(self, pond: Pond, spot: Spot) -> None:
        self.energy -= 1
        if self.energy <= 0 or self.age > self.traits.lifespan:
            cause = "starved" if self.energy <= 0 else "aged"
            pond.kill(spot, self, cause)
            return
        target = self.choose(pond, spot)
        if target is None:
            return
        prey = self.prey_at(pond, target)
        if prey:
            pond.kill(target, prey, "eaten")
            self.energy += self.traits.meal
        if target != spot and target not in pond.animals:
            del pond.animals[spot]
            pond.animals[target] = self
            self.reproduce(pond, spot)

    def reproduce(self, pond: Pond, behind: Spot) -> None:
        if self.energy < self.traits.breed:
            return
        child = type(self)(self.traits)
        child.energy = self.energy // 2
        self.energy -= child.energy
        pond.put(behind, child)
        pond.tally[self.traits.name, "born"] += 1

    def choose(self, pond: Pond, spot: Spot) -> Optional[Spot]:
        options = [spot] + list(pond.neighbours(spot))
        food = [n for n in options if self.prey_at(pond, n)]
        if not food:
            food = [n for n in options if n not in pond.animals]
        return food[pond.rng.below(len(food))] if food else None


class Grazer(Animal, kind="grazer"):
    def choose(self, pond: Pond, spot: Spot) -> Optional[Spot]:
        """Flee from anything next door that would eat us."""
        threats = [
            n for n in pond.neighbours(spot)
            if (other := pond.animals.get(n))
            and self.traits.name in other.traits.eats.split(",")
        ]
        if not threats:
            return super().choose(pond, spot)
        free = [n for n in pond.neighbours(spot) if n not in pond.animals]
        if not free:
            return None
        return max(free, key=lambda n: min(pond.distance(n, t) for t in threats))


class Hunter(Animal, kind="hunter"):
    SIGHT = 3

    def choose(self, pond: Pond, spot: Spot) -> Optional[Spot]:
        """Head toward the nearest prey in sight, otherwise wander."""
        eats = self.traits.eats.split(",")
        quarry = [
            (pond.distance(spot, where), where)
            for where, other in pond.animals.items()
            if other.traits.name in eats
        ]
        near = min((q for q in quarry if q[0] <= self.SIGHT), default=None)
        if near is None:
            return super().choose(pond, spot)
        if near[0] == 1:
            return near[1]
        steps = [n for n in pond.neighbours(spot) if n not in pond.animals]
        return min(steps, key=lambda n: pond.distance(n, near[1]), default=None)


class Pond:
    def __init__(self, width: int, height: int, rng: Lcg) -> None:
        self.width = width
        self.height = height
        self.rng = rng
        self.plants: dict[Spot, Plant] = {}
        self.animals: dict[Spot, Animal] = {}
        self.tally: Counter = Counter()
        self.dry = False

    def neighbours(self, spot: Spot) -> Iterator[Spot]:
        x, y = spot
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            yield (x + dx) % self.width, (y + dy) % self.height

    def distance(self, a: Spot, b: Spot) -> int:
        dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
        return min(dx, self.width - dx) + min(dy, self.height - dy)

    def put(self, spot: Spot, organism: Organism) -> None:
        (self.animals if organism.layer else self.plants)[spot] = organism

    def kill(self, spot: Spot, victim: Organism, cause: str) -> None:
        victim.alive = False
        del (self.animals if victim.layer else self.plants)[spot]
        self.tally[victim.traits.name, cause] += 1

    def step(self) -> None:
        actors = sorted(self.plants.items()) + sorted(self.animals.items())
        self.rng.shuffle(actors)
        for spot, organism in actors:
            if not organism.alive:
                continue
            if organism.layer:
                # it may have moved since the list was made
                spot = next(s for s, a in self.animals.items() if a is organism)
            organism.age += 1
            organism.act(self, spot)

    def census(self) -> Counter:
        everything = [*self.plants.values(), *self.animals.values()]
        return Counter(o.traits.name for o in everything)

    def draw(self) -> str:
        rows = []
        for y in range(self.height):
            row = ""
            for x in range(self.width):
                thing = self.animals.get((x, y)) or self.plants.get((x, y))
                row += thing.traits.symbol if thing else "."
            rows.append("  " + row)
        return "\n".join(rows)


@dataclass
class Settings:
    width: int = 12
    height: int = 8
    seed: int = 1
    steps: int = 20
    every: int = 5
    drought_start: int = 0
    drought_length: int = 0


def positive(text: str, limit: int = 1000) -> int:
    if not text.isdigit() or not 0 < int(text) <= limit:
        raise SettingError(f"'{text}' must be between 1 and {limit}")
    return int(text)


def make_traits(name: str, pairs: list[str], known: dict[str, Traits]) -> Traits:
    values: dict = {}
    allowed = {f.name: f.type for f in fields(Traits)} 
    for pair in pairs:
        key, equals, value = pair.partition("=")
        if not equals or key not in allowed or key == "name":
            raise SettingError(f"bad trait '{pair}'")
        values[key] = positive(value) if allowed[key] == "int" else value
    if values.get("kind") not in Organism.registry:
        raise SettingError(f"{name} needs kind=plant, grazer or hunter")
    symbol = values.setdefault("symbol", name[0])
    if len(symbol) != 1 or symbol == "." or any(t.symbol == symbol for t in known.values()):
        raise SettingError(f"symbol '{symbol}' is not available")
    return Traits(name=name, **values)


def load(lines: list[str]) -> tuple[Settings, Pond]:
    settings = Settings()
    species: dict[str, Traits] = {}
    picture: list[str] = []
    scatters: list[tuple[str, int]] = []
    source = iter(enumerate(lines, 1))
    for number, line in source:
        words = line.split("#")[0].split()
        if not words:
            continue
        try:
            match words:
                case ["size", w, h]:
                    settings.width, settings.height = positive(w, 60), positive(h, 40)
                case [("seed" | "steps" | "every") as key, value]:
                    setattr(settings, key, positive(value, 10**6))
                case ["species", name, *pairs]:
                    if name in species:
                        raise SettingError(f"{name} is already defined")
                    species[name] = make_traits(name, pairs, species)
                case ["map"]:
                    for _, row in source:
                        if row.strip() == "endmap":
                            break
                        picture.append(row.strip())
                case ["scatter", name, count] if name in species:
                    scatters.append((name, positive(count)))
                case ["drought", start, length]:
                    settings.drought_start = positive(start)
                    settings.drought_length = positive(length)
                case _:
                    raise SettingError(f"cannot use '{' '.join(words)}'")
        except SettingError as error:
            print(f"setting {number}: {error}")

    pond = Pond(settings.width, settings.height, Lcg(settings.seed))
    by_symbol = {t.symbol: t for t in species.values()}
    for y, row in enumerate(picture):
        for x, char in enumerate(row):
            if char == ".":
                continue
            if x >= pond.width or y >= pond.height or char not in by_symbol:
                print(f"map: ignoring '{char}' at column {x}, row {y}")
                continue
            traits = by_symbol[char]
            pond.put((x, y), Organism.registry[traits.kind](traits))
    for name, count in scatters:
        traits = species[name]
        cls = Organism.registry[traits.kind]
        layer = pond.animals if cls.layer else pond.plants
        free = [(x, y) for y in range(pond.height) for x in range(pond.width)
                if (x, y) not in layer]
        pond.rng.shuffle(free)
        for spot in free[:count]:
            pond.put(spot, cls(traits))
    return settings, pond


def main() -> None:
    settings, pond = load(sys.stdin.read().splitlines())
    if not pond.plants and not pond.animals:
        print("the pond is empty")
        return
    names = sorted(pond.census())
    print("step " + " ".join(f"{n:>7}" for n in names))
    print("   0 " + " ".join(f"{pond.census()[n]:>7}" for n in names))
    print(pond.draw())
    dry_steps = range(settings.drought_start,
                      settings.drought_start + settings.drought_length)
    gone: dict[str, int] = {}
    for step in range(1, settings.steps + 1):
        pond.dry = step in dry_steps
        pond.step()
        census = pond.census()
        for name in names:
            if not census[name]:
                gone.setdefault(name, step)
        if step % settings.every == 0 or step == settings.steps:
            flag = "  (drought)" if pond.dry else ""
            print(f"{step:>4} " + " ".join(f"{census[n]:>7}" for n in names) + flag)
    print(pond.draw())
    for name in names:
        counts = {k: v for (who, k), v in sorted(pond.tally.items()) if who == name}
        fate = f"extinct at step {gone[name]}" if name in gone else "survived"
        detail = ", ".join(f"{k} {v}" for k, v in counts.items())
        print(f"{name}: {fate}; {detail or 'nothing happened'}")


if __name__ == "__main__":
    main()
