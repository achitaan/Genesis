"""Plan fish tank stocking and simulate the nitrogen cycle day by day."""

import sys
from dataclasses import dataclass, field


class AquariumError(Exception):
    pass


@dataclass(frozen=True)
class Species:
    name: str
    size_cm: float
    min_temp: float
    max_temp: float
    min_school: int
    temperament: str  # "peaceful", "nippy" or "predator"
    long_fins: bool = False

    @property
    def bioload(self):
        """Ammonia produced per fish per day, in milligrams."""
        return self.size_cm ** 1.5 / 2


CATALOG = {
    s.name: s for s in (
        Species("neon", 3.5, 20, 26, 6, "peaceful"),
        Species("guppy", 5, 22, 28, 3, "peaceful", long_fins=True),
        Species("barb", 7, 22, 27, 5, "nippy"),
        Species("betta", 6.5, 24, 30, 1, "nippy", long_fins=True),
        Species("cory", 6, 22, 26, 4, "peaceful"),
        Species("angel", 15, 24, 30, 1, "predator", long_fins=True),
        Species("goldfish", 18, 10, 22, 1, "peaceful", long_fins=True),
        Species("oscar", 30, 23, 28, 1, "predator"),
    )
}


@dataclass
class Water:
    """Dissolved nitrogen compounds, all held as total milligrams."""

    ammonia: float = 0.0
    nitrite: float = 0.0
    nitrate: float = 0.0

    def dilute(self, fraction):
        self.ammonia *= 1 - fraction
        self.nitrite *= 1 - fraction
        self.nitrate *= 1 - fraction


@dataclass
class Filter:
    """Two bacterial colonies, measured in milligrams they convert per day."""

    ammonia_eaters: float = 2.0
    nitrite_eaters: float = 1.0
    capacity: float = 400.0

    def process(self, water):
        first = min(water.ammonia, self.ammonia_eaters)
        water.ammonia -= first
        water.nitrite += first
        second = min(water.nitrite, self.nitrite_eaters)
        water.nitrite -= second
        water.nitrate += second
        self.ammonia_eaters = self._adapt(self.ammonia_eaters, first, water.ammonia)
        self.nitrite_eaters = self._adapt(self.nitrite_eaters, second, water.nitrite)

    def _adapt(self, colony, eaten, leftover):
        if leftover > 0:
            return min(self.capacity, colony * 1.25 + 0.5)
        # A starved colony shrinks towards what it is actually fed.
        return max(1.0, colony - (colony - eaten) * 0.1)

    def clean(self):
        self.ammonia_eaters *= 0.6
        self.nitrite_eaters *= 0.6


@dataclass
class Tank:
    name: str
    litres: float
    temperature: float = 25.0
    fish: dict = field(default_factory=dict)
    plants: int = 0
    water: Water = field(default_factory=Water)
    filter: Filter = field(default_factory=Filter)
    day: int = 0
    deaths: int = 0
    stress: int = 0

    def add(self, species, count):
        self.fish[species] = self.fish.get(species, 0) + count

    def remove(self, species, count):
        have = self.fish.get(species, 0)
        if count > have:
            raise AquariumError(f"only {have} {species.name} in {self.name}")
        if count == have:
            del self.fish[species]
        else:
            self.fish[species] = have - count

    @property
    def total_cm(self):
        return sum(s.size_cm * n for s, n in self.fish.items())

    def concentration(self, milligrams):
        return milligrams / self.litres

    def warnings(self):
        found = []
        for species, count in self.fish.items():
            if not species.min_temp <= self.temperature <= species.max_temp:
                found.append(f"{species.name} wants {species.min_temp:g}-"
                             f"{species.max_temp:g} C, tank is {self.temperature:g} C")
            if count < species.min_school:
                found.append(f"{species.name} needs a group of {species.min_school}, "
                             f"has {count}")
        found += self._conflicts()
        if self.total_cm > self.litres:
            found.append(f"overstocked: {self.total_cm:g} cm of fish "
                         f"in {self.litres:g} L")
        return found

    def _conflicts(self):
        found = []
        for a in self.fish:
            for b in self.fish:
                if a.temperament == "nippy" and b.long_fins and a != b:
                    found.append(f"{a.name} may nip the fins of {b.name}")
                if a.temperament == "predator" and b.size_cm * 3 < a.size_cm:
                    found.append(f"{a.name} may eat {b.name}")
        for species, count in self.fish.items():
            if species.name == "betta" and count > 1:
                found.append("bettas will fight each other")
        return found

    def step(self, feeding):
        """Advance one day and return any notable events."""
        self.day += 1
        waste = sum(s.bioload * n for s, n in self.fish.items()) * feeding
        self.water.ammonia += waste
        self.filter.process(self.water)
        uptake = self.plants * 3.0
        self.water.nitrate = max(0.0, self.water.nitrate - uptake)
        return self._check_health()

    def _check_health(self):
        toxic = (self.concentration(self.water.ammonia) > 1.0
                 or self.concentration(self.water.nitrite) > 1.0
                 or self.concentration(self.water.nitrate) > 80.0)
        self.stress = self.stress + 1 if toxic else 0
        if self.stress < 3 or not self.fish:
            return []
        # The largest species suffers first; ties go to the name.
        victim = max(self.fish, key=lambda s: (s.size_cm, s.name))
        self.remove(victim, 1)
        self.deaths += 1
        return [f"day {self.day}: one {victim.name} died in {self.name}"]

    def readings(self):
        w = self.water
        return (f"NH3 {self.concentration(w.ammonia):.2f}  "
                f"NO2 {self.concentration(w.nitrite):.2f}  "
                f"NO3 {self.concentration(w.nitrate):.2f} mg/L")


class Workshop:
    def __init__(self):
        self.tanks = {}
        self.feeding = 1.0
        self.commands = {
            "tank": (self.new_tank, 2),
            "temp": (self.set_temperature, 2),
            "add": (self.add_fish, 3),
            "remove": (self.remove_fish, 3),
            "plant": (self.plant, 2),
            "feed": (self.set_feeding, 1),
            "run": (self.run, 1),
            "change": (self.change_water, 2),
            "clean": (self.clean, 1),
            "show": (self.show, 1),
        }

    def tank(self, name):
        try:
            return self.tanks[name]
        except KeyError:
            raise AquariumError(f"no tank called {name}") from None

    def new_tank(self, name, litres):
        if name in self.tanks:
            raise AquariumError(f"tank {name} already exists")
        self.tanks[name] = Tank(name, number(litres, 10, 5000))
        print(f"set up {name} ({self.tanks[name].litres:g} L)")

    def set_temperature(self, name, degrees):
        self.tank(name).temperature = number(degrees, 4, 35)

    def add_fish(self, name, species_name, count):
        tank = self.tank(name)
        species = lookup(species_name)
        tank.add(species, int(number(count, 1, 200)))
        print(f"added {count} {species.name} to {name}")
        for warning in tank.warnings():
            print(f"  ! {warning}")

    def remove_fish(self, name, species_name, count):
        self.tank(name).remove(lookup(species_name), int(number(count, 1, 200)))
        print(f"removed {count} {species_name} from {name}")

    def plant(self, name, count):
        self.tank(name).plants += int(number(count, 1, 100))

    def set_feeding(self, level):
        self.feeding = number(level, 0, 3)

    def run(self, days):
        if not self.tanks:
            raise AquariumError("there are no tanks to run")
        for _ in range(int(number(days, 1, 365))):
            for tank in self.tanks.values():
                for event in tank.step(self.feeding):
                    print(event)
        for tank in self.tanks.values():
            print(f"{tank.name} day {tank.day}: {tank.readings()}")

    def change_water(self, name, percent):
        tank = self.tank(name)
        share = number(percent.rstrip("%"), 1, 90)
        tank.water.dilute(share / 100)
        print(f"changed {share:g}% in {name}: {tank.readings()}")

    def clean(self, name):
        self.tank(name).filter.clean()
        print(f"rinsed the filter of {name}")

    def show(self, name):
        tank = self.tank(name)
        print(f"== {tank.name}: {tank.litres:g} L at {tank.temperature:g} C, "
              f"{tank.plants} plants, {tank.deaths} losses")
        for species, count in sorted(tank.fish.items(), key=lambda i: i[0].name):
            print(f"   {species.name:<10}x{count}")
        if not tank.fish:
            print("   (no fish)")
        print(f"   {tank.readings()}")
        for warning in tank.warnings():
            print(f"   ! {warning}")

    def execute(self, line):
        verb, *args = line.split()
        if verb not in self.commands:
            raise AquariumError(f"unknown command {verb}")
        action, arity = self.commands[verb]
        if len(args) != arity:
            raise AquariumError(f"{verb} takes {arity} argument(s)")
        action(*args)


def lookup(name):
    if name not in CATALOG:
        raise AquariumError(f"unknown species {name}")
    return CATALOG[name]


def number(text, low, high):
    try:
        value = float(text)
    except ValueError:
        raise AquariumError(f"not a number: {text}") from None
    if not low <= value <= high:
        raise AquariumError(f"{text} is outside {low}..{high}")
    return value


def main():
    workshop = Workshop()
    for index, line in enumerate(sys.stdin, 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            workshop.execute(line)
        except AquariumError as error:
            print(f"line {index}: {error}")


if __name__ == "__main__":
    main()
