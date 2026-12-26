"""Let teams of fighters fight each other; everything comes from standard input."""

import re
import sys
from dataclasses import dataclass, field
from itertools import permutations

MAX_TEAM = 5
MAX_BEST = 3
MAX_ROUNDS = 50

STAT_RANGES = {"health": (1, 999), "speed": (0, 99), "guard": (0, 99)}
WAIT_RANGE = (0, 20)
AMOUNT_RANGE = (1, 99)
TURNS_RANGE = (1, 20)

EVENTS = ("start", "hurt", "fall", "kill")
SKILL_TARGETS = ("front", "back", "weakest", "all", "self", "hurt", "team")
TRAIT_TARGETS = (*SKILL_TARGETS, "cause")

INSTANT_EFFECTS = ("hit", "leech", "heal")  # written "hit N"
STATES = ("poison", "shield", "might", "weak", "haste", "slow", "armour")
CURED_STATES = ("poison", "weak", "slow", "stun")


class ArenaError(Exception):
    """An error for the user; `line` is set if it is not the command's own line."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


# ---------------------------------------------------------------- descriptions


@dataclass(frozen=True)
class Effect:
    kind: str
    amount: int = 0
    turns: int = 0  # 0 for effects that are no state

    def __str__(self):
        amount = f" {self.amount}" if self.amount else ""
        turns = f" for {self.turns}" if self.turns else ""
        return f"{self.kind}{amount}{turns}"


@dataclass(frozen=True)
class Action:
    """What skills and traits have in common."""

    name: str  # the name of the skill or the event of the trait
    target: str
    effects: tuple

    def effects_text(self):
        return ", ".join(map(str, self.effects))


@dataclass(frozen=True)
class Skill(Action):
    wait: int

    def __str__(self):
        return f"skill {self.name} {self.target} wait {self.wait}: {self.effects_text()}"


@dataclass(frozen=True)
class Trait(Action):
    def __str__(self):
        return f"trait {self.name} {self.target}: {self.effects_text()}"


@dataclass
class Fighter:
    name: str
    stats: dict = field(default_factory=dict)
    skills: list = field(default_factory=list)
    traits: list = field(default_factory=list)

    def description(self):
        parts = [f"{stat} {self.stats[stat]}" for stat in STAT_RANGES]
        parts += map(str, self.skills + self.traits)
        return [f"fighter {self.name}", *(f"  {part}" for part in parts), "end"]


# ---------------------------------------------------------------- the fight


class Combatant:
    """A fighter in a fight."""

    def __init__(self, fighter, side, position):
        self.label = f"{'LR'[side]}{position} {fighter.name}"
        self.side = side
        self.full_health = self.health = fighter.stats["health"]
        self.base_speed = fighter.stats["speed"]
        self.guard = fighter.stats["guard"]
        self.skills = fighter.skills
        self.traits = {
            event: [trait for trait in fighter.traits if trait.name == event]
            for event in EVENTS
        }
        self.states = {}  # kind -> [amount, turns left]
        self.ready_at = {skill.name: 0 for skill in fighter.skills}  # in turns
        self.turns = 0
        self.dealt = self.taken = self.healed = 0

    @property
    def alive(self):
        return self.health > 0

    def state(self, kind):
        """The amount of a state, 0 without it."""
        return self.states[kind][0] if kind in self.states else 0

    @property
    def speed(self):
        return self.base_speed + self.state("haste") - self.state("slow")

    def lose(self, amount):
        """Lose health, but not more than there is; return the amount lost."""
        lost = min(amount, self.health)
        self.health -= lost
        self.taken += lost
        return lost

    def gain(self, amount):
        gained = min(amount, self.full_health - self.health)
        self.health += gained
        self.healed += gained
        return gained

    def block(self, damage):
        """Use up the shield against damage; return the amount blocked."""
        blocked = min(damage, self.state("shield"))
        if blocked:
            self.states["shield"][0] -= blocked
            if not self.states["shield"][0]:
                del self.states["shield"]
        return blocked

    def end_turn(self):
        for kind, state in list(self.states.items()):
            state[1] -= 1
            if not state[1]:
                del self.states[kind]


@dataclass(frozen=True)
class Event:
    kind: str
    combatant: Combatant
    cause: Combatant | None = None


class Fight:
    """Runs a fight on creation; afterwards tells how it went.

    `story` holds the lines of the whole fight if `told` is true.
    """

    def __init__(self, left, right, told=False):
        self.sides = [
            [Combatant(fighter, side, n) for n, fighter in enumerate(team, 1)]
            for side, team in enumerate((left, right))
        ]
        self.combatants = self.sides[0] + self.sides[1]
        self.told = told
        self.story = []
        self.round = 0
        self._run()

    # results

    def living(self, side):
        return [combatant for combatant in self.sides[side] if combatant.alive]

    def is_over(self):
        return not (self.living(0) and self.living(1))

    def end(self):
        """The line that tells the end of the fight."""
        left, right = self.living(0), self.living(1)
        if left and right:
            return f"draw after {MAX_ROUNDS} rounds"
        if not left and not right:
            return f"draw in round {self.round}"
        side = "left" if left else "right"
        healths = ", ".join(f"{one.label} {one.health}" for one in left or right)
        return f"{side} wins in round {self.round}: {healths}"

    def rating_for_left(self):
        """The better the fight went for the left side, the greater this is."""
        left, right = (sum(one.health for one in self.living(side)) for side in (0, 1))
        return bool(left) - bool(right), left, -right

    # course of the fight

    def _tell(self, text, *values):
        if self.told:
            self.story.append(text.format(*values))

    def _run(self):
        for combatant in self.combatants:
            self._fire_traits(Event("start", combatant))
        while not self.is_over() and self.round < MAX_ROUNDS:
            self.round += 1
            self._tell("round {}", self.round)
            self._play_round()

    def _play_round(self):
        waiting = list(self.combatants)
        while waiting := [combatant for combatant in waiting if combatant.alive]:
            combatant = max(waiting, key=lambda one: one.speed)
            waiting.remove(combatant)
            self._take_turn(combatant)
            if self.is_over():
                return

    def _take_turn(self, combatant):
        combatant.turns += 1
        poison = combatant.state("poison")
        if poison:
            self._suffer(combatant, poison)
            if self.is_over() or not combatant.alive:
                return
        if "stun" in combatant.states:
            self._tell("{} is stunned", combatant.label)
        else:
            self._use_skill(combatant)
            if self.is_over() or not combatant.alive:
                return
        combatant.end_turn()

    def _suffer(self, combatant, poison):
        self._tell("{} suffers from poison", combatant.label)
        events = []
        self._damage(combatant, poison, 0, None, events)
        self._work_off(events)

    def _use_skill(self, actor):
        for skill in actor.skills:
            if actor.turns < actor.ready_at[skill.name]:
                continue
            targets = self._targets(skill.target, actor)
            if targets:
                break
        else:
            self._tell("{} rests", actor.label)
            return
        self._tell("{} uses {}", actor.label, skill.name)
        actor.ready_at[skill.name] = actor.turns + skill.wait + 1
        events = []
        self._apply(skill.effects, actor, targets, events)
        self._work_off(events)

    def _work_off(self, events):
        for event in events:
            self._fire_traits(event)

    def _fire_traits(self, event):
        actor = event.combatant
        for trait in actor.traits[event.kind]:
            if not actor.alive and event.kind != "fall":
                return
            targets = self._targets(trait.target, actor, event.cause)
            if targets:
                self._tell("{} reacts to {}", actor.label, event.kind)
                # what traits do causes no events, so these are dropped
                self._apply(trait.effects, actor, targets, [])

    def _targets(self, target, actor, cause=None):
        """The living combatants meant by a TARGET, in order."""
        if target == "self":
            return [actor] if actor.alive else []
        if target == "cause":
            return [cause] if cause and cause.alive else []
        if target == "team":
            return self.living(actor.side)
        if target == "hurt":
            hurt = [
                one for one in self.living(actor.side) if one.health < one.full_health
            ]
            return first_with_most(hurt, lambda one: one.full_health - one.health)
        enemies = self.living(1 - actor.side)
        if target == "front":
            return enemies[:1]
        if target == "back":
            return enemies[-1:]
        if target == "weakest":
            return first_with_most(enemies, lambda one: -one.health)
        return enemies

    # effects

    def _apply(self, effects, actor, targets, events):
        for effect in effects:
            for target in targets:
                if target.alive:
                    self._apply_one(effect, actor, target, events)

    def _apply_one(self, effect, actor, target, events):
        if effect.kind in ("hit", "leech"):
            lost = self._hit(effect.amount, actor, target, events)
            if effect.kind == "leech" and actor.alive:
                self._heal(actor, lost)
        elif effect.kind == "heal":
            self._heal(target, effect.amount)
        elif effect.kind == "cure":
            for kind in CURED_STATES:
                target.states.pop(kind, None)
            self._tell("  {} is cured", target.label)
        else:
            target.states[effect.kind] = [effect.amount, effect.turns]
            self._tell("  {} gets {}", target.label, effect)

    def _heal(self, target, amount):
        gained = target.gain(amount)
        self._tell("  {} gains {}, {} left", target.label, gained, target.health)

    def _hit(self, amount, actor, target, events):
        """Hit the target and return how much health it lost."""
        strength = amount + actor.state("might") - actor.state("weak")
        damage = max(1, strength - target.guard - target.state("armour"))
        blocked = target.block(damage)
        lost = self._damage(target, damage - blocked, blocked, actor, events)
        actor.dealt += lost
        return lost

    def _damage(self, target, damage, blocked, cause, events):
        """Take health from the target, tell it and note the events."""
        lost = target.lose(damage)
        self._tell(
            "  {} {}loses {}, {}",
            target.label,
            f"blocks {blocked}, " if blocked else "",
            lost,
            f"{target.health} left" if target.alive else "falls",
        )
        if not target.alive:
            events.append(Event("fall", target, cause))
            if cause:
                events.append(Event("kill", cause))
        elif lost:
            events.append(Event("hurt", target, cause))
        return lost


def first_with_most(combatants, key):
    """A list with the first one that has the greatest key, or an empty list."""
    return [max(combatants, key=key)] if combatants else []


# ---------------------------------------------------------------- input


def split_words(line):
    """The words of a line, where colons and commas are always words of their own."""
    return re.sub("([:,])", r" \1 ", line).split()


def is_number(word):
    return re.fullmatch("[0-9]+", word) is not None


def is_name(word):
    return re.fullmatch("[a-z]+", word) is not None and word != "vs"


class Numbers:
    """Converts numbers; the first one out of its range is reported by check()."""

    def __init__(self):
        self._bad = None

    def convert(self, word, limits):
        low, high = limits
        value = int(word)
        if not low <= value <= high and self._bad is None:
            self._bad = word
        return value

    def check(self):
        if self._bad is not None:
            raise ArenaError(f"bad number {self._bad}")


class FighterReader:
    """Builds a fighter from the lines of its block."""

    def __init__(self, name):
        self.fighter = Fighter(name)

    def read(self, lines):
        fighter = self.fighter
        for number, words in lines:
            try:
                self._read_line(words)
            except ArenaError as error:
                raise ArenaError(str(error), number) from None
        for stat in ("health", "speed"):
            if stat not in fighter.stats:
                raise ArenaError(f"{stat} is missing")
        if not fighter.skills:
            raise ArenaError(f"{fighter.name} has no skills")
        fighter.stats.setdefault("guard", 0)
        return fighter

    def _read_line(self, words):
        fighter = self.fighter
        numbers = Numbers()
        match words:
            case [stat, value] if stat in STAT_RANGES and is_number(value):
                if stat in fighter.stats:
                    raise ArenaError(f"{stat} is given twice")
                fighter.stats[stat] = numbers.convert(value, STAT_RANGES[stat])
            case ["skill", name, target, "wait", wait, ":", *effects] if (
                is_name(name) and target in SKILL_TARGETS and is_number(wait)
            ):
                wait = numbers.convert(wait, WAIT_RANGE)
                skill = Skill(name, target, read_effects(effects, numbers), wait)
                if any(name == other.name for other in fighter.skills):
                    raise ArenaError(f"skill {name} already exists")
                fighter.skills.append(skill)
            case ["trait", event, target, ":", *effects] if (
                event in EVENTS and target in TRAIT_TARGETS
            ):
                trait = Trait(event, target, read_effects(effects, numbers))
                fighter.traits.append(trait)
            case _:
                raise ArenaError("malformed line")
        numbers.check()


def read_effects(words, numbers):
    """Read EFFECTs with commas between them."""
    groups = [[]]
    for word in words:
        if word == ",":
            groups.append([])
        else:
            groups[-1].append(word)
    return tuple(read_effect(group, numbers) for group in groups)


def read_effect(words, numbers):
    match words:
        case ["cure"]:
            return Effect("cure")
        case ["stun", "for", turns] if is_number(turns):
            return Effect("stun", turns=numbers.convert(turns, TURNS_RANGE))
        case [kind, amount] if kind in INSTANT_EFFECTS and is_number(amount):
            return Effect(kind, numbers.convert(amount, AMOUNT_RANGE))
        case [kind, amount, "for", turns] if (
            kind in STATES and is_number(amount) and is_number(turns)
        ):
            return Effect(
                kind,
                numbers.convert(amount, AMOUNT_RANGE),
                numbers.convert(turns, TURNS_RANGE),
            )
    raise ArenaError("malformed line")


def is_team(words):
    return 1 <= len(words) <= MAX_TEAM and all(map(is_name, words))


def split_teams(words):
    """Split TEAM vs TEAM into two lists of names."""
    if "vs" in words:
        middle = words.index("vs")
        left, right = words[:middle], words[middle + 1 :]
        if is_team(left) and is_team(right):
            return left, right
    raise ArenaError("malformed command")


# ---------------------------------------------------------------- commands


class Arena:
    """All fighters, and the commands."""

    def __init__(self):
        self.fighters = {}
        self.commands = {
            "battle": self.battle,
            "watch": self.watch,
            "totals": self.totals,
            "best": self.best,
            "change": self.change,
            "show": self.show,
        }

    def run(self, text):
        """Execute the whole input and yield the lines of the output."""
        lines = (
            (number, split_words(line))
            for number, line in enumerate(text.split("\n"), 1)
            if line.strip() and not line.lstrip().startswith("#")
        )
        for number, (word, *arguments) in lines:
            try:
                if word == "fighter":
                    self._describe(arguments, lines)
                elif word in self.commands:
                    yield from self.commands[word](arguments)
                else:
                    raise ArenaError(f"unknown command {word}")
            except ArenaError as error:
                yield f"line {error.line or number}: {error}"

    def _describe(self, header, following):
        block = []
        ended = False
        for number, words in following:
            if words == ["end"]:
                ended = True
                break
            block.append((number, words))
        if len(header) != 1 or not is_name(header[0]):
            raise ArenaError("bad header")
        if not ended:
            raise ArenaError("missing end")
        name = header[0]
        if name in self.fighters:
            raise ArenaError(f"fighter {name} already exists")
        self.fighters[name] = FighterReader(name).read(block)

    def _team(self, names):
        for name in names:
            if name not in self.fighters:
                raise ArenaError(f"unknown fighter {name}")
        return [self.fighters[name] for name in names]

    def _fight(self, words, told=False):
        left, right = split_teams(words)
        return Fight(self._team(left), self._team(right), told)

    def battle(self, words):
        return [self._fight(words).end()]

    def watch(self, words):
        fight = self._fight(words, told=True)
        return [*fight.story, fight.end()]

    def totals(self, words):
        fight = self._fight(words)
        lines = [
            f"{one.label}: dealt {one.dealt}, taken {one.taken}, "
            f"healed {one.healed}, turns {one.turns}"
            for one in fight.combatants
        ]
        return [*lines, fight.end()]

    def best(self, words):
        match words:
            case [size, "vs", *names] if is_number(size) and is_team(names):
                pass
            case _:
                raise ArenaError("malformed command")
        numbers = Numbers()
        size = numbers.convert(size, (1, MAX_BEST))
        numbers.check()
        enemies = self._team(names)
        if len(self.fighters) < size:
            raise ArenaError("too few fighters")
        # Teams come in the order of description, and max takes the first of equals.
        team, fight = max(
            (
                (team, Fight(team, enemies))
                for team in permutations(self.fighters.values(), size)
            ),
            key=lambda candidate: candidate[1].rating_for_left(),
        )
        return ["best: " + " ".join(fighter.name for fighter in team), fight.end()]

    def change(self, words):
        match words:
            case [name, stat, value] if (
                is_name(name) and stat in STAT_RANGES and is_number(value)
            ):
                pass
            case _:
                raise ArenaError("malformed command")
        numbers = Numbers()
        value = numbers.convert(value, STAT_RANGES[stat])
        numbers.check()
        (fighter,) = self._team([name])
        fighter.stats[stat] = value
        return []

    def show(self, words):
        if len(words) != 1 or not is_name(words[0]):
            raise ArenaError("malformed command")
        (fighter,) = self._team(words)
        return fighter.description()


def main():
    for line in Arena().run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
