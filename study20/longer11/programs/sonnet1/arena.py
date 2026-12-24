#!/usr/bin/env python3
"""Let teams of fighters, described on standard input, fight each other."""
import re
import sys
from dataclasses import dataclass, field
from itertools import permutations

MAX_ROUNDS = 50
MAX_TEAM = 5

STAT_RANGES = {"health": (1, 999), "speed": (0, 99), "guard": (0, 99)}
EVENTS = ("start", "hurt", "fall", "kill")
SKILL_TARGETS = ("front", "back", "weakest", "all", "self", "hurt", "team")
TRAIT_TARGETS = SKILL_TARGETS + ("cause",)
INSTANT_EFFECTS = ("hit", "leech", "heal")
LASTING_EFFECTS = ("poison", "shield", "might", "weak", "haste", "slow",
                   "armour")
CURABLE = ("poison", "weak", "slow", "stun")


class CommandError(Exception):
    """A command or line failed; the message is printed with its line number."""


# ---------------------------------------------------------------- descriptions

@dataclass(frozen=True)
class Effect:
    kind: str
    amount: int = 0
    turns: int = 0

    def __str__(self):
        if self.kind == "cure":
            return "cure"
        if self.kind == "stun":
            return f"stun for {self.turns}"
        if self.kind in INSTANT_EFFECTS:
            return f"{self.kind} {self.amount}"
        return f"{self.kind} {self.amount} for {self.turns}"


@dataclass(frozen=True)
class Skill:
    name: str
    target: str
    wait: int
    effects: tuple


@dataclass(frozen=True)
class Trait:
    event: str
    target: str
    effects: tuple


@dataclass
class Description:
    name: str
    stats: dict = field(default_factory=dict)
    skills: list = field(default_factory=list)
    traits: list = field(default_factory=list)

    def lines(self):
        yield f"fighter {self.name}"
        for stat in STAT_RANGES:
            yield f"  {stat} {self.stats[stat]}"
        for s in self.skills:
            effects = ", ".join(map(str, s.effects))
            yield f"  skill {s.name} {s.target} wait {s.wait}: {effects}"
        for t in self.traits:
            effects = ", ".join(map(str, t.effects))
            yield f"  trait {t.event} {t.target}: {effects}"
        yield "end"


# ---------------------------------------------------------------- parsing

def is_name(word):
    return re.fullmatch(r"[a-z]+", word) is not None and word != "vs"


def is_number(word):
    return re.fullmatch(r"[0-9]+", word) is not None


class Numbers:
    """Converts numbers, remembering the first one that is out of range.

    A line's form is checked completely before ranges are reported.
    """

    def __init__(self):
        self.bad = None

    def __call__(self, word, low, high):
        if not is_number(word):
            raise CommandError("malformed line")
        value = int(word)
        if not low <= value <= high and self.bad is None:
            self.bad = word
        return value


def parse_effects(words, numbers):
    """Parse the comma separated EFFECTs."""
    groups = [[]]
    for word in words:
        if word == ",":
            groups.append([])
        else:
            groups[-1].append(word)
    effects = []
    for group in groups:
        match group:
            case ["cure"]:
                effects.append(Effect("cure"))
            case ["stun", "for", turns]:
                effects.append(Effect("stun", turns=numbers(turns, 1, 20)))
            case [kind, amount] if kind in INSTANT_EFFECTS:
                effects.append(Effect(kind, numbers(amount, 1, 99)))
            case [kind, amount, "for", turns] if kind in LASTING_EFFECTS:
                effects.append(Effect(
                    kind, numbers(amount, 1, 99), numbers(turns, 1, 20)))
            case _:
                raise CommandError("malformed line")
    return tuple(effects)


def parse_block_line(description, words):
    """Add one line of a fighter block to the description."""
    numbers = Numbers()
    match words:
        case [("health" | "speed" | "guard") as stat, word]:
            value = numbers(word, *STAT_RANGES[stat])
            if stat in description.stats:
                raise CommandError(f"{stat} is given twice")
            add = lambda: description.stats.__setitem__(stat, value)
        case ["skill", name, target, "wait", wait, ":", *rest] if (
                is_name(name) and target in SKILL_TARGETS):
            wait = numbers(wait, 0, 20)
            skill = Skill(name, target, wait, parse_effects(rest, numbers))
            if any(s.name == name for s in description.skills):
                raise CommandError(f"skill {name} already exists")
            add = lambda: description.skills.append(skill)
        case ["trait", event, target, ":", *rest] if (
                event in EVENTS and target in TRAIT_TARGETS):
            trait = Trait(event, target, parse_effects(rest, numbers))
            add = lambda: description.traits.append(trait)
        case _:
            raise CommandError("malformed line")
    if numbers.bad is not None:
        raise CommandError(f"bad number {numbers.bad}")
    add()


def block_words(line):
    return line.replace(":", " : ").replace(",", " , ").split()


# ---------------------------------------------------------------- the fight

class Combatant:
    """A fighter taking part in one fight."""

    def __init__(self, description, side, position):
        self.description = description
        self.side = side
        self.label = f"{'LR'[side]}{position} {description.name}"
        self.full_health = description.stats["health"]
        self.health = self.full_health
        self.guard = description.stats["guard"]
        self.states = {}  # name -> [amount, turns left]
        self.ready_from = [0] * len(description.skills)  # turn numbers
        self.turns = 0
        self.dealt = self.taken = self.healed = 0

    @property
    def alive(self):
        return self.health > 0

    @property
    def speed(self):
        return (self.description.stats["speed"]
                + self.amount("haste") - self.amount("slow"))

    def amount(self, state):
        return self.states[state][0] if state in self.states else 0


class Fight:
    """One fight. `log` receives the lines of the account, if given."""

    def __init__(self, left, right, log=None):
        self.sides = [
            [Combatant(d, side, i) for i, d in enumerate(team, 1)]
            for side, team in enumerate((left, right))]
        self.everyone = self.sides[0] + self.sides[1]
        self.log = log
        self.events = []  # (event, fighter, cause)
        self.round = 0
        self.outcome = None  # 0 or 1: winning side; "draw" or "timeout"

    def tell(self, *parts):
        if self.log:
            self.log("".join(map(str, parts)))

    def run(self):
        for fighter in self.everyone:
            self.fire_traits("start", fighter, None)
        if self.is_over():
            return self
        for self.round in range(1, MAX_ROUNDS + 1):
            self.tell("round ", self.round)
            waiting = list(self.everyone)
            while True:
                ready = [f for f in waiting if f.alive]
                if not ready:
                    break
                # max() keeps the first of equals, which is the fight order.
                fighter = max(ready, key=lambda f: f.speed)
                waiting.remove(fighter)
                self.take_turn(fighter)
                if self.outcome is not None:
                    return self
        self.outcome = "timeout"
        return self

    def is_over(self):
        alive = [any(f.alive for f in side) for side in self.sides]
        if all(alive):
            return False
        self.outcome = (
            0 if alive[0] else 1 if alive[1] else "draw")
        return True

    def result(self):
        if self.outcome == "timeout":
            return f"draw after {MAX_ROUNDS} rounds"
        if self.outcome == "draw":
            return f"draw in round {self.round}"
        living = ", ".join(
            f"{f.label} {f.health}"
            for f in self.sides[self.outcome] if f.alive)
        side = ("left", "right")[self.outcome]
        return f"{side} wins in round {self.round}: {living}"

    def take_turn(self, fighter):
        fighter.turns += 1
        if "poison" in fighter.states:
            self.tell(fighter.label, " suffers from poison")
            self.lose(fighter, fighter.amount("poison"), None)
            self.process_events()
            if self.is_over() or not fighter.alive:
                return
        if "stun" in fighter.states:
            self.tell(fighter.label, " is stunned")
        else:
            self.use_skill(fighter)
            self.process_events()
            if self.is_over() or not fighter.alive:
                return
        for name, state in list(fighter.states.items()):
            state[1] -= 1
            if not state[1]:
                del fighter.states[name]

    def use_skill(self, fighter):
        for index, skill in enumerate(fighter.description.skills):
            if fighter.turns < fighter.ready_from[index]:
                continue
            targets = self.targets(fighter, skill.target, None)
            if targets:
                self.tell(fighter.label, " uses ", skill.name)
                fighter.ready_from[index] = fighter.turns + skill.wait + 1
                self.apply(fighter, targets, skill.effects, True)
                return
        self.tell(fighter.label, " rests")

    def targets(self, actor, kind, cause):
        if kind == "self":
            return [actor] if actor.alive else []
        if kind == "cause":
            return [cause] if cause and cause.alive else []
        side = actor.side if kind in ("team", "hurt") else 1 - actor.side
        living = [f for f in self.sides[side] if f.alive]
        if not living or kind in ("all", "team"):
            return living
        if kind == "front":
            return living[:1]
        if kind == "back":
            return living[-1:]
        if kind == "weakest":
            return [min(living, key=lambda f: f.health)]
        worst = max(living, key=lambda f: f.full_health - f.health)
        return [worst] if worst.health < worst.full_health else []

    def fire_traits(self, event, fighter, cause):
        for trait in fighter.description.traits:
            if trait.event != event:
                continue
            if not fighter.alive and event != "fall":
                continue
            targets = self.targets(fighter, trait.target, cause)
            if targets:
                self.tell(fighter.label, " reacts to ", event)
                self.apply(fighter, targets, trait.effects, False)

    def process_events(self):
        events, self.events = self.events, []
        for event in events:
            self.fire_traits(*event)

    def apply(self, actor, targets, effects, causes_events):
        for effect in effects:
            for target in targets:
                if target.alive:
                    self.apply_one(actor, target, effect)
        if not causes_events:
            self.events = []

    def apply_one(self, actor, target, effect):
        kind = effect.kind
        if kind in ("hit", "leech"):
            lost = self.strike(actor, target, effect.amount)
            if kind == "leech" and actor.alive:
                self.gain(actor, lost)
        elif kind == "heal":
            self.gain(target, effect.amount)
        elif kind == "cure":
            for state in CURABLE:
                target.states.pop(state, None)
            self.tell("  ", target.label, " is cured")
        else:
            target.states[kind] = [effect.amount, effect.turns]
            amount = "" if kind == "stun" else f" {effect.amount}"
            self.tell("  ", target.label, " gets ", kind, amount,
                      " for ", effect.turns)

    def strike(self, actor, target, strength):
        damage = max(1, strength + actor.amount("might")
                     - actor.amount("weak") - target.guard
                     - target.amount("armour"))
        blocked = min(target.amount("shield"), damage)
        if blocked:
            target.states["shield"][0] -= blocked
            if not target.states["shield"][0]:
                del target.states["shield"]
        lost = self.lose(target, damage - blocked, actor, blocked)
        actor.dealt += lost
        if not target.alive:
            self.events.append(("kill", actor, None))
        return lost

    def lose(self, target, amount, cause, blocked=0):
        """Take health away, record the events and return what was lost."""
        lost = min(amount, target.health)
        target.health -= lost
        target.taken += lost
        if self.log:
            prefix = f"blocks {blocked}, " if blocked else ""
            rest = f"{target.health} left" if target.alive else "falls"
            self.tell(f"  {target.label} {prefix}loses {lost}, {rest}")
        if not target.alive:
            self.events.append(("fall", target, cause))
        elif lost:
            self.events.append(("hurt", target, cause))
        return lost

    def gain(self, target, amount):
        gained = min(amount, target.full_health - target.health)
        target.health += gained
        target.healed += gained
        self.tell("  ", target.label, " gains ", gained, ", ",
                  target.health, " left")


def find_best(candidates, size, enemies):
    """The best team of `size` different fighters and its finished fight."""
    best = None
    # permutations() follows the order of description, so only a strictly
    # better team replaces an earlier one.
    for team in permutations(candidates, size):
        fight = Fight(team, enemies).run()
        rank = 2 if fight.outcome == 0 else 0 if fight.outcome == 1 else 1
        score = (rank,
                 sum(f.health for f in fight.sides[0]),
                 -sum(f.health for f in fight.sides[1]))
        if best is None or score > best[0]:
            best = (score, team, fight)
    return best[1], best[2]


# ---------------------------------------------------------------- commands

class App:
    """Keeps the described fighters and carries out the input lines."""

    def __init__(self, lines):
        self.lines = [
            (number, line.strip(" ")) for number, line in enumerate(lines, 1)
            if line.strip(" ") and not line.lstrip(" ").startswith("#")
        ]
        self.position = 0
        self.fighters = {}  # in order of description
        self.commands = {
            "battle": self.do_battle,
            "watch": self.do_watch,
            "totals": self.do_totals,
            "best": self.do_best,
            "change": self.do_change,
            "show": self.do_show,
        }

    def run(self):
        while self.position < len(self.lines):
            number, line = self.lines[self.position]
            self.position += 1
            words = line.split()
            try:
                if words[0] == "fighter":
                    self.define_fighter(words)
                elif words[0] in self.commands:
                    self.commands[words[0]](words[1:])
                else:
                    raise CommandError(f"unknown command {words[0]}")
            except CommandError as error:
                print(f"line {number}: {error}")

    def define_fighter(self, header):
        block = []
        ended = False
        while self.position < len(self.lines) and not ended:
            number, line = self.lines[self.position]
            self.position += 1
            if line == "end":
                ended = True
            else:
                block.append((number, line))
        if len(header) != 2 or not is_name(header[1]):
            raise CommandError("bad header")
        if not ended:
            raise CommandError("missing end")
        name = header[1]
        if name in self.fighters:
            raise CommandError(f"fighter {name} already exists")
        description = Description(name)
        for number, line in block:
            try:
                parse_block_line(description, block_words(line))
            except CommandError as error:
                print(f"line {number}: {error}")
                return
        for stat in ("health", "speed"):
            if stat not in description.stats:
                raise CommandError(f"{stat} is missing")
        if not description.skills:
            raise CommandError(f"{name} has no skills")
        description.stats.setdefault("guard", 0)
        self.fighters[name] = description

    def lookup(self, names):
        for name in names:
            if name not in self.fighters:
                raise CommandError(f"unknown fighter {name}")
        return [self.fighters[name] for name in names]

    @staticmethod
    def is_team(words):
        return 1 <= len(words) <= MAX_TEAM and all(map(is_name, words))

    def teams(self, args):
        if args.count("vs") == 1:
            middle = args.index("vs")
            left, right = args[:middle], args[middle + 1:]
            if self.is_team(left) and self.is_team(right):
                fighters = self.lookup(left + right)
                return fighters[:len(left)], fighters[len(left):]
        raise CommandError("malformed command")

    def do_battle(self, args):
        print(Fight(*self.teams(args)).run().result())

    def do_watch(self, args):
        print(Fight(*self.teams(args), log=print).run().result())

    def do_totals(self, args):
        fight = Fight(*self.teams(args)).run()
        for f in fight.everyone:
            print(f"{f.label}: dealt {f.dealt}, taken {f.taken}, "
                  f"healed {f.healed}, turns {f.turns}")
        print(fight.result())

    def do_best(self, args):
        if not (len(args) >= 3 and is_number(args[0]) and args[1] == "vs"
                and self.is_team(args[2:])):
            raise CommandError("malformed command")
        size = int(args[0])
        if not 1 <= size <= 3:
            raise CommandError(f"bad number {args[0]}")
        enemies = self.lookup(args[2:])
        if len(self.fighters) < size:
            raise CommandError("too few fighters")
        team, fight = find_best(list(self.fighters.values()), size, enemies)
        print("best: " + " ".join(d.name for d in team))
        print(fight.result())

    def do_change(self, args):
        if not (len(args) == 3 and is_name(args[0]) and args[1] in STAT_RANGES
                and is_number(args[2])):
            raise CommandError("malformed command")
        name, stat, word = args
        low, high = STAT_RANGES[stat]
        if not low <= int(word) <= high:
            raise CommandError(f"bad number {word}")
        self.lookup([name])[0].stats[stat] = int(word)

    def do_show(self, args):
        if not (len(args) == 1 and is_name(args[0])):
            raise CommandError("malformed command")
        print("\n".join(self.lookup(args)[0].lines()))


def main():
    App(sys.stdin.read().splitlines()).run()


if __name__ == "__main__":
    main()
