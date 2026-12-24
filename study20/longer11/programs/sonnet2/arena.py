"""Let teams of fighters fight each other (reads commands from stdin)."""

import re
import sys
from itertools import permutations
from typing import NamedTuple

MAX_ROUNDS = 50
MAX_TEAM = 5
STAT_RANGES = {"health": (1, 999), "speed": (0, 99), "guard": (0, 99)}
WAIT_RANGE = (0, 20)
AMOUNT_RANGE = (1, 99)
DURATION_RANGE = (1, 20)
EVENTS = ("start", "hurt", "fall", "kill")
SKILL_TARGETS = ("front", "back", "weakest", "all", "self", "hurt", "team")
TRAIT_TARGETS = SKILL_TARGETS + ("cause",)
# effect -> (has an amount, has a duration)
EFFECT_FORMS = {
    "hit": (True, False), "leech": (True, False), "heal": (True, False),
    "cure": (False, False), "stun": (False, True),
    "poison": (True, True), "shield": (True, True), "might": (True, True),
    "weak": (True, True), "haste": (True, True), "slow": (True, True), "armour": (True, True),
}
CURABLE = ("poison", "weak", "slow", "stun")


class CommandError(Exception):
    """An error message to print for the current line."""


# ---------------------------------------------------------------- descriptions

class Effect(NamedTuple):
    kind: str
    amount: int = 0
    turns: int = 0

    def __str__(self):
        has_amount, has_turns = EFFECT_FORMS[self.kind]
        text = self.kind
        if has_amount:
            text += f" {self.amount}"
        if has_turns:
            text += f" for {self.turns}"
        return text


class Skill(NamedTuple):
    name: str
    target: str
    wait: int
    effects: tuple


class Trait(NamedTuple):
    event: str
    target: str
    effects: tuple


class Fighter:
    def __init__(self, name, stats, skills, traits):
        self.name = name
        self.stats = stats  # health, speed, guard
        self.skills = skills
        self.traits = traits

    def describe(self):
        yield f"fighter {self.name}"
        for stat in STAT_RANGES:
            yield f"  {stat} {self.stats[stat]}"
        for s in self.skills:
            yield f"  skill {s.name} {s.target} wait {s.wait}: {', '.join(map(str, s.effects))}"
        for t in self.traits:
            yield f"  trait {t.event} {t.target}: {', '.join(map(str, t.effects))}"
        yield "end"


def split_words(line):
    return line.replace(":", " : ").replace(",", " , ").split()


def is_name(word):
    return re.fullmatch(r"[a-z]+", word) is not None and word != "vs"


def is_number(word):
    return re.fullmatch(r"[0-9]+", word) is not None


class LineReader:
    """Checks the form of a fighter line; ranges are checked afterwards."""

    def __init__(self, words):
        self.words = words
        self.position = 0
        self.numbers = []  # (text, (low, high)) from left to right

    def word(self, accept):
        if self.position >= len(self.words) or not accept(self.words[self.position]):
            raise CommandError("malformed line")
        self.position += 1
        return self.words[self.position - 1]

    def literal(self, text):
        self.word(lambda w: w == text)

    def number(self, limits):
        text = self.word(is_number)
        self.numbers.append((text, limits))
        return int(text)

    def effects(self):
        self.literal(":")
        effects = [self.effect()]
        while self.position < len(self.words):
            self.literal(",")
            effects.append(self.effect())
        return tuple(effects)

    def effect(self):
        kind = self.word(EFFECT_FORMS.__contains__)
        has_amount, has_turns = EFFECT_FORMS[kind]
        amount = self.number(AMOUNT_RANGE) if has_amount else 0
        turns = 0
        if has_turns:
            self.literal("for")
            turns = self.number(DURATION_RANGE)
        return Effect(kind, amount, turns)

    def read(self):
        """Return (keyword, value) for the whole line."""
        keyword = self.word(lambda w: w in ("skill", "trait") or w in STAT_RANGES)
        if keyword in STAT_RANGES:
            value = self.number(STAT_RANGES[keyword])
        elif keyword == "skill":
            name = self.word(is_name)
            target = self.word(SKILL_TARGETS.__contains__)
            self.literal("wait")
            wait = self.number(WAIT_RANGE)
            value = Skill(name, target, wait, self.effects())
        else:
            event = self.word(EVENTS.__contains__)
            target = self.word(TRAIT_TARGETS.__contains__)
            value = Trait(event, target, self.effects())
        if self.position != len(self.words):
            raise CommandError("malformed line")
        return keyword, value

    def check_ranges(self):
        for text, (low, high) in self.numbers:
            if not low <= int(text) <= high:
                raise CommandError(f"bad number {text}")


# ---------------------------------------------------------------- the fight

class Combatant:
    def __init__(self, fighter, side, position):
        self.fighter = fighter
        self.side = side
        self.position = position
        self.label = f"{'LR'[side]}{position + 1} {fighter.name}"
        self.full = self.health = fighter.stats["health"]
        self.states = {}  # state -> [amount, turns left]
        self.ready_at = [0] * len(fighter.skills)
        self.turns = self.dealt = self.taken = self.healed = 0

    @property
    def alive(self):
        return self.health > 0

    def amount(self, state):
        return self.states[state][0] if state in self.states else 0

    @property
    def speed(self):
        return self.fighter.stats["speed"] + self.amount("haste") - self.amount("slow")

    def lose(self, damage):
        loss = min(damage, self.health)
        self.health -= loss
        self.taken += loss
        return loss

    def gain(self, amount):
        gained = min(amount, self.full - self.health)
        self.health += gained
        self.healed += gained
        return gained


class Event(NamedTuple):
    kind: str
    fighter: Combatant
    cause: object  # Combatant or None


class Fight:
    def __init__(self, left, right, narrate=False):
        self.sides = [[Combatant(f, side, i) for i, f in enumerate(team)]
                      for side, team in enumerate((left, right))]
        self.everyone = self.sides[0] + self.sides[1]
        self.log = [] if narrate else None
        self.rounds = 0
        self.over = False

    def say(self, text, *args):
        if self.log is not None:
            self.log.append(text.format(*args))

    def run(self):
        for fighter in self.everyone:
            self.react(Event("start", fighter, None))
        if not self.decided():
            for number in range(1, MAX_ROUNDS + 1):
                self.rounds = number
                self.say("round {}", number)
                if self.play_round():
                    break
        return self

    def decided(self):
        self.over = not all(any(f.alive for f in side) for side in self.sides)
        return self.over

    def play_round(self):
        """Give every living fighter a turn; True if the fight ends."""
        waiting = list(self.everyone)
        while True:
            waiting = [f for f in waiting if f.alive]
            if not waiting:
                return False
            actor = max(waiting, key=lambda f: f.speed)  # first in order on a tie
            waiting.remove(actor)
            if self.play_turn(actor):
                return True

    def play_turn(self, actor):
        actor.turns += 1
        if "poison" in actor.states:
            events = []
            self.say("{} suffers from poison", actor.label)
            loss = actor.lose(actor.amount("poison"))
            self.report_loss(actor, loss, 0, None, events)
            self.react_all(events)
            if self.decided():
                return True
            if not actor.alive:
                return False
        if "stun" in actor.states:
            self.say("{} is stunned", actor.label)
        else:
            self.use_skill(actor)
            if self.decided():
                return True
        if actor.alive:
            for state in list(actor.states):
                actor.states[state][1] -= 1
                if not actor.states[state][1]:
                    del actor.states[state]
        return False

    def use_skill(self, actor):
        for index, skill in enumerate(actor.fighter.skills):
            if actor.turns < actor.ready_at[index]:
                continue
            targets = self.targets(actor, skill.target, None)
            if not targets:
                continue
            actor.ready_at[index] = actor.turns + skill.wait + 1
            self.say("{} uses {}", actor.label, skill.name)
            events = []
            self.apply(actor, skill.effects, targets, events)
            self.react_all(events)
            return
        self.say("{} rests", actor.label)

    def targets(self, actor, kind, cause):
        own = [f for f in self.sides[actor.side] if f.alive]
        enemies = [f for f in self.sides[1 - actor.side] if f.alive]
        if kind == "self":
            return [actor] if actor.alive else []
        if kind == "cause":
            return [cause] if cause is not None and cause.alive else []
        if kind == "team":
            return own
        if kind == "all":
            return enemies
        if kind == "hurt":
            wounded = [f for f in own if f.health < f.full]
            return [max(wounded, key=lambda f: f.full - f.health)] if wounded else []
        if not enemies:
            return []
        if kind == "front":
            return enemies[:1]
        if kind == "back":
            return enemies[-1:]
        return [min(enemies, key=lambda f: f.health)]

    def react_all(self, events):
        for event in events:
            self.react(event)

    def react(self, event):
        fighter = event.fighter
        for trait in fighter.fighter.traits:
            if trait.event != event.kind or (not fighter.alive and event.kind != "fall"):
                continue
            targets = self.targets(fighter, trait.target, event.cause)
            if targets:
                self.say("{} reacts to {}", fighter.label, event.kind)
                self.apply(fighter, trait.effects, targets, None)  # traits cause no events

    def apply(self, actor, effects, targets, events):
        for effect in effects:
            for target in targets:
                if target.alive:
                    self.apply_one(actor, effect, target, events)

    def apply_one(self, actor, effect, target, events):
        kind = effect.kind
        if kind in ("hit", "leech"):
            loss = self.strike(actor, effect.amount, target, events)
            if kind == "leech" and actor.alive:
                self.report_gain(actor, actor.gain(loss))
        elif kind == "heal":
            self.report_gain(target, target.gain(effect.amount))
        elif kind == "cure":
            for state in CURABLE:
                target.states.pop(state, None)
            self.say("  {} is cured", target.label)
        else:
            target.states[kind] = [effect.amount, effect.turns]
            if kind == "stun":
                self.say("  {} gets stun for {}", target.label, effect.turns)
            else:
                self.say("  {} gets {} {} for {}", target.label, kind, effect.amount, effect.turns)

    def strike(self, actor, strength, target, events):
        damage = max(1, strength + actor.amount("might") - actor.amount("weak")
                     - target.fighter.stats["guard"] - target.amount("armour"))
        blocked = min(damage, target.amount("shield"))
        if blocked:
            target.states["shield"][0] -= blocked
            if not target.states["shield"][0]:
                del target.states["shield"]
        loss = target.lose(damage - blocked)
        actor.dealt += loss
        self.report_loss(target, loss, blocked, actor, events)
        return loss

    def report_loss(self, target, loss, blocked, cause, events):
        """Narrate a loss and record the events it causes (unless events is None)."""
        prefix = f"blocks {blocked}, " if blocked else ""
        if target.alive:
            self.say("  {} {}loses {}, {} left", target.label, prefix, loss, target.health)
            if loss and events is not None:
                events.append(Event("hurt", target, cause))
        else:
            self.say("  {} {}loses {}, falls", target.label, prefix, loss)
            if events is not None:
                events.append(Event("fall", target, cause))
                if cause is not None:
                    events.append(Event("kill", cause, None))

    def report_gain(self, fighter, gained):
        self.say("  {} gains {}, {} left", fighter.label, gained, fighter.health)

    def winner(self):
        """0 or 1 for the winning side, None for a draw."""
        alive = [any(f.alive for f in side) for side in self.sides]
        if alive[0] == alive[1]:
            return None
        return 0 if alive[0] else 1

    def ending(self):
        if not self.over:
            return f"draw after {MAX_ROUNDS} rounds"
        winner = self.winner()
        if winner is None:
            return f"draw in round {self.rounds}"
        survivors = ", ".join(f"{f.label} {f.health}" for f in self.sides[winner] if f.alive)
        return f"{('left', 'right')[winner]} wins in round {self.rounds}: {survivors}"


def best_team(fighters, size, enemies):
    """The finished fight of the best team of `size` against `enemies`."""
    def score(fight):
        outcome = {0: 2, None: 1, 1: 0}[fight.winner()]
        ours, theirs = (sum(f.health for f in side) for side in fight.sides)
        return outcome, ours, -theirs

    # permutations come in order of description, and max keeps the first of equals
    fights = (Fight(team, enemies).run() for team in permutations(fighters, size))
    return max(fights, key=score)


# ---------------------------------------------------------------- program

class Arena:
    def __init__(self):
        self.fighters = {}  # in order of description
        self.output = []

    def run(self, lines):
        numbered = iter(
            (number, split_words(line)) for number, line in enumerate(lines, 1)
            if line.strip() and not line.strip().startswith("#")
        )
        for number, words in numbered:
            try:
                if words[0] == "fighter":
                    self.read_block(words, numbered)
                else:
                    self.command(words)
            except CommandError as error:
                self.report(number, error)
        return self.output

    def report(self, number, error):
        self.output.append(f"line {number}: {error}")

    def read_block(self, header, numbered):
        body, closed = [], False
        for number, words in numbered:
            if words == ["end"]:
                closed = True
                break
            body.append((number, words))
        if len(header) != 2 or not is_name(header[1]):
            raise CommandError("bad header")
        if not closed:
            raise CommandError("missing end")
        name = header[1]
        if name in self.fighters:
            raise CommandError(f"fighter {name} already exists")

        stats, skills, traits = {}, [], []
        for number, words in body:
            try:
                reader = LineReader(words)
                keyword, value = reader.read()
                if keyword in stats:
                    raise CommandError(f"{keyword} is given twice")
                if keyword == "skill" and any(s.name == value.name for s in skills):
                    raise CommandError(f"skill {value.name} already exists")
                reader.check_ranges()
            except CommandError as error:
                self.report(number, error)
                return
            if keyword == "skill":
                skills.append(value)
            elif keyword == "trait":
                traits.append(value)
            else:
                stats[keyword] = value
        for stat in ("health", "speed"):
            if stat not in stats:
                raise CommandError(f"{stat} is missing")
        if not skills:
            raise CommandError(f"{name} has no skills")
        stats.setdefault("guard", 0)
        self.fighters[name] = Fighter(name, stats, skills, traits)

    def command(self, words):
        command, args = words[0], words[1:]
        if command in ("battle", "watch", "totals"):
            self.fight_command(command, args)
        elif command == "best":
            self.best(args)
        elif command == "change":
            self.change(args)
        elif command == "show":
            if len(args) != 1 or not is_name(args[0]):
                raise CommandError("malformed command")
            self.output.extend(self.find(args)[0].describe())
        else:
            raise CommandError(f"unknown command {command}")

    @staticmethod
    def check_team(names):
        if not (1 <= len(names) <= MAX_TEAM and all(map(is_name, names))):
            raise CommandError("malformed command")

    def find(self, names):
        for name in names:
            if name not in self.fighters:
                raise CommandError(f"unknown fighter {name}")
        return [self.fighters[name] for name in names]

    def fight_command(self, command, args):
        if args.count("vs") != 1:
            raise CommandError("malformed command")
        split = args.index("vs")
        left, right = args[:split], args[split + 1:]
        self.check_team(left)
        self.check_team(right)
        fight = Fight(self.find(left), self.find(right), narrate=command == "watch").run()
        if command == "watch":
            self.output.extend(fight.log)
        elif command == "totals":
            self.output.extend(
                f"{f.label}: dealt {f.dealt}, taken {f.taken}, healed {f.healed}, turns {f.turns}"
                for f in fight.everyone)
        self.output.append(fight.ending())

    def best(self, args):
        if len(args) < 2 or not is_number(args[0]) or args[1] != "vs":
            raise CommandError("malformed command")
        self.check_team(args[2:])
        size = int(args[0])
        if not 1 <= size <= 3:
            raise CommandError(f"bad number {args[0]}")
        enemies = self.find(args[2:])
        if len(self.fighters) < size:
            raise CommandError("too few fighters")
        fight = best_team(list(self.fighters.values()), size, enemies)
        self.output.append("best: " + " ".join(f.fighter.name for f in fight.sides[0]))
        self.output.append(fight.ending())

    def change(self, args):
        if not (len(args) == 3 and is_name(args[0]) and args[1] in STAT_RANGES and is_number(args[2])):
            raise CommandError("malformed command")
        name, stat, text = args
        low, high = STAT_RANGES[stat]
        if not low <= int(text) <= high:
            raise CommandError(f"bad number {text}")
        self.find([name])[0].stats[stat] = int(text)


def main():
    for line in Arena().run(sys.stdin.read().split("\n")):
        print(line)


if __name__ == "__main__":
    main()
