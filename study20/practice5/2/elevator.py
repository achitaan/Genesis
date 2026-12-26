"""Tick-based simulation of a bank of elevators.

Commands (one per line, '#' starts a comment):
    building FLOORS CARS [CAPACITY]   create a building; cars start at floor 1
    policy nearest|balanced           choose how calls are assigned to cars
    call TIME NAME FROM TO            a passenger appears at TIME
    disable CAR / enable CAR          take a car out of service or return it
    step N                            advance N ticks
    run                               advance until everybody has arrived
    status                            show every car
    report                            show waiting and travel statistics
"""

import sys
from enum import Enum

DEFAULT_CAPACITY = 4
RUN_LIMIT = 5000


class Direction(Enum):
    UP = 1
    IDLE = 0
    DOWN = -1

    @classmethod
    def between(cls, origin, target):
        if target > origin:
            return cls.UP
        if target < origin:
            return cls.DOWN
        return cls.IDLE


class SimulationError(Exception):
    """A command could not be carried out."""


class Passenger:
    def __init__(self, name, origin, target, appears):
        self.name = name
        self.origin = origin
        self.target = target
        self.appears = appears
        self.boarded = None
        self.arrived = None

    @property
    def direction(self):
        return Direction.between(self.origin, self.target)

    @property
    def wait(self):
        return self.boarded - self.appears

    @property
    def ride(self):
        return self.arrived - self.boarded


class Car:
    def __init__(self, number, capacity):
        self.number = number
        self.capacity = capacity
        self.floor = 1
        self.direction = Direction.IDLE
        self.riders = []
        self.pickups = []
        self.in_service = True
        self.distance = 0

    @property
    def load(self):
        return len(self.riders) + len(self.pickups)

    def stops(self):
        # A full car does not bother to stop for people it cannot take.
        floors = {rider.target for rider in self.riders}
        if len(self.riders) < self.capacity:
            floors |= {caller.origin for caller in self.pickups}
        return floors

    def choose_direction(self):
        """Keep going while there is work ahead, otherwise turn around."""
        stops = self.stops()
        above = any(floor > self.floor for floor in stops)
        below = any(floor < self.floor for floor in stops)
        if self.direction is Direction.DOWN:
            preference = [(below, Direction.DOWN), (above, Direction.UP)]
        else:
            preference = [(above, Direction.UP), (below, Direction.DOWN)]
        for wanted, direction in preference:
            if wanted:
                return direction
        return Direction.IDLE

    def exchange(self, now):
        """Let people off and on at this floor; return a list of log messages."""
        messages = []
        for rider in [r for r in self.riders if r.target == self.floor]:
            self.riders.remove(rider)
            rider.arrived = now
            messages.append(f"{rider.name} leaves at floor {self.floor}")
        for caller in [p for p in self.pickups if p.origin == self.floor]:
            if len(self.riders) >= self.capacity:
                break
            self.pickups.remove(caller)
            self.riders.append(caller)
            caller.boarded = now
            messages.append(f"{caller.name} boards for floor {caller.target}")
        return messages

    def tick(self, now):
        """Spend one tick either with the doors open or moving one floor."""
        messages = self.exchange(now)
        if messages:
            return messages
        self.direction = self.choose_direction()
        self.floor += self.direction.value
        self.distance += abs(self.direction.value)
        return []

    def describe(self):
        if not self.in_service:
            return f"car {self.number}: floor {self.floor}, out of service"
        names = ", ".join(r.name for r in self.riders) or "empty"
        text = f"car {self.number}: floor {self.floor}, {self.direction.name.lower()}, {names}"
        if self.pickups:
            text += "; will collect " + ", ".join(p.name for p in self.pickups)
        return text


class NearestPolicy:
    """Prefer the closest car, counting a detour if it is heading away."""

    name = "nearest"

    def cost(self, car, passenger, floors):
        gap = abs(car.floor - passenger.origin)
        heading = Direction.between(car.floor, passenger.origin)
        if car.direction in (Direction.IDLE, heading) or gap == 0:
            return gap
        return gap + floors


class BalancedPolicy:
    """Prefer the car with the fewest people to serve."""

    name = "balanced"

    def cost(self, car, passenger, floors):
        return car.load * floors + abs(car.floor - passenger.origin)


POLICIES = {policy.name: policy for policy in (NearestPolicy(), BalancedPolicy())}


class Building:
    def __init__(self, floors, cars, capacity, policy):
        self.floors = floors
        self.cars = [Car(number, capacity) for number in range(1, cars + 1)]
        self.policy = policy
        self.now = 0
        self.upcoming = []
        self.unassigned = []
        self.passengers = []

    def add_call(self, passenger):
        for floor in (passenger.origin, passenger.target):
            if not 1 <= floor <= self.floors:
                raise SimulationError(f"floor {floor} does not exist (1-{self.floors})")
        if passenger.direction is Direction.IDLE:
            raise SimulationError(f"{passenger.name} is already on floor {passenger.target}")
        if passenger.appears < self.now:
            raise SimulationError(f"time {passenger.appears} has passed (now {self.now})")
        if any(p.name == passenger.name for p in self.passengers):
            raise SimulationError(f"passenger {passenger.name} already exists")
        self.passengers.append(passenger)
        self.upcoming.append(passenger)

    def car(self, number):
        if not 1 <= number <= len(self.cars):
            raise SimulationError(f"there is no car {number}")
        return self.cars[number - 1]

    def disable(self, number):
        car = self.car(number)
        if not car.in_service:
            raise SimulationError(f"car {number} is already out of service")
        if car.riders:
            raise SimulationError(f"car {number} has passengers on board")
        car.in_service = False
        car.direction = Direction.IDLE
        self.unassigned = car.pickups + self.unassigned
        car.pickups = []

    def enable(self, number):
        car = self.car(number)
        if car.in_service:
            raise SimulationError(f"car {number} is already in service")
        car.in_service = True

    def assign_calls(self):
        available = [car for car in self.cars if car.in_service]
        if not available:
            return
        for passenger in self.unassigned:
            best = min(
                available,
                key=lambda car: (self.policy.cost(car, passenger, self.floors), car.number),
            )
            best.pickups.append(passenger)
            print(f"[{self.now:>3}] {passenger.name} calls from floor "
                  f"{passenger.origin}: car {best.number} assigned")
        self.unassigned = []

    def tick(self):
        arriving = [p for p in self.upcoming if p.appears <= self.now]
        self.upcoming = [p for p in self.upcoming if p.appears > self.now]
        self.unassigned.extend(arriving)
        self.assign_calls()
        for car in self.cars:
            if car.in_service:
                for message in car.tick(self.now):
                    print(f"[{self.now:>3}] car {car.number}: {message}")
        self.now += 1

    @property
    def finished(self):
        return all(p.arrived is not None for p in self.passengers)

    def run(self):
        if not any(car.in_service for car in self.cars):
            raise SimulationError("every car is out of service")
        deadline = self.now + RUN_LIMIT
        while not self.finished:
            if self.now >= deadline:
                raise SimulationError(f"still busy after {RUN_LIMIT} ticks")
            self.tick()

    def report(self):
        done = [p for p in self.passengers if p.arrived is not None]
        print(f"time {self.now}: {len(done)} of {len(self.passengers)} passengers delivered")
        if done:
            for passenger in done:
                print(f"  {passenger.name:<8} {passenger.origin:>2} -> {passenger.target:<2} "
                      f"waited {passenger.wait:>2}, rode {passenger.ride:>2}")
            print(f"  average wait {sum(p.wait for p in done) / len(done):.1f}, "
                  f"longest wait {max(p.wait for p in done)}, "
                  f"average ride {sum(p.ride for p in done) / len(done):.1f}")
        for car in self.cars:
            print(f"  car {car.number} travelled {car.distance} floors")


class Console:
    """Parses commands and applies them to the current building."""

    def __init__(self):
        self.building = None
        self.policy = POLICIES["nearest"]

    def execute(self, line):
        name, *args = line.split()
        handler = getattr(self, f"cmd_{name.lower()}", None)
        if handler is None:
            raise SimulationError(f"unknown command '{name}'")
        handler(args)

    def require_building(self):
        if self.building is None:
            raise SimulationError("no building yet; use 'building FLOORS CARS'")
        return self.building

    @staticmethod
    def number(text, what, minimum=1):
        try:
            value = int(text)
        except ValueError:
            raise SimulationError(f"{what} must be a whole number, not '{text}'") from None
        if value < minimum:
            raise SimulationError(f"{what} must be at least {minimum}")
        return value

    @staticmethod
    def expect(args, usage, *counts):
        if len(args) not in counts:
            raise SimulationError(f"usage: {usage}")

    def cmd_building(self, args):
        self.expect(args, "building FLOORS CARS [CAPACITY]", 2, 3)
        floors = self.number(args[0], "floors", 2)
        cars = self.number(args[1], "cars")
        capacity = self.number(args[2], "capacity") if len(args) == 3 else DEFAULT_CAPACITY
        self.building = Building(floors, cars, capacity, self.policy)
        print(f"building with {floors} floors, {cars} cars holding {capacity} each")

    def cmd_policy(self, args):
        self.expect(args, "policy nearest|balanced", 1)
        if args[0] not in POLICIES:
            raise SimulationError(f"unknown policy '{args[0]}' (try {', '.join(POLICIES)})")
        self.policy = POLICIES[args[0]]
        if self.building:
            self.building.policy = self.policy
        print(f"policy is now {self.policy.name}")

    def cmd_call(self, args):
        self.expect(args, "call TIME NAME FROM TO", 4)
        time, name, origin, target = args
        passenger = Passenger(name, self.number(origin, "floor"), self.number(target, "floor"),
                              self.number(time, "time", 0))
        self.require_building().add_call(passenger)

    def cmd_disable(self, args):
        self.expect(args, "disable CAR", 1)
        self.require_building().disable(self.number(args[0], "car"))
        print(f"car {args[0]} taken out of service")

    def cmd_enable(self, args):
        self.expect(args, "enable CAR", 1)
        self.require_building().enable(self.number(args[0], "car"))
        print(f"car {args[0]} back in service")

    def cmd_step(self, args):
        self.expect(args, "step N", 1)
        building = self.require_building()
        for _ in range(min(self.number(args[0], "step count"), RUN_LIMIT)):
            building.tick()
        print(f"time is now {building.now}")

    def cmd_run(self, args):
        self.expect(args, "run", 0)
        building = self.require_building()
        building.run()
        print(f"everybody delivered; time is now {building.now}")

    def cmd_status(self, args):
        self.expect(args, "status", 0)
        for car in self.require_building().cars:
            print(car.describe())

    def cmd_report(self, args):
        self.expect(args, "report", 0)
        self.require_building().report()


def main():
    console = Console()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            console.execute(line)
        except SimulationError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
