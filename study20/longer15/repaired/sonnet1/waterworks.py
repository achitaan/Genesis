#!/usr/bin/env python3
"""Minute by minute simulation of a village water supply."""

import re
import sys
from array import array
from collections import deque

DAY = 24 * 60
RIVER = "river"
DRAIN = "drain"
CHART_COLUMNS = 60


class CommandError(Exception):
    """An error message for the command being processed."""


def format_time(minutes):
    day, rest = divmod(minutes, DAY)
    return "%d:%02d:%02d" % (day + 1, rest // 60, rest % 60)


# ----------------------------------------------------------------- objects

class Tank:
    def __init__(self, name, size, content, now):
        self.name = name
        self.size = size
        self.content = content
        self.previous = content       # content one minute before
        self.added = now
        self.total_in = 0
        self.total_out = 0
        self.lost = 0
        self.lowest = content
        self.highest = content
        self.losing = False           # lost water in the last minute
        self.history = array("l", [content])

    def holds(self, side, level):
        return self.content > level if side == "above" else self.content < level


class Pipe:
    """A connection which lets water flow while it is open."""

    kind = "pipe"

    def __init__(self, name, source, target, rate):
        self.name = name
        self.source = source          # a Tank or None for the river
        self.target = target          # a Tank or None for the drain
        self.rate = rate
        self.is_open = True
        self.litres = 0

    def act(self, action, now):
        """Do open or close; report whether it had an effect."""
        wanted = action == "open"
        if self.is_open == wanted:
            return False
        self.is_open = wanted
        return True

    @property
    def state(self):
        return "open" if self.is_open else "closed"

    @property
    def flowing(self):
        return self.is_open


class Pump:
    kind = "pump"

    def __init__(self, name, source, target, rate, warmup):
        self.name = name
        self.source = source
        self.target = target
        self.rate = rate
        self.warmup = warmup
        self.state = "off"            # off, warming, running or broken
        self.until = 0                # end of warming or of the repair
        self.litres = 0
        self.minutes = 0
        self.starts = 0

    def act(self, action, now):
        """Do start or stop; report whether it had an effect."""
        if action == "start":
            if self.state != "off":
                return False
            self.starts += 1
            self.state = "warming" if self.warmup else "running"
            self.until = now + self.warmup
            return True
        if self.state not in ("warming", "running"):
            return False
        self.state = "off"
        return True

    @property
    def flowing(self):
        return self.state == "running"


class Village:
    kind = "village"

    def __init__(self, name, tank, uses):
        self.name = name
        self.source = tank
        self.uses = uses
        self.litres = 0
        self.missing = 0
        self.short_minutes = 0
        self.short = False            # was short in the last minute


class Rule:
    def __init__(self, name, tank, side, level, action, device):
        self.name = name
        self.tank = tank
        self.side = side
        self.level = level
        self.action = action
        self.device = device
        self.last = None              # truth when last looked at


# ----------------------------------------------------------------- simulation

class World:
    def __init__(self):
        self.now = 0
        self.logging = False
        self.tanks = {}
        self.pipes = {}
        self.pumps = {}
        self.villages = {}
        self.rules = {}
        self.consumers = []           # pipes, pumps, villages as added
        self.plans = {}               # time -> [(action, device)]

    def clone(self):
        """An independent silent copy, without the chart histories."""
        copy = World()
        copy.now = self.now
        for name, t in self.tanks.items():
            tank = Tank(name, t.size, t.content, t.added)
            tank.previous = t.previous
            tank.total_in = t.total_in
            tank.total_out = t.total_out
            tank.lost = t.lost
            tank.lowest = t.lowest
            tank.highest = t.highest
            tank.losing = t.losing
            tank.history = None
            copy.tanks[name] = tank

        def twin(obj):
            return None if obj is None else copy.tanks[obj.name]

        for name, p in self.pipes.items():
            pipe = Pipe(name, twin(p.source), twin(p.target), p.rate)
            pipe.is_open = p.is_open
            pipe.litres = p.litres
            copy.pipes[name] = pipe
        for name, q in self.pumps.items():
            pump = Pump(name, twin(q.source), twin(q.target), q.rate, q.warmup)
            pump.state = q.state
            pump.until = q.until
            pump.litres = q.litres
            pump.minutes = q.minutes
            pump.starts = q.starts
            copy.pumps[name] = pump
        for name, v in self.villages.items():
            village = Village(name, twin(v.source), v.uses)
            village.litres = v.litres
            village.missing = v.missing
            village.short_minutes = v.short_minutes
            village.short = v.short
            copy.villages[name] = village

        def device(obj):
            if obj.kind == "pipe":
                return copy.pipes[obj.name]
            if obj.kind == "pump":
                return copy.pumps[obj.name]
            return copy.villages[obj.name]

        for name, r in self.rules.items():
            rule = Rule(name, twin(r.tank), r.side, r.level, r.action, device(r.device))
            rule.last = r.last
            copy.rules[name] = rule
        copy.consumers = [device(c) for c in self.consumers]
        copy.plans = {time: [(a, device(d)) for a, d in entries]
                      for time, entries in self.plans.items()}
        return copy

    def step(self, log):
        """Simulate one minute; log is a list or None."""
        self.now += 1
        now = self.now
        stamp = format_time(now) if log is not None else ""

        for pump in self.pumps.values():
            if pump.state == "warming" and pump.until == now:
                pump.state = "running"
                if log is not None:
                    log.append("%s pump %s is running" % (stamp, pump.name))
            elif pump.state == "broken" and pump.until == now:
                pump.state = "off"
                if log is not None:
                    log.append("%s pump %s is repaired" % (stamp, pump.name))

        for action, device in self.plans.pop(now, ()):
            effect = device.act(action, now)
            if log is not None:
                log.append("%s plan: %s %s%s" % (stamp, action, device.name,
                                                 "" if effect else " (no effect)"))

        self._flow(log, stamp)

        for rule in self.rules.values():
            truth = rule.tank.holds(rule.side, rule.level)
            if truth and not rule.last:
                effect = rule.device.act(rule.action, now)
                if log is not None:
                    log.append("%s rule %s: %s %s%s"
                               % (stamp, rule.name, rule.action, rule.device.name,
                                  "" if effect else " (no effect)"))
            rule.last = truth

    def _flow(self, log, stamp):
        period = self.now % DAY // 360
        demands = []                  # (consumer, wanted litres)
        totals = {}                   # tank name -> litres wanted from it
        for consumer in self.consumers:
            if consumer.kind == "village":
                want = consumer.uses[period]
            elif consumer.flowing:
                want = consumer.rate
            else:
                continue
            demands.append((consumer, want))
            if consumer.source is not None:
                name = consumer.source.name
                totals[name] = totals.get(name, 0) + want

        grants = [want for _, want in demands]
        leftovers = {}
        for name, total in totals.items():
            if self.tanks[name].content < total:
                leftovers[name] = self.tanks[name].content
        if leftovers:
            for i, (consumer, want) in enumerate(demands):
                tank = consumer.source
                if tank is not None and tank.name in leftovers:
                    grants[i] = tank.content * want // totals[tank.name]
                    leftovers[tank.name] -= grants[i]
            for i, (consumer, want) in enumerate(demands):
                tank = consumer.source
                if want and tank is not None and leftovers.get(tank.name, 0) > 0:
                    grants[i] += 1
                    leftovers[tank.name] -= 1

        for tank in self.tanks.values():
            tank.previous = tank.content
        short = set()
        arrivals = {}
        for (consumer, want), got in zip(demands, grants):
            tank = consumer.source
            if tank is not None:
                tank.content -= got
                tank.total_out += got
            consumer.litres += got
            if consumer.kind == "village":
                consumer.missing += want - got
                if got < want:
                    consumer.short_minutes += 1
                    short.add(consumer.name)
                continue
            if consumer.kind == "pump":
                consumer.minutes += 1
            if consumer.target is not None:
                name = consumer.target.name
                arrivals[name] = arrivals.get(name, 0) + got

        for tank in self.tanks.values():
            came = arrivals.get(tank.name, 0)
            tank.content += came
            tank.total_in += came
            spill = max(0, tank.content - tank.size)
            tank.content -= spill
            tank.lost += spill
            if spill and not tank.losing and log is not None:
                log.append("%s tank %s overflows" % (stamp, tank.name))
            tank.losing = spill > 0
            tank.lowest = min(tank.lowest, tank.content)
            tank.highest = max(tank.highest, tank.content)
            if tank.history is not None:
                tank.history.append(tank.content)

        for village in self.villages.values():
            is_short = village.name in short
            if is_short != village.short and log is not None:
                log.append("%s village %s %s" % (stamp, village.name,
                                                 "is short" if is_short
                                                 else "has enough"))
            village.short = is_short


# ----------------------------------------------------------------- program

class Program:
    def __init__(self):
        self.world = World()
        self.output = []

    def say(self, text):
        self.output.append(text)

    def log(self):
        return self.output if self.world.logging else None

    # lookups and checks

    def require(self, table, kind, name):
        obj = getattr(self.world, table).get(name)
        if obj is None:
            raise CommandError("no %s %s" % (kind, name))
        return obj

    def new_name(self, name):
        world = self.world
        if name in (RIVER, DRAIN) or any(
                name in table for table in (world.tanks, world.pipes, world.pumps,
                                            world.villages, world.rules)):
            raise CommandError("%s is there already" % name)

    def future(self, time):
        if time <= self.world.now:
            raise CommandError("time %s is over" % format_time(time))

    def device(self, action, name):
        if action in ("open", "close"):
            return self.require("pipes", "pipe", name)
        return self.require("pumps", "pump", name)

    def check_level(self, tank, level):
        if level > tank.size:
            raise CommandError("tank %s holds only %d" % (tank.name, tank.size))

    def ends(self, source, target):
        first = None if source == RIVER else self.require("tanks", "tank", source)
        second = None if target == DRAIN else self.require("tanks", "tank", target)
        if first is not None and first is second:
            raise CommandError("FROM and TO are the same")
        return first, second

    # building

    def cmd_new(self):
        self.world = World()

    def cmd_tank(self, name, size, content):
        self.new_name(name)
        self.world.tanks[name] = Tank(name, size, content, self.world.now)

    def cmd_pipe(self, name, source, target, rate):
        self.new_name(name)
        pipe = Pipe(name, *self.ends(source, target), rate)
        self.world.pipes[name] = pipe
        self.world.consumers.append(pipe)

    def cmd_pump(self, name, source, target, rate, warmup):
        self.new_name(name)
        pump = Pump(name, *self.ends(source, target), rate, warmup)
        self.world.pumps[name] = pump
        self.world.consumers.append(pump)

    def cmd_village(self, name, tank, *uses):
        self.new_name(name)
        village = Village(name, self.require("tanks", "tank", tank), uses)
        self.world.villages[name] = village
        self.world.consumers.append(village)

    def cmd_rule(self, name, _if, tank_name, side, level, _then, action, target):
        self.new_name(name)
        tank = self.require("tanks", "tank", tank_name)
        self.check_level(tank, level)
        device = self.device(action, target)
        self.world.rules[name] = Rule(name, tank, side, level, action, device)

    def cmd_drop(self, name):
        self.require("rules", "rule", name)
        del self.world.rules[name]

    # actions

    def cmd_at(self, time, action, name):
        self.future(time)
        device = self.device(action, name)
        self.world.plans.setdefault(time, []).append((action, device))

    def act_now(self, action, name):
        device = self.device(action, name)
        if not device.act(action, self.world.now):
            raise CommandError("%s %s is %s" % (device.kind, name, device.state))

    def cmd_open(self, name):
        self.act_now("open", name)

    def cmd_close(self, name):
        self.act_now("close", name)

    def cmd_start(self, name):
        self.act_now("start", name)

    def cmd_stop(self, name):
        self.act_now("stop", name)

    def cmd_fail(self, name, time):
        pump = self.require("pumps", "pump", name)
        if pump.state == "broken":
            raise CommandError("pump %s is broken" % name)
        self.future(time)
        pump.state = "broken"
        pump.until = time

    def cmd_log(self, word):
        self.world.logging = word == "on"

    # time

    def cmd_run(self, time):
        self.future(time)
        log = self.log()
        while self.world.now < time:
            self.world.step(log)

    def cmd_until(self, name, side, level, time):
        tank = self.require("tanks", "tank", name)
        self.check_level(tank, level)
        self.future(time)
        log = self.log()
        while self.world.now < time:
            self.world.step(log)
            if tank.holds(side, level):
                self.say("%s is %s %d at %s" % (name, side, level,
                                                format_time(self.world.now)))
                return
        self.say("%s is not %s %d until %s" % (name, side, level, format_time(time)))

    # output

    def cmd_show(self):
        world = self.world
        self.say("time %s" % format_time(world.now))
        width = max((len(n) for n in world.tanks), default=0)
        for tank in world.tanks.values():
            full = tank.content * 20 // tank.size
            change = tank.content - tank.previous
            if world.now == tank.added:
                change = 0
            self.say("%s [%s] %d/%d %s" % (
                tank.name.ljust(width), "#" * full + "." * (20 - full),
                tank.content, tank.size, "%+d" % change if change else "="))
        pumps = world.pumps.values()
        groups = [("open", [p.name for p in world.pipes.values() if p.is_open]),
                  ("running", [p.name for p in pumps if p.state == "running"])]
        for state in ("warming", "broken"):
            groups.append((state, ["%s until %s" % (p.name, format_time(p.until))
                                   for p in pumps if p.state == state]))
        for label, names in groups:
            if names:
                self.say("%s: %s" % (label, ", ".join(names)))

    def cmd_plans(self):
        world = self.world
        lines = []
        for rule in world.rules.values():
            lines.append("rule %s: if %s %s %d then %s %s%s" % (
                rule.name, rule.tank.name, rule.side, rule.level, rule.action,
                rule.device.name, " (true)" if rule.last else ""))
        for time in sorted(world.plans):
            for action, device in world.plans[time]:
                lines.append("at %s %s %s" % (format_time(time), action, device.name))
        for line in lines or ["no plans"]:
            self.say(line)

    def cmd_chart(self, name, step):
        tank = self.require("tanks", "tank", name)
        now = self.world.now
        count = min((now - tank.added) // step + 1, CHART_COLUMNS)
        times = [now - step * i for i in reversed(range(count))]
        values = [tank.history[t - tank.added] for t in times]
        for percent in range(100, 0, -10):
            columns = "".join(
                "#" if v * 100 > (percent - 10) * tank.size else " " for v in values)
            self.say(("%3d%% |%s" % (percent, columns)).rstrip(" "))
        self.say("from %s to %s" % (format_time(times[0]), format_time(now)))

    def cmd_report(self):
        world = self.world
        self.say("time %s" % format_time(world.now))
        for t in world.tanks.values():
            self.say("tank %s: %d of %d, %d in, %d out, %d lost, lowest %d, "
                     "highest %d" % (t.name, t.content, t.size, t.total_in,
                                     t.total_out, t.lost, t.lowest, t.highest))
        for p in world.pipes.values():
            self.say("pipe %s: %d litres, %s" % (p.name, p.litres, p.state))
        for p in world.pumps.values():
            self.say("pump %s: %d litres, %d minutes, %d starts, %s"
                     % (p.name, p.litres, p.minutes, p.starts, p.state))
        for v in world.villages.values():
            wanted = v.litres + v.missing
            share = v.litres * 100 // wanted if wanted else 100
            self.say("village %s: %d litres, %d missing, %d minutes short, %d%%"
                     % (v.name, v.litres, v.missing, v.short_minutes, share))

    def cmd_forecast(self, time):
        self.future(time)
        world = self.world.clone()
        extremes = {name: [(t.content, world.now), (t.content, world.now)]
                    for name, t in world.tanks.items()}
        while world.now < time:
            world.step(None)
            for name, tank in world.tanks.items():
                low, high = extremes[name]
                if tank.content < low[0]:
                    extremes[name][0] = (tank.content, world.now)
                if tank.content > high[0]:
                    extremes[name][1] = (tank.content, world.now)
        for name, tank in world.tanks.items():
            low, high = extremes[name]
            self.say("tank %s: %d, lowest %d at %s, highest %d at %s"
                     % (name, tank.content, low[0], format_time(low[1]),
                        high[0], format_time(high[1])))
        for name, village in world.villages.items():
            missing = village.missing - self.world.villages[name].missing
            self.say("village %s: %d missing" % (name, missing))
        if not world.tanks and not world.villages:
            self.say("nothing to tell")

    def cmd_reserve(self, name, time):
        tank = self.require("tanks", "tank", name)
        self.future(time)
        for tenth in range(11):
            content = tenth * tank.size // 10
            if self._never_short(name, content, time):
                self.say("%s needs %d" % (name, content))
                return
        self.say("%s cannot do it" % name)

    def _never_short(self, name, content, time):
        world = self.world.clone()
        world.tanks[name].content = content
        before = sum(v.missing for v in world.villages.values())
        while world.now < time:
            world.step(None)
            if sum(v.missing for v in world.villages.values()) != before:
                return False
        return True

    def cmd_way(self, name):
        village = self.require("villages", "village", name)
        links = {}
        for link in self.world.consumers:
            if link.kind != "village" and link.target is not None:
                key = link.source.name if link.source else RIVER
                links.setdefault(key, []).append(link)
        paths = {RIVER: [RIVER]}
        queue = deque([RIVER])
        while queue:
            here = queue.popleft()
            for link in links.get(here, ()):
                there = link.target.name
                if there not in paths:
                    paths[there] = paths[here] + [link.name, there]
                    queue.append(there)
        path = paths.get(village.source.name)
        if path is None:
            self.say("no way to %s" % name)
        else:
            self.say(" > ".join(path + [name]))


# ----------------------------------------------------------------- fields

def number(low, high):
    def check(word):
        if not re.fullmatch(r"[0-9]+", word):
            return None
        value = int(word)
        return value if low <= value <= high else None

    return check


def choice(*words):
    return lambda word: word if word in words else None


def name_field(word):
    return word if re.fullmatch(r"[a-z][a-z0-9]{0,11}", word) else None


def time_field(word):
    found = re.fullmatch(r"([0-9]+):([0-9]{2}):([0-9]{2})", word)
    if not found:
        return None
    day, hour, minute = map(int, found.groups())
    if not (1 <= day <= 99 and hour <= 23 and minute <= 59):
        return None
    return (day - 1) * DAY + hour * 60 + minute


LEVEL = number(0, 1000000)
SIDE = choice("above", "below")
ACTION = choice("open", "close", "start", "stop")
RATE = number(1, 10000)
USE = number(0, 10000)

COMMANDS = {
    "new": (),
    "tank": (name_field, number(1, 1000000), LEVEL),
    "pipe": (name_field, name_field, name_field, RATE),
    "pump": (name_field, name_field, name_field, RATE, number(0, 60)),
    "village": (name_field, name_field, USE, USE, USE, USE),
    "rule": (name_field, choice("if"), name_field, SIDE, LEVEL, choice("then"),
             ACTION, name_field),
    "drop": (name_field,),
    "at": (time_field, ACTION, name_field),
    "open": (name_field,),
    "close": (name_field,),
    "start": (name_field,),
    "stop": (name_field,),
    "fail": (name_field, time_field),
    "log": (choice("on", "off"),),
    "run": (time_field,),
    "until": (name_field, SIDE, LEVEL, time_field),
    "show": (),
    "plans": (),
    "chart": (name_field, number(1, 1440)),
    "report": (),
    "forecast": (time_field,),
    "reserve": (name_field, time_field),
    "way": (name_field,),
}


def parse(words):
    command, fields = words[0], words[1:]
    checks = COMMANDS.get(command)
    if checks is None:
        raise CommandError("unknown command %s" % command)
    if len(fields) != len(checks):
        raise CommandError("wrong number of fields")
    values = []
    for field, check in zip(fields, checks):
        value = check(field)
        # The content of a tank is also limited by its size.
        if value is not None and command == "tank" and len(values) == 2 \
                and value > values[1]:
            value = None
        if value is None:
            raise CommandError("bad field %s" % field)
        values.append(value)
    return command, values


def run(text):
    program = Program()
    for number_, line in enumerate(text.split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            command, values = parse(words)
            getattr(program, "cmd_" + command)(*values)
        except CommandError as error:
            program.say("line %d: %s" % (number_, error))
    return "".join(out + "\n" for out in program.output)


def main():
    sys.stdout.write(run(sys.stdin.read()))


if __name__ == "__main__":
    main()
