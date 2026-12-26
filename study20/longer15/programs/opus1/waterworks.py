"""Simulate the water supply of some villages, minute by minute.

Reads commands from standard input and prints their results.  The parts are:

  Tank, Pipe, Pump, Village, Rule, Plan   what there is
  Network                                 all of them together, and what
                                          happens to them in a minute
  Session                                 the commands

Times are kept as the number of minutes since 1:00:00.
"""

import copy
import re
import sys
from collections import deque, namedtuple

RIVER = "river"
DRAIN = "drain"

MINUTES_PER_DAY = 24 * 60
MINUTES_PER_USE = 6 * 60  # how long each of the four USEs of a village lasts

GAUGE_WIDTH = 20
CHART_COLUMNS = 60

NAME_FORM = re.compile(r"[a-z][a-z0-9]{0,11}")
NUMBER_FORM = re.compile(r"[0-9]+")
TIME_FORM = re.compile(r"([0-9]+):([0-9]{2}):([0-9]{2})")


class CommandError(Exception):
    """An error to be reported for a line of the input."""


def format_time(time):
    days, minutes = divmod(time, MINUTES_PER_DAY)
    return f"{days + 1}:{minutes // 60:02}:{minutes % 60:02}"


# ---------------------------------------------------------------- the things

class Tank:
    def __init__(self, name, size, content):
        self.name = name
        self.size = size
        self.content = content
        self.previous = content  # the content one minute before
        self.lowest = content
        self.highest = content
        self.total_in = 0
        self.total_out = 0
        self.lost = 0
        self.overflowing = False

    def settle(self, put_in, taken_out):
        """End a minute with this flow; is it the first one with a loss?"""
        self.previous = self.content
        self.total_in += put_in
        self.total_out += taken_out
        content = self.content + put_in - taken_out
        excess = content - self.size
        was_overflowing = self.overflowing
        self.overflowing = excess > 0
        if excess > 0:
            self.lost += excess
            content = self.size
        self.content = content
        if content < self.lowest:
            self.lowest = content
        if content > self.highest:
            self.highest = content
        return self.overflowing and not was_overflowing

    def is_beyond(self, side, level):
        return self.content > level if side == "above" else self.content < level


class Conduit:
    """What pipes and pumps have in common.

    The source is a Tank or None for the river, the target a Tank or None
    for the drain.
    """

    def __init__(self, name, source, target, rate):
        self.name = name
        self.source = source
        self.target = target
        self.rate = rate
        self.litres = 0

    def want(self, use_index):
        return self.rate if self.is_flowing else 0

    def take(self, wanted, amount):
        self.litres += amount


class Pipe(Conduit):
    def __init__(self, name, source, target, rate):
        super().__init__(name, source, target, rate)
        self.is_flowing = True

    @property
    def state(self):
        return "open" if self.is_flowing else "closed"

    def act(self, action, now):
        """Do the action; False if it has no effect."""
        flowing = action == "open"
        if flowing == self.is_flowing:
            return False
        self.is_flowing = flowing
        return True


class Pump(Conduit):
    def __init__(self, name, source, target, rate, warmup):
        super().__init__(name, source, target, rate)
        self.warmup = warmup
        self.state = "off"  # or warming, running, broken
        self.until = None  # when warming or being broken is over
        self.minutes = 0
        self.starts = 0

    @property
    def is_flowing(self):
        return self.state == "running"

    def take(self, wanted, amount):
        super().take(wanted, amount)
        self.minutes += 1

    def act(self, action, now):
        """Do the action; False if it has no effect."""
        if action == "start":
            if self.state != "off":
                return False
            self.starts += 1
            if self.warmup:
                self._change("warming", now + self.warmup)
            else:
                self._change("running")
        else:
            if self.state not in ("warming", "running"):
                return False
            self._change("off")
        return True

    def fail(self, until):
        self._change("broken", until)

    def pass_time(self, now):
        """End warming or being broken if it is time; tells what happened."""
        if self.until != now:
            return None
        if self.state == "warming":
            self._change("running")
            return "running"
        self._change("off")
        return "repaired"

    def _change(self, state, until=None):
        self.state = state
        self.until = until


class Village:
    def __init__(self, name, source, uses):
        self.name = name
        self.source = source
        self.uses = uses
        self.wanted = 0
        self.litres = 0
        self.minutes_short = 0
        self.is_short = False
        self.was_short = False  # in the minute before

    # Seen by the Network like a pipe that leads out of it.
    target = None
    is_flowing = True

    @property
    def missing(self):
        return self.wanted - self.litres

    def want(self, use_index):
        return self.uses[use_index]

    def take(self, wanted, amount):
        self.wanted += wanted
        self.litres += amount
        self.was_short = self.is_short
        self.is_short = amount < wanted
        if self.is_short:
            self.minutes_short += 1


class Rule:
    def __init__(self, name, tank, side, level, action, target):
        self.name = name
        self.tank = tank
        self.side = side
        self.level = level
        self.action = action
        self.target = target
        self.was_true = False

    def becomes_true(self):
        """Look at the rule; is it true now without having been so before?"""
        before = self.was_true
        self.was_true = self.tank.is_beyond(self.side, self.level)
        return self.was_true and not before

    def __str__(self):
        return (f"rule {self.name}: if {self.tank.name} {self.side} {self.level}"
                f" then {self.action} {self.target.name}")


Plan = namedtuple("Plan", "time action target")


# ---------------------------------------------------------------- the network

def share_out(content, wants):
    """Divide too little water among those who want it."""
    total = sum(wants)
    shares = [content * want // total for want in wants]
    left_over = content - sum(shares)
    for index, want in enumerate(wants):
        if left_over == 0:
            break
        if want > 0:
            shares[index] += 1
            left_over -= 1
    return shares


class Network:
    """Everything there is at a certain time.  All dicts are in order."""

    def __init__(self):
        self.time = 0
        self.tanks = {}
        self.pipes = {}
        self.pumps = {}
        self.villages = {}
        self.rules = {}
        self.plans = []  # by time, then in the order in which they were given
        self.takers = []  # pipes, pumps and villages together, in order
        self.logging = False
        self.log = []
        self._demands = None  # see _find_demands

    def copy(self):
        """A copy to try something out, which writes no log."""
        result = copy.deepcopy(self)
        result.logging = False
        return result

    def has_name(self, name):
        return name in (RIVER, DRAIN) or any(
            name in table for table in
            (self.tanks, self.pipes, self.pumps, self.villages, self.rules))

    # Changes from outside.

    def add_tank(self, tank):
        self.tanks[tank.name] = tank
        self._demands = None

    def add_taker(self, table, taker):
        """Add a pipe, pump or village to its table."""
        table[taker.name] = taker
        self.takers.append(taker)
        self._demands = None

    def add_plan(self, plan):
        self.plans.append(plan)
        self.plans.sort(key=lambda plan: plan.time)

    def act(self, action, target):
        """Do an action with a pipe or pump; False if it has no effect."""
        self._demands = None
        return target.act(action, self.time)

    def fail(self, pump, until):
        self._demands = None
        pump.fail(until)

    # What happens in a minute.

    def pass_minute(self):
        self.time += 1
        self._update_pumps()
        self._do_plans()
        self._flow()
        self._look_at_rules()

    def _write_log(self, text):
        if self.logging:
            self.log.append(f"{format_time(self.time)} {text}")

    def _act_logged(self, origin, action, target):
        remark = "" if self.act(action, target) else " (no effect)"
        self._write_log(f"{origin}: {action} {target.name}{remark}")

    def _update_pumps(self):
        for pump in self.pumps.values():
            change = pump.pass_time(self.time)
            if change:
                self._demands = None
                self._write_log(f"pump {pump.name} is {change}")

    def _do_plans(self):
        while self.plans and self.plans[0].time == self.time:
            plan = self.plans.pop(0)
            self._act_logged("plan", plan.action, plan.target)

    def _find_demands(self):
        """Who wants how much: [(source, takers, wants, sum of wants)].

        This is kept until something changes that has to do with it.
        """
        use_index = self.time % MINUTES_PER_DAY // MINUTES_PER_USE
        by_source = {}
        for taker in self.takers:
            if taker.is_flowing:
                by_source.setdefault(taker.source, []).append(taker)
        demands = []
        for source, takers in by_source.items():
            wants = [taker.want(use_index) for taker in takers]
            demands.append((source, takers, wants, sum(wants)))
        return demands

    def _flow(self):
        if self._demands is None or self.time % MINUTES_PER_USE == 0:
            self._demands = self._find_demands()
        put_in = dict.fromkeys(self.tanks.values(), 0)
        taken_out = put_in.copy()
        for source, takers, wants, total in self._demands:
            shares = wants
            if source is not None:
                if total > source.content:
                    shares = share_out(source.content, wants)
                    total = source.content
                taken_out[source] = total
            for taker, wanted, amount in zip(takers, wants, shares):
                taker.take(wanted, amount)
                if taker.target is not None:
                    put_in[taker.target] += amount
        for tank, amount in put_in.items():
            if tank.settle(amount, taken_out[tank]):
                self._write_log(f"tank {tank.name} overflows")
        for village in self.villages.values():
            if village.is_short != village.was_short:
                state = "is short" if village.is_short else "has enough"
                self._write_log(f"village {village.name} {state}")

    def _look_at_rules(self):
        for rule in self.rules.values():
            if rule.becomes_true():
                self._act_logged(f"rule {rule.name}", rule.action, rule.target)

    # Questions.

    def way_to(self, village):
        """The names on the first shortest way from the river, or None."""
        conduits = [taker for taker in self.takers if isinstance(taker, Conduit)]
        # Count the pipes and pumps from every tank to the village, backwards.
        distance = {village.source: 0}
        queue = deque([village.source])
        while queue:
            place = queue.popleft()
            for conduit in conduits:
                if conduit.target is place and conduit.source not in distance:
                    distance[conduit.source] = distance[place] + 1
                    if conduit.source is not None:
                        queue.append(conduit.source)
        if None not in distance:
            return None
        names = [RIVER]
        place = None
        while place is not village.source:
            conduit = next(
                conduit for conduit in conduits
                if conduit.source is place and conduit.target is not None
                and distance.get(conduit.target) == distance[place] - 1)
            place = conduit.target
            names += [conduit.name, place.name]
        return names + [village.name]


# ---------------------------------------------------------------- fields

def number_field(lowest, highest):
    def read(text):
        if NUMBER_FORM.fullmatch(text) and lowest <= int(text) <= highest:
            return int(text)
        raise ValueError
    return read


def word_field(*words):
    def read(text):
        if text in words:
            return text
        raise ValueError
    return read


def name_field(text):
    if NAME_FORM.fullmatch(text):
        return text
    raise ValueError


def time_field(text):
    found = TIME_FORM.fullmatch(text)
    if found:
        day, hour, minute = map(int, found.groups())
        if 1 <= day <= 99 and hour <= 23 and minute <= 59:
            return ((day - 1) * 24 + hour) * 60 + minute
    raise ValueError


SIDE = word_field("above", "below")
LEVEL = number_field(0, 1_000_000)
ACTION = word_field("open", "close", "start", "stop")
RATE = number_field(1, 10_000)
USE = number_field(0, 10_000)


# ---------------------------------------------------------------- commands

class Session:
    """Carries out the commands and collects the output."""

    def __init__(self):
        self.output = []
        self._reset()
        # The form of every command: its action and its fields.
        self._commands = {
            "new": (self._reset,),
            "tank": (self._tank, name_field, number_field(1, 1_000_000), LEVEL),
            "pipe": (self._pipe, name_field, name_field, name_field, RATE),
            "pump": (self._pump, name_field, name_field, name_field, RATE,
                     number_field(0, 60)),
            "village": (self._village, name_field, name_field, USE, USE, USE, USE),
            "rule": (self._rule, name_field, word_field("if"), name_field, SIDE, LEVEL,
                     word_field("then"), ACTION, name_field),
            "drop": (self._drop, name_field),
            "at": (self._at, time_field, ACTION, name_field),
            "open": (lambda name: self._act("open", name), name_field),
            "close": (lambda name: self._act("close", name), name_field),
            "start": (lambda name: self._act("start", name), name_field),
            "stop": (lambda name: self._act("stop", name), name_field),
            "fail": (self._fail, name_field, time_field),
            "log": (self._log, word_field("on", "off")),
            "run": (self._run, time_field),
            "until": (self._until, name_field, SIDE, LEVEL, time_field),
            "show": (self._show,),
            "plans": (self._plans,),
            "chart": (self._chart, name_field, number_field(1, 1440)),
            "report": (self._report,),
            "forecast": (self._forecast, time_field),
            "reserve": (self._reserve, name_field, time_field),
            "way": (self._way, name_field),
        }

    def execute(self, line):
        word, *fields = line.split()
        if word not in self._commands:
            raise CommandError(f"unknown command {word}")
        action, *readers = self._commands[word]
        if len(fields) != len(readers):
            raise CommandError("wrong number of fields")
        values = []
        for reader, field in zip(readers, fields):
            try:
                values.append(reader(field))
            except ValueError:
                raise CommandError(f"bad field {field}") from None
        if word == "tank" and values[2] > values[1]:
            raise CommandError(f"bad field {fields[2]}")
        action(*values)

    def _print(self, text):
        self.output.append(text)

    # Looking things up, with the errors for what is not there.

    def _check_new_name(self, name):
        if self._network.has_name(name):
            raise CommandError(f"{name} is there already")

    @staticmethod
    def _find(table, kind, name):
        if name not in table:
            raise CommandError(f"no {kind} {name}")
        return table[name]

    def _find_tank(self, name):
        return self._find(self._network.tanks, "tank", name)

    def _find_pump(self, name):
        return self._find(self._network.pumps, "pump", name)

    def _find_target(self, action, name):
        """The pipe or pump for an action."""
        if action in ("open", "close"):
            return self._find(self._network.pipes, "pipe", name)
        return self._find_pump(name)

    def _find_tank_for_level(self, name, level):
        tank = self._find_tank(name)
        if level > tank.size:
            raise CommandError(f"tank {name} holds only {tank.size}")
        return tank

    def _check_future(self, time):
        if time <= self._network.time:
            raise CommandError(f"time {format_time(time)} is over")

    # Building.

    def _reset(self):
        self._network = Network()
        self._history = {}  # name of a tank: its content in every minute

    def _tank(self, name, size, content):
        self._check_new_name(name)
        self._network.add_tank(Tank(name, size, content))
        self._history[name] = [content]

    def _ends(self, name, source_name, target_name):
        """Check a new pipe or pump; gives the tanks at its ends."""
        self._check_new_name(name)
        source = None if source_name == RIVER else self._find_tank(source_name)
        target = None if target_name == DRAIN else self._find_tank(target_name)
        if source is target and source is not None:
            raise CommandError("FROM and TO are the same")
        return source, target

    def _pipe(self, name, source, target, rate):
        ends = self._ends(name, source, target)
        self._network.add_taker(self._network.pipes, Pipe(name, *ends, rate))

    def _pump(self, name, source, target, rate, warmup):
        ends = self._ends(name, source, target)
        self._network.add_taker(self._network.pumps, Pump(name, *ends, rate, warmup))

    def _village(self, name, tank, *uses):
        self._check_new_name(name)
        village = Village(name, self._find_tank(tank), uses)
        self._network.add_taker(self._network.villages, village)

    def _rule(self, name, _if, tank_name, side, level, _then, action, target_name):
        self._check_new_name(name)
        tank = self._find_tank_for_level(tank_name, level)
        target = self._find_target(action, target_name)
        self._network.rules[name] = Rule(name, tank, side, level, action, target)

    def _drop(self, name):
        self._find(self._network.rules, "rule", name)
        del self._network.rules[name]

    def _at(self, time, action, name):
        self._check_future(time)
        self._network.add_plan(Plan(time, action, self._find_target(action, name)))

    # Acting.

    def _act(self, action, name):
        target = self._find_target(action, name)
        if not self._network.act(action, target):
            kind = "pipe" if isinstance(target, Pipe) else "pump"
            raise CommandError(f"{kind} {name} is {target.state}")

    def _fail(self, name, until):
        pump = self._find_pump(name)
        if pump.state == "broken":
            raise CommandError(f"pump {name} is broken")
        self._check_future(until)
        self._network.fail(pump, until)

    def _log(self, word):
        self._network.logging = word == "on"

    # Letting time go on.

    def _pass_minute(self):
        network = self._network
        network.pass_minute()
        for name, tank in network.tanks.items():
            self._history[name].append(tank.content)
        if network.log:
            self.output += network.log
            network.log.clear()

    def _run(self, time):
        self._check_future(time)
        while self._network.time < time:
            self._pass_minute()

    def _until(self, name, side, level, time):
        tank = self._find_tank_for_level(name, level)
        self._check_future(time)
        while self._network.time < time:
            self._pass_minute()
            if tank.is_beyond(side, level):
                now = format_time(self._network.time)
                self._print(f"{name} is {side} {level} at {now}")
                return
        self._print(f"{name} is not {side} {level} until {format_time(time)}")

    # Showing.

    def _print_time(self):
        self._print(f"time {format_time(self._network.time)}")

    def _show(self):
        network = self._network
        self._print_time()
        width = max(map(len, network.tanks), default=0)
        for tank in network.tanks.values():
            filled = tank.content * GAUGE_WIDTH // tank.size
            gauge = ("#" * filled).ljust(GAUGE_WIDTH, ".")
            change = tank.content - tank.previous
            self._print(f"{tank.name:<{width}} [{gauge}] {tank.content}/{tank.size}"
                        f" {f'{change:+}' if change else '='}")
        self._print_names("open", [
            pipe.name for pipe in network.pipes.values() if pipe.is_flowing])
        for state in ("running", "warming", "broken"):
            self._print_names(state, [
                pump.name if pump.until is None
                else f"{pump.name} until {format_time(pump.until)}"
                for pump in network.pumps.values() if pump.state == state])

    def _print_names(self, title, names):
        if names:
            self._print(f"{title}: {', '.join(names)}")

    def _plans(self):
        network = self._network
        for rule in network.rules.values():
            self._print(f"{rule} (true)" if rule.was_true else str(rule))
        for plan in network.plans:
            self._print(f"at {format_time(plan.time)} {plan.action} {plan.target.name}")
        if not network.rules and not network.plans:
            self._print("no plans")

    def _chart(self, name, step):
        size = self._find_tank(name).size
        contents = self._history[name][::-step][:CHART_COLUMNS][::-1]
        for percent in range(100, 0, -10):
            columns = "".join("#" if content * 100 > (percent - 10) * size else " "
                              for content in contents)
            self._print(f"{percent:3}% |{columns}".rstrip())
        now = self._network.time
        first = now - (len(contents) - 1) * step
        self._print(f"from {format_time(first)} to {format_time(now)}")

    def _report(self):
        network = self._network
        self._print_time()
        for tank in network.tanks.values():
            self._print(f"tank {tank.name}: {tank.content} of {tank.size},"
                        f" {tank.total_in} in, {tank.total_out} out, {tank.lost} lost,"
                        f" lowest {tank.lowest}, highest {tank.highest}")
        for pipe in network.pipes.values():
            self._print(f"pipe {pipe.name}: {pipe.litres} litres, {pipe.state}")
        for pump in network.pumps.values():
            self._print(f"pump {pump.name}: {pump.litres} litres, {pump.minutes} minutes,"
                        f" {pump.starts} starts, {pump.state}")
        for village in network.villages.values():
            wanted = village.wanted
            percent = village.litres * 100 // wanted if wanted else 100
            self._print(f"village {village.name}: {village.litres} litres,"
                        f" {village.missing} missing,"
                        f" {village.minutes_short} minutes short, {percent}%")

    # Looking ahead.

    def _forecast(self, time):
        self._check_future(time)
        network = self._network.copy()
        tanks = network.tanks.values()
        villages = network.villages.values()
        if not tanks:  # and so no villages either
            self._print("nothing to tell")
            return
        missing_before = {village: village.missing for village in villages}
        # The content and the time of both extremes.
        lowest = {tank: (tank.content, network.time) for tank in tanks}
        highest = lowest.copy()
        while network.time < time:
            network.pass_minute()
            for tank in tanks:
                if tank.content < lowest[tank][0]:
                    lowest[tank] = tank.content, network.time
                elif tank.content > highest[tank][0]:
                    highest[tank] = tank.content, network.time
        for tank in tanks:
            low, low_time = lowest[tank]
            high, high_time = highest[tank]
            self._print(f"tank {tank.name}: {tank.content},"
                        f" lowest {low} at {format_time(low_time)},"
                        f" highest {high} at {format_time(high_time)}")
        for village in villages:
            missing = village.missing - missing_before[village]
            self._print(f"village {village.name}: {missing} missing")

    def _reserve(self, name, time):
        size = self._find_tank(name).size
        self._check_future(time)
        for tenths in range(11):
            content = tenths * size // 10
            if self._is_enough(name, content, time):
                self._print(f"{name} needs {content}")
                return
        self._print(f"{name} cannot do it")

    def _is_enough(self, name, content, time):
        """Would no village be short until then with this content now?"""
        network = self._network.copy()
        network.tanks[name].content = content
        villages = network.villages.values()
        if not villages:
            return True
        while network.time < time:
            network.pass_minute()
            if any(village.is_short for village in villages):
                return False
        return True

    def _way(self, name):
        village = self._find(self._network.villages, "village", name)
        names = self._network.way_to(village)
        self._print(" > ".join(names) if names else f"no way to {name}")


def main():
    session = Session()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            session.execute(line)
        except CommandError as error:
            session.output.append(f"line {number}: {error}")
    if session.output:
        print("\n".join(session.output))


if __name__ == "__main__":
    main()
