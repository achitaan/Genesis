"""Let teams of fighters, described on standard input, fight each other."""

import re
import sys
from itertools import permutations

MAX_ROUNDS = 50
MAX_TEAM = 5
MAX_BEST_TEAM = 3

STAT_RANGES = {"health": (1, 999), "speed": (0, 99), "guard": (0, 99)}
AMOUNT_RANGE = (1, 99)
TURNS_RANGE = (1, 20)
WAIT_RANGE = (0, 20)

EVENTS = {"start", "hurt", "fall", "kill"}
SKILL_TARGETS = {"front", "back", "weakest", "all", "self", "hurt", "team"}
TRAIT_TARGETS = SKILL_TARGETS | {"cause"}

INSTANT_EFFECTS = {"hit", "leech", "heal"}  # with an amount only
STATES = {"poison", "shield", "might", "weak", "haste", "slow", "armour"}
CURED_STATES = ("poison", "weak", "slow", "stun")

LEFT, RIGHT = 0, 1
SIDE_LETTERS = "LR"
SIDE_NAMES = ("left", "right")


class ArenaError(Exception):
    """An error to report; `line` is set if it is not the line of the command."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line


# --- Descriptions ------------------------------------------------------------


class Effect:
    """What a skill or trait does; `amount` and `turns` can be None."""

    def __init__(self, kind, amount, turns):
        self.kind = kind
        self.amount = amount
        self.turns = turns

    def __str__(self):
        text = self.kind
        if self.amount is not None:
            text += f" {self.amount}"
        if self.turns is not None:
            text += f" for {self.turns}"
        return text


class Skill:
    def __init__(self, name, target, wait, effects):
        self.name = name
        self.target = target
        self.wait = wait
        self.effects = effects

    def __str__(self):
        effects = ", ".join(map(str, self.effects))
        return f"skill {self.name} {self.target} wait {self.wait}: {effects}"


class Trait:
    def __init__(self, event, target, effects):
        self.event = event
        self.target = target
        self.effects = effects

    def __str__(self):
        return f"trait {self.event} {self.target}: {', '.join(map(str, self.effects))}"


class Fighter:
    def __init__(self, name):
        self.name = name
        self.stats = {}  # by the words of STAT_RANGES
        self.skills = []
        self.traits = []

    def describe(self):
        lines = [f"fighter {self.name}"]
        lines += [f"  {stat} {self.stats[stat]}" for stat in STAT_RANGES]
        lines += [f"  {part}" for part in self.skills + self.traits]
        lines.append("end")
        return lines


def is_name(word):
    return re.fullmatch("[a-z]+", word) is not None and word != "vs"


def is_number(word):
    return re.fullmatch("[0-9]+", word) is not None


def check_range(word, limits):
    """Return the value of a number that must be within the limits."""
    low, high = limits
    if not low <= int(word) <= high:
        raise ArenaError(f"bad number {word}")
    return int(word)


class LineParser:
    """Reads the words of one line of a fighter's description.

    Ranges are checked later: numbers are collected in `numbers` as typed.
    """

    def __init__(self, words):
        self.words = words
        self.position = 0
        self.numbers = []  # pairs (word, limits)

    def at_end(self):
        return self.position == len(self.words)

    def take(self, is_good):
        """Return the next word if it is good."""
        if self.at_end() or not is_good(self.words[self.position]):
            raise ArenaError("malformed line")
        self.position += 1
        return self.words[self.position - 1]

    def take_one_of(self, *words):
        return self.take(words.__contains__)

    def take_number(self, limits):
        word = self.take(is_number)
        self.numbers.append((word, limits))
        return int(word)

    def take_effects(self):
        """Read EFFECTS up to the end of the line."""
        effects = [self._take_effect()]
        while not self.at_end():
            self.take_one_of(",")
            effects.append(self._take_effect())
        return effects

    def _take_effect(self):
        kind = self.take_one_of("cure", "stun", *INSTANT_EFFECTS, *STATES)
        amount = turns = None
        if kind in INSTANT_EFFECTS or kind in STATES:
            amount = self.take_number(AMOUNT_RANGE)
        if kind in STATES or kind == "stun":
            self.take_one_of("for")
            turns = self.take_number(TURNS_RANGE)
        return Effect(kind, amount, turns)

    def check_numbers(self):
        for word, limits in self.numbers:
            check_range(word, limits)


def add_description_line(fighter, words):
    """Add what one line of a block says to the fighter."""
    parser = LineParser(words)
    keyword = parser.take_one_of(*STAT_RANGES, "skill", "trait")
    if keyword in STAT_RANGES:
        value = parser.take_number(STAT_RANGES[keyword])
        if not parser.at_end():
            raise ArenaError("malformed line")
        if keyword in fighter.stats:
            raise ArenaError(f"{keyword} is given twice")
        parser.check_numbers()
        fighter.stats[keyword] = value
    elif keyword == "skill":
        name = parser.take(is_name)
        target = parser.take_one_of(*SKILL_TARGETS)
        parser.take_one_of("wait")
        wait = parser.take_number(WAIT_RANGE)
        parser.take_one_of(":")
        effects = parser.take_effects()
        if any(skill.name == name for skill in fighter.skills):
            raise ArenaError(f"skill {name} already exists")
        parser.check_numbers()
        fighter.skills.append(Skill(name, target, wait, effects))
    else:
        event = parser.take_one_of(*EVENTS)
        target = parser.take_one_of(*TRAIT_TARGETS)
        parser.take_one_of(":")
        effects = parser.take_effects()
        parser.check_numbers()
        fighter.traits.append(Trait(event, target, effects))


# --- The fight ---------------------------------------------------------------


class Combatant:
    """A fighter in a fight."""

    def __init__(self, fighter, side, position):
        self.fighter = fighter
        self.side = side
        self.label = f"{SIDE_LETTERS[side]}{position} {fighter.name}"
        self.full_health = self.health = fighter.stats["health"]
        self.base_speed = fighter.stats["speed"]
        self.guard = fighter.stats["guard"]
        self.states = {}  # kind: [amount, turns left]
        self.resting_until = {}  # skill: last turn in which it is not ready
        self.dealt = self.taken = self.healed = self.turns = 0

    def amount(self, state):
        return self.states[state][0] if state in self.states else 0

    def speed(self):
        if not self.states:
            return self.base_speed
        return self.base_speed + self.amount("haste") - self.amount("slow")

    def lose(self, amount):
        """Lose health, as far as there is any, and return how much."""
        lost = min(amount, self.health)
        self.health -= lost
        self.taken += lost
        return lost

    def gain(self, amount):
        gained = min(amount, self.full_health - self.health)
        self.health += gained
        self.healed += gained
        return gained

    def count_down_states(self):
        for state in self.states.values():
            state[1] -= 1
        self.states = {
            kind: state for kind, state in self.states.items() if state[1] > 0}


class Fight:
    """A fight between two teams, which is fought when it is created.

    `log` holds the lines for the command watch, or is None if not wanted.
    """

    def __init__(self, left, right, with_log=False):
        self.sides = [
            [Combatant(fighter, side, position)
             for position, fighter in enumerate(team, 1)]
            for side, team in enumerate((left, right))
        ]
        self.combatants = self.sides[LEFT] + self.sides[RIGHT]
        self.log = [] if with_log else None
        self.events = []  # (combatant, event, cause) still to be worked off
        self.round = 0
        self.is_decided = False
        self._fight()

    # Results

    def living(self, side):
        return [combatant for combatant in self.sides[side] if combatant.health]

    def health_sum(self, side):
        return sum(combatant.health for combatant in self.sides[side])

    def ending(self):
        if not self.is_decided:
            return f"draw after {MAX_ROUNDS} rounds"
        for side, side_name in enumerate(SIDE_NAMES):
            if winners := self.living(side):
                healths = ", ".join(
                    f"{winner.label} {winner.health}" for winner in winners)
                return f"{side_name} wins in round {self.round}: {healths}"
        return f"draw in round {self.round}"

    def value_for_left(self):
        """A key by which the fight is better for the left side."""
        left, right = self.health_sum(LEFT), self.health_sum(RIGHT)
        return (left > 0) - (right > 0), left, -right

    # Course of the fight

    def _fight(self):
        for combatant in self.combatants:
            self._fire_traits(combatant, "start", None)
        self._check_decision()
        while not self.is_decided and self.round < MAX_ROUNDS:
            self.round += 1
            self._say(f"round {self.round}")
            self._fight_round()

    def _fight_round(self):
        waiting = list(self.combatants)
        while not self.is_decided:
            waiting = [combatant for combatant in waiting if combatant.health]
            if not waiting:
                break
            # max takes the first one of equals.
            combatant = max(waiting, key=Combatant.speed)
            waiting.remove(combatant)
            self._take_turn(combatant)

    def _take_turn(self, combatant):
        combatant.turns += 1
        if "poison" in combatant.states:
            self._suffer_poison(combatant)
            self._work_off_events()
            self._check_decision()
            if self.is_decided or not combatant.health:
                return
        if "stun" in combatant.states:
            self._say(f"{combatant.label} is stunned")
        else:
            self._use_skill(combatant)
            self._work_off_events()
            self._check_decision()
            if self.is_decided or not combatant.health:
                return
        combatant.count_down_states()

    def _suffer_poison(self, combatant):
        self._say(f"{combatant.label} suffers from poison")
        lost = combatant.lose(combatant.amount("poison"))
        self._say_loss(combatant, lost)
        event = "hurt" if combatant.health else "fall"
        self.events.append((combatant, event, None))

    def _use_skill(self, combatant):
        for skill in combatant.fighter.skills:
            if combatant.turns <= combatant.resting_until.get(skill, 0):
                continue
            targets = self._find_targets(combatant, skill.target)
            if targets:
                self._say(f"{combatant.label} uses {skill.name}")
                combatant.resting_until[skill] = combatant.turns + skill.wait
                self._apply_effects(combatant, skill.effects, targets, self.events)
                return
        self._say(f"{combatant.label} rests")

    def _work_off_events(self):
        # Traits cause no events, so the list does not grow meanwhile.
        for combatant, event, cause in self.events:
            self._fire_traits(combatant, event, cause)
        self.events.clear()

    def _fire_traits(self, combatant, event, cause):
        for trait in combatant.fighter.traits:
            if trait.event != event or not (combatant.health or event == "fall"):
                continue
            targets = self._find_targets(combatant, trait.target, cause)
            if targets:
                self._say(f"{combatant.label} reacts to {event}")
                self._apply_effects(combatant, trait.effects, targets, None)

    def _check_decision(self):
        for side in self.sides:
            for combatant in side:
                if combatant.health:
                    break
            else:
                self.is_decided = True

    # Targets and effects

    def _find_targets(self, actor, target, cause=None):
        if target == "self":
            return [actor] if actor.health else []
        if target == "cause":
            return [cause] if cause and cause.health else []
        if target == "team":
            return self.living(actor.side)
        if target == "hurt":
            hurt = [ally for ally in self.living(actor.side)
                    if ally.health < ally.full_health]
            hurt.sort(key=lambda ally: ally.health - ally.full_health)
            return hurt[:1]
        enemies = self.living(1 - actor.side)
        if target == "front":
            return enemies[:1]
        if target == "back":
            return enemies[-1:]
        if target == "weakest":
            enemies.sort(key=lambda enemy: enemy.health)
            return enemies[:1]
        return enemies

    def _apply_effects(self, actor, effects, targets, events):
        """Apply all effects; what happens is added to `events` if not None."""
        for effect in effects:
            for target in targets:
                if target.health:
                    self._apply_effect(actor, effect, target, events)

    def _apply_effect(self, actor, effect, target, events):
        kind = effect.kind
        if kind in ("hit", "leech"):
            lost = self._strike(actor, effect.amount, target, events)
            if kind == "leech" and actor.health:
                self._heal(actor, lost)
        elif kind == "heal":
            self._heal(target, effect.amount)
        elif kind == "cure":
            for state in CURED_STATES:
                target.states.pop(state, None)
            self._say(f"  {target.label} is cured")
        else:
            target.states[kind] = [effect.amount, effect.turns]
            if self.log is not None:
                self._say(f"  {target.label} gets {effect}")

    def _strike(self, actor, amount, target, events):
        """Hit a target and return the health it has lost."""
        damage = max(1, amount + actor.amount("might") - actor.amount("weak")
                     - target.guard - target.amount("armour"))
        blocked = min(damage, target.amount("shield"))
        if blocked:
            shield = target.states["shield"]
            shield[0] -= blocked
            if shield[0] == 0:
                del target.states["shield"]
        lost = target.lose(damage - blocked)
        actor.dealt += lost
        self._say_loss(target, lost, blocked)
        if events is not None and lost:
            if target.health:
                events.append((target, "hurt", actor))
            else:
                events.append((target, "fall", actor))
                events.append((actor, "kill", None))
        return lost

    def _heal(self, target, amount):
        gained = target.gain(amount)
        self._say(f"  {target.label} gains {gained}, {target.health} left")

    # Telling

    def _say(self, line):
        if self.log is not None:
            self.log.append(line)

    def _say_loss(self, combatant, lost, blocked=0):
        if self.log is None:
            return
        blocks = f"blocks {blocked}, " if blocked else ""
        rest = f"{combatant.health} left" if combatant.health else "falls"
        self._say(f"  {combatant.label} {blocks}loses {lost}, {rest}")


# --- Commands ----------------------------------------------------------------


def require_form(is_good):
    if not is_good:
        raise ArenaError("malformed command")


def split_teams(words):
    """Split "TEAM vs TEAM" into two lists of names."""
    require_form("vs" in words)
    middle = words.index("vs")
    teams = words[:middle], words[middle + 1:]
    require_form(all(map(is_team, teams)))
    return teams


def is_team(words):
    return 1 <= len(words) <= MAX_TEAM and all(map(is_name, words))


class Arena:
    """Knows the fighters and carries out the commands."""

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

    def describe_fighter(self, header, block, has_end):
        """Add the fighter of a block of pairs (line number, words)."""
        if len(header) != 2 or not is_name(header[1]):
            raise ArenaError("bad header")
        if not has_end:
            raise ArenaError("missing end")
        name = header[1]
        if name in self.fighters:
            raise ArenaError(f"fighter {name} already exists")
        fighter = Fighter(name)
        for number, words in block:
            try:
                add_description_line(fighter, words)
            except ArenaError as error:
                raise ArenaError(error.message, number) from None
        for stat in ("health", "speed"):
            if stat not in fighter.stats:
                raise ArenaError(f"{stat} is missing")
        if not fighter.skills:
            raise ArenaError(f"{name} has no skills")
        fighter.stats.setdefault("guard", 0)
        self.fighters[name] = fighter

    def execute(self, words):
        """Carry out a single-line command and return its output lines."""
        if words[0] not in self.commands:
            raise ArenaError(f"unknown command {words[0]}")
        return self.commands[words[0]](words[1:])

    def _find(self, names):
        for name in names:
            if name not in self.fighters:
                raise ArenaError(f"unknown fighter {name}")
        return [self.fighters[name] for name in names]

    def _find_teams(self, words):
        left, right = split_teams(words)
        return self._find(left), self._find(right)

    def battle(self, words):
        return [Fight(*self._find_teams(words)).ending()]

    def watch(self, words):
        fight = Fight(*self._find_teams(words), with_log=True)
        return fight.log + [fight.ending()]

    def totals(self, words):
        fight = Fight(*self._find_teams(words))
        lines = [
            f"{combatant.label}: dealt {combatant.dealt}, taken {combatant.taken}, "
            f"healed {combatant.healed}, turns {combatant.turns}"
            for combatant in fight.combatants
        ]
        return lines + [fight.ending()]

    def best(self, words):
        require_form(len(words) >= 2 and is_number(words[0]) and words[1] == "vs"
                     and is_team(words[2:]))
        size = check_range(words[0], (1, MAX_BEST_TEAM))
        enemies = self._find(words[2:])
        if len(self.fighters) < size:
            raise ArenaError("too few fighters")
        # Teams come in the order in which equal ones are preferred, and max
        # takes the first one of equals.
        fights = (Fight(team, enemies)
                  for team in permutations(self.fighters.values(), size))
        best = max(fights, key=Fight.value_for_left)
        names = " ".join(combatant.fighter.name for combatant in best.sides[LEFT])
        return [f"best: {names}", best.ending()]

    def change(self, words):
        require_form(len(words) == 3 and is_name(words[0])
                     and words[1] in STAT_RANGES and is_number(words[2]))
        name, stat, number = words
        value = check_range(number, STAT_RANGES[stat])
        [fighter] = self._find([name])
        fighter.stats[stat] = value
        return []

    def show(self, words):
        require_form(len(words) == 1 and is_name(words[0]))
        [fighter] = self._find(words)
        return fighter.describe()


def split_words(line):
    """Split a line into words; colons and commas are words of their own."""
    return re.findall(r"[:,]|[^ :,]+", line)


def run(text):
    """Carry out all commands of the input and yield the output lines."""
    lines = [
        (number, split_words(line))
        for number, line in enumerate(text.split("\n"), 1)
        if line.strip() and not line.lstrip().startswith("#")
    ]
    arena = Arena()
    index = 0
    while index < len(lines):
        number, words = lines[index]
        index += 1
        try:
            if words[0] == "fighter":
                end = index
                while end < len(lines) and lines[end][1] != ["end"]:
                    end += 1
                block = lines[index:end]
                index = end + 1
                arena.describe_fighter(words, block, end < len(lines))
            else:
                yield from arena.execute(words)
        except ArenaError as error:
            yield f"line {error.line or number}: {error.message}"


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
