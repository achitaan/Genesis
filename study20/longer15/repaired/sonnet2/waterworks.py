#!/usr/bin/env python3
"""Simulate the water supply of villages, minute by minute."""

import re
import sys
from array import array

DAY = 1440
NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}")
TIME_RE = re.compile(r"([0-9]+):([0-9]{2}):([0-9]{2})")
ACTIONS = ("open", "close", "start", "stop")
PIPE_ACTIONS = ("open", "close")
RIVER, DRAIN = "river", "drain"


class CommandError(Exception):
    """An error to be reported for the current line."""


def format_time(minutes):
    day, rest = divmod(minutes, DAY)
    return f"{day + 1}:{rest // 60:02}:{rest % 60:02}"


# ---------------------------------------------------------------- objects

class Tank:
    def __init__(self, name, size, content, now):
        self.name, self.size, self.content = name, size, content
        self.previous = content
        self.total_in = self.total_out = self.total_lost = 0
        self.lowest = self.highest = content
        self.overflowing = False
        self.added = now
        self.history = array("q", [content])  # one entry per minute since added

    def clone(self):
        other = Tank(self.name, self.size, self.content, self.added)
        other.previous = self.previous
        other.total_in, other.total_out = self.total_in, self.total_out
        other.total_lost = self.total_lost
        other.lowest, other.highest = self.lowest, self.highest
        other.overflowing = self.overflowing
        other.history = array("q")
        return other

    def holds(self, side, level):
        return self.content > level if side == "above" else self.content < level


class Pipe:
    def __init__(self, name, source, target, rate):
        self.name, self.source, self.target, self.rate = name, source, target, rate
        self.is_open = True
        self.litres = 0

    def clone(self):
        other = Pipe(self.name, self.source, self.target, self.rate)
        other.is_open, other.litres = self.is_open, self.litres
        return other

    def want(self, hour):
        return self.rate if self.is_open else 0


class Pump:
    def __init__(self, name, source, target, rate, warmup):
        self.name, self.source, self.target, self.rate = name, source, target, rate
        self.warmup = warmup
        self.state = "off"
        self.until = 0  # end of warming or of being broken
        self.litres = self.minutes = self.starts = 0

    def clone(self):
        other = Pump(self.name, self.source, self.target, self.rate, self.warmup)
        other.state, other.until = self.state, self.until
        other.litres, other.minutes, other.starts = self.litres, self.minutes, self.starts
        return other

    def want(self, hour):
        return self.rate if self.state == "running" else 0


class Village:
    target = DRAIN

    def __init__(self, name, tank, uses):
        self.name, self.source, self.uses = name, tank, uses
        self.litres = self.missing = self.minutes_short = 0
        self.short = False

    def clone(self):
        other = Village(self.name, self.source, self.uses)
        other.litres, other.missing = self.litres, self.missing
        other.minutes_short, other.short = self.minutes_short, self.short
        return other

    def want(self, hour):
        return self.uses[hour // 6]


class Rule:
    def __init__(self, name, tank, side, level, action, target):
        self.name, self.tank, self.side, self.level = name, tank, side, level
        self.action, self.target = action, target
        self.was_true = None  # None: never looked at

    def clone(self):
        other = Rule(self.name, self.tank, self.side, self.level, self.action, self.target)
        other.was_true = self.was_true
        return other

    def describe(self):
        return (f"rule {self.name}: if {self.tank} {self.side} {self.level} "
                f"then {self.action} {self.target}")


# ---------------------------------------------------------------- world

class World:
    """Everything that exists. Dictionaries keep the order of adding."""

    def __init__(self):
        self.now = 0
        self.tanks = {}
        self.pipes = {}
        self.pumps = {}
        self.villages = {}
        self.rules = {}
        self.consumers = []  # pipes, pumps and villages in order of adding
        self.planned = {}    # time -> [(action, name)]

    def name_taken(self, name):
        return name in (RIVER, DRAIN) or any(
            name in group for group in
            (self.tanks, self.pipes, self.pumps, self.villages, self.rules))

    def clone(self):
        """A copy for looking ahead; it does not carry the past contents."""
        other = World()
        other.now = self.now
        other.tanks = {name: item.clone() for name, item in self.tanks.items()}
        other.pipes = {name: item.clone() for name, item in self.pipes.items()}
        other.pumps = {name: item.clone() for name, item in self.pumps.items()}
        other.villages = {name: item.clone() for name, item in self.villages.items()}
        other.rules = {name: item.clone() for name, item in self.rules.items()}
        groups = {Pipe: other.pipes, Pump: other.pumps, Village: other.villages}
        other.consumers = [groups[type(c)][c.name] for c in self.consumers]
        other.planned = {time: list(items) for time, items in self.planned.items()}
        return other

    def act(self, action, name):
        """Do an action; return False if it has no effect."""
        if action in PIPE_ACTIONS:
            pipe = self.pipes[name]
            wanted = action == "open"
            if pipe.is_open == wanted:
                return False
            pipe.is_open = wanted
            return True
        pump = self.pumps[name]
        if action == "start":
            if pump.state != "off":
                return False
            pump.starts += 1
            pump.state = "warming" if pump.warmup else "running"
            pump.until = self.now + pump.warmup
            return True
        if pump.state not in ("warming", "running"):
            return False
        pump.state = "off"
        return True

    def tick(self, log=None):
        """Let one minute pass. `log` receives the messages, if given."""
        self.now += 1
        now = self.now

        def say(text):
            if log is not None:
                log.append(f"{format_time(now)} {text}")

        for pump in self.pumps.values():
            if pump.state == "warming" and pump.until <= now:
                pump.state = "running"
                say(f"pump {pump.name} is running")
            elif pump.state == "broken" and pump.until <= now:
                pump.state = "off"
                say(f"pump {pump.name} is repaired")

        for action, name in self.planned.pop(now, ()):
            effect = self.act(action, name)
            say(f"plan: {action} {name}{'' if effect else ' (no effect)'}")

        self._flow(say)

        for rule in self.rules.values():
            true = self.tanks[rule.tank].holds(rule.side, rule.level)
            if true and not rule.was_true:
                effect = self.act(rule.action, rule.target)
                say(f"rule {rule.name}: {rule.action} {rule.target}"
                    f"{'' if effect else ' (no effect)'}")
            rule.was_true = true

    def _flow(self, say):
        tanks = self.tanks
        hour = self.now % DAY // 60
        wants = [c.want(hour) for c in self.consumers]
        demand = {}
        for consumer, want in zip(self.consumers, wants):
            if consumer.source != RIVER:
                demand[consumer.source] = demand.get(consumer.source, 0) + want

        gets = list(wants)
        for name, total in demand.items():
            content = tanks[name].content
            if content >= total:
                continue
            members = [i for i, c in enumerate(self.consumers) if c.source == name and wants[i]]
            left = content
            for i in members:
                gets[i] = content * wants[i] // total
                left -= gets[i]
            for i in members[:left]:
                gets[i] += 1

        incoming = dict.fromkeys(tanks, 0)
        outgoing = dict.fromkeys(tanks, 0)
        for consumer, want, got in zip(self.consumers, wants, gets):
            if consumer.source != RIVER:
                outgoing[consumer.source] += got
            if consumer.target != DRAIN:
                incoming[consumer.target] += got
            consumer.litres += got

        for name, tank in tanks.items():
            tank.previous = tank.content
            content = tank.content - outgoing[name] + incoming[name]
            lost = max(0, content - tank.size)
            content -= lost
            tank.content = content
            tank.total_in += incoming[name]
            tank.total_out += outgoing[name]
            tank.total_lost += lost
            if content < tank.lowest:
                tank.lowest = content
            if content > tank.highest:
                tank.highest = content
            tank.history.append(content)
            if lost and not tank.overflowing:
                say(f"tank {name} overflows")
            tank.overflowing = lost > 0

        for pump in self.pumps.values():
            if pump.state == "running":
                pump.minutes += 1

        shortage = {c.name: w - g for c, w, g in zip(self.consumers, wants, gets)
                    if type(c) is Village}
        for name, village in self.villages.items():
            missing = shortage[name]
            short = missing > 0
            village.missing += missing
            village.minutes_short += short
            if short != village.short:
                say(f"village {name} {'is short' if short else 'has enough'}")
            village.short = short


# ---------------------------------------------------------------- fields

def number_field(low, high):
    def parse(text):
        if re.fullmatch(r"[0-9]+", text) and low <= int(text) <= high:
            return int(text)
        raise CommandError(f"bad field {text}")
    return parse


def choice_field(*words):
    def parse(text):
        if text in words:
            return text
        raise CommandError(f"bad field {text}")
    return parse


def name_field(text):
    if NAME_RE.fullmatch(text):
        return text
    raise CommandError(f"bad field {text}")


def time_field(text):
    found = TIME_RE.fullmatch(text)
    if found:
        day, hour, minute = map(int, found.groups())
        if 1 <= day <= 99 and hour <= 23 and minute <= 59:
            return (day - 1) * DAY + hour * 60 + minute
    raise CommandError(f"bad field {text}")


ACTION = choice_field(*ACTIONS)
SIDE = choice_field("above", "below")
LEVEL = number_field(0, 1000000)
RATE = number_field(1, 10000)
USE = number_field(0, 10000)


def tank_fields(fields):
    name = name_field(fields[0])
    size = number_field(1, 1000000)(fields[1])
    return name, size, number_field(0, size)(fields[2])


def parsed_by(*parsers):
    def parse(fields):
        return tuple(parser(field) for parser, field in zip(parsers, fields))
    return parse


# command -> (number of fields, parser of all fields)
COMMANDS = {
    "new": (0, parsed_by()),
    "tank": (3, tank_fields),
    "pipe": (4, parsed_by(name_field, name_field, name_field, RATE)),
    "pump": (5, parsed_by(name_field, name_field, name_field, RATE, number_field(0, 60))),
    "village": (6, parsed_by(name_field, name_field, USE, USE, USE, USE)),
    "rule": (8, parsed_by(name_field, choice_field("if"), name_field, SIDE, LEVEL,
                          choice_field("then"), ACTION, name_field)),
    "drop": (1, parsed_by(name_field)),
    "at": (3, parsed_by(time_field, ACTION, name_field)),
    "open": (1, parsed_by(name_field)),
    "close": (1, parsed_by(name_field)),
    "start": (1, parsed_by(name_field)),
    "stop": (1, parsed_by(name_field)),
    "fail": (2, parsed_by(name_field, time_field)),
    "log": (1, parsed_by(choice_field("on", "off"))),
    "run": (1, parsed_by(time_field)),
    "until": (4, parsed_by(name_field, SIDE, LEVEL, time_field)),
    "show": (0, parsed_by()),
    "plans": (0, parsed_by()),
    "chart": (2, parsed_by(name_field, number_field(1, 1440))),
    "report": (0, parsed_by()),
    "forecast": (1, parsed_by(time_field)),
    "reserve": (2, parsed_by(name_field, time_field)),
    "way": (1, parsed_by(name_field)),
}


# ---------------------------------------------------------------- commands

class Interpreter:
    def __init__(self, out):
        self.out = out
        self.do_new()

    def emit(self, text):
        self.out.append(text)

    def execute(self, word, fields):
        if word not in COMMANDS:
            raise CommandError(f"unknown command {word}")
        count, parse = COMMANDS[word]
        if len(fields) != count:
            raise CommandError("wrong number of fields")
        arguments = parse(fields)
        if word in ACTIONS:
            self.do_action(word, *arguments)
        else:
            getattr(self, "do_" + word)(*arguments)

    # -- checks

    def lookup(self, group, kind, name):
        if name not in group:
            raise CommandError(f"no {kind} {name}")
        return group[name]

    def check_new_name(self, name):
        if self.world.name_taken(name):
            raise CommandError(f"{name} is there already")

    def check_future(self, time):
        if time <= self.world.now:
            raise CommandError(f"time {format_time(time)} is over")

    def check_level(self, tank_name, level):
        tank = self.lookup(self.world.tanks, "tank", tank_name)
        if level > tank.size:
            raise CommandError(f"tank {tank_name} holds only {tank.size}")
        return tank

    def check_target(self, action, name):
        if action in PIPE_ACTIONS:
            return self.lookup(self.world.pipes, "pipe", name)
        return self.lookup(self.world.pumps, "pump", name)

    def check_ends(self, source, target):
        if source != RIVER:
            self.lookup(self.world.tanks, "tank", source)
        if target != DRAIN:
            self.lookup(self.world.tanks, "tank", target)
        if source == target:
            raise CommandError("FROM and TO are the same")

    # -- building

    def do_new(self):
        self.world = World()
        self.log = False

    def do_tank(self, name, size, content):
        self.check_new_name(name)
        self.world.tanks[name] = Tank(name, size, content, self.world.now)

    def add_consumer(self, group, item):
        group[item.name] = item
        self.world.consumers.append(item)

    def do_pipe(self, name, source, target, rate):
        self.check_new_name(name)
        self.check_ends(source, target)
        self.add_consumer(self.world.pipes, Pipe(name, source, target, rate))

    def do_pump(self, name, source, target, rate, warmup):
        self.check_new_name(name)
        self.check_ends(source, target)
        self.add_consumer(self.world.pumps, Pump(name, source, target, rate, warmup))

    def do_village(self, name, tank, *uses):
        self.check_new_name(name)
        self.lookup(self.world.tanks, "tank", tank)
        self.add_consumer(self.world.villages, Village(name, tank, uses))

    def do_rule(self, name, _if, tank, side, level, _then, action, target):
        self.check_new_name(name)
        self.check_level(tank, level)
        self.check_target(action, target)
        self.world.rules[name] = Rule(name, tank, side, level, action, target)

    def do_drop(self, name):
        self.lookup(self.world.rules, "rule", name)
        del self.world.rules[name]

    # -- actions

    def do_at(self, time, action, name):
        self.check_future(time)
        self.check_target(action, name)
        self.world.planned.setdefault(time, []).append((action, name))

    def do_action(self, action, name):
        item = self.check_target(action, name)
        if not self.world.act(action, name):
            if action in PIPE_ACTIONS:
                raise CommandError(f"pipe {name} is {'open' if item.is_open else 'closed'}")
            raise CommandError(f"pump {name} is {item.state}")

    def do_fail(self, name, time):
        pump = self.lookup(self.world.pumps, "pump", name)
        if pump.state == "broken":
            raise CommandError(f"pump {name} is broken")
        self.check_future(time)
        pump.state, pump.until = "broken", time

    # -- time

    def do_log(self, word):
        self.log = word == "on"

    def tick(self):
        self.world.tick(self.out if self.log else None)

    def do_run(self, time):
        self.check_future(time)
        while self.world.now < time:
            self.tick()

    def do_until(self, name, side, level, time):
        tank = self.check_level(name, level)
        self.check_future(time)
        while self.world.now < time:
            self.tick()
            if tank.holds(side, level):
                self.emit(f"{name} is {side} {level} at {format_time(self.world.now)}")
                return
        self.emit(f"{name} is not {side} {level} until {format_time(time)}")

    # -- looking

    def do_show(self):
        world = self.world
        self.emit(f"time {format_time(world.now)}")
        width = max((len(name) for name in world.tanks), default=0)
        for name, tank in world.tanks.items():
            filled = tank.content * 20 // tank.size
            change = tank.content - tank.previous
            self.emit(f"{name:<{width}} [{'#' * filled}{'.' * (20 - filled)}] "
                      f"{tank.content}/{tank.size} {f'{change:+}' if change else '='}")
        pumps = world.pumps.values()
        lists = (
            ("open", [p.name for p in world.pipes.values() if p.is_open]),
            ("running", [p.name for p in pumps if p.state == "running"]),
            ("warming", [f"{p.name} until {format_time(p.until)}"
                         for p in pumps if p.state == "warming"]),
            ("broken", [f"{p.name} until {format_time(p.until)}"
                        for p in pumps if p.state == "broken"]),
        )
        for title, items in lists:
            if items:
                self.emit(f"{title}: {', '.join(items)}")

    def do_plans(self):
        lines = [rule.describe() + (" (true)" if rule.was_true else "")
                 for rule in self.world.rules.values()]
        for time in sorted(self.world.planned):
            lines += [f"at {format_time(time)} {action} {name}"
                      for action, name in self.world.planned[time]]
        self.out.extend(lines or ["no plans"])

    def do_chart(self, name, step):
        tank = self.lookup(self.world.tanks, "tank", name)
        now = self.world.now
        times = list(range(now, tank.added - 1, -step))[:60]
        times.reverse()
        values = [tank.history[t - tank.added] for t in times]
        for percent in range(100, 0, -10):
            columns = "".join("#" if v * 100 > (percent - 10) * tank.size else " " for v in values)
            self.emit(f"{percent:>3}% |{columns}".rstrip())
        self.emit(f"from {format_time(times[0])} to {format_time(times[-1])}")

    def do_report(self):
        world = self.world
        self.emit(f"time {format_time(world.now)}")
        for t in world.tanks.values():
            self.emit(f"tank {t.name}: {t.content} of {t.size}, {t.total_in} in, "
                      f"{t.total_out} out, {t.total_lost} lost, lowest {t.lowest}, "
                      f"highest {t.highest}")
        for p in world.pipes.values():
            self.emit(f"pipe {p.name}: {p.litres} litres, {'open' if p.is_open else 'closed'}")
        for p in world.pumps.values():
            self.emit(f"pump {p.name}: {p.litres} litres, {p.minutes} minutes, "
                      f"{p.starts} starts, {p.state}")
        for v in world.villages.values():
            wanted = v.litres + v.missing
            share = v.litres * 100 // wanted if wanted else 100
            self.emit(f"village {v.name}: {v.litres} litres, {v.missing} missing, "
                      f"{v.minutes_short} minutes short, {share}%")

    def do_forecast(self, time):
        self.check_future(time)
        world = self.world.clone()
        now = world.now
        extremes = {name: [t.content, now, t.content, now] for name, t in world.tanks.items()}
        tanks = [(t, extremes[name]) for name, t in world.tanks.items()]
        while world.now < time:
            world.tick()
            for tank, found in tanks:
                if tank.content < found[0]:
                    found[0:2] = tank.content, world.now
                if tank.content > found[2]:
                    found[2:4] = tank.content, world.now
            for tank, _ in tanks:
                tank.history = array("q")
        for name, tank in world.tanks.items():
            low, low_at, high, high_at = extremes[name]
            self.emit(f"tank {name}: {tank.content}, lowest {low} at {format_time(low_at)}, "
                      f"highest {high} at {format_time(high_at)}")
        for name, village in world.villages.items():
            missing = village.missing - self.world.villages[name].missing
            self.emit(f"village {name}: {missing} missing")
        if not world.tanks and not world.villages:
            self.emit("nothing to tell")

    def do_reserve(self, name, time):
        size = self.lookup(self.world.tanks, "tank", name).size
        self.check_future(time)
        for tenth in range(11):
            content = tenth * size // 10
            if self.never_short(name, content, time):
                self.emit(f"{name} needs {content}")
                return
        self.emit(f"{name} cannot do it")

    def never_short(self, name, content, time):
        world = self.world.clone()
        world.tanks[name].content = content
        tanks = list(world.tanks.values())
        villages = list(world.villages.values())
        while villages and world.now < time:
            world.tick()
            if any(v.short for v in villages):
                return False
            for tank in tanks:
                tank.history = array("q")
        return True

    def do_way(self, name):
        village = self.lookup(self.world.villages, "village", name)
        world = self.world
        links = [c for c in world.consumers if type(c) is not Village and c.target != DRAIN]
        distance = {village.source: 0}
        frontier = [village.source]
        while frontier:
            following = []
            for node in frontier:
                for link in links:
                    if link.target == node and link.source not in distance:
                        distance[link.source] = distance[node] + 1
                        following.append(link.source)
            frontier = following
        if RIVER not in distance:
            self.emit(f"no way to {name}")
            return
        parts, node = [RIVER], RIVER
        while node != village.source:
            # links are in order of adding, so the first fitting one counts
            link = next(c for c in links
                        if c.source == node and distance.get(c.target) == distance[node] - 1)
            node = link.target
            parts += [link.name, node]
        self.emit(" > ".join(parts + [name]))


def main():
    out = []
    interpreter = Interpreter(out)
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        fields = line.split()
        if not fields or fields[0].startswith("#"):
            continue
        try:
            interpreter.execute(fields[0], fields[1:])
        except CommandError as error:
            out.append(f"line {number}: {error}")
    sys.stdout.write("".join(line + "\n" for line in out))


if __name__ == "__main__":
    main()
