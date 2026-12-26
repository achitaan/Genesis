"""Simulate the water supply of some villages, minute by minute.

Commands are read from stdin, results are written to stdout.

  Tank, Pipe, Pump, Village, Action, Rule   the parts of the waterworks
  Network       all parts together with the time; `advance` is one minute
  Interpreter   the commands, their errors and their output

Times are minutes since 1:00:00.
"""

import copy
import re
import sys

MINUTES_PER_DAY = 24 * 60
MINUTES_PER_PERIOD = 6 * 60  # a village has one USE for each period of a day
RIVER = "river"
DRAIN = "drain"
MAX_CHART_COLUMNS = 60
GAUGE_WIDTH = 20


class CommandError(Exception):
    """A command cannot be done; the text is the message."""


def format_time(time):
    day, minute = divmod(time, MINUTES_PER_DAY)
    return f"{day + 1}:{minute // 60:02}:{minute % 60:02}"


# ---------------------------------------------------------------- parts


class Tank:
    def __init__(self, name, size, content, now):
        self.name = name
        self.size = size
        self.added_at = now
        self.takers = []  # all pipes, pumps and villages that take from here
        self.incoming = 0  # what flows in during the present minute
        self.put_in = 0
        self.taken = 0
        self.lost = 0
        self.overflowing = False
        self.reset_content(content, now)

    def reset_content(self, content, now):
        """Set the content and begin to watch the lowest and highest anew."""
        self.content = content
        self.previous = content
        self.lowest = self.highest = content
        self.lowest_at = self.highest_at = now

    def give(self):
        """Give water to all takers; the content itself changes in `settle`."""
        content = self.content
        wanted = 0
        for taker in self.takers:
            wanted += taker.demand
        if wanted <= content:
            for taker in self.takers:
                taker.receive(taker.demand)
            self._outgoing = wanted
            return
        shares = [content * taker.demand // wanted for taker in self.takers]
        left_over = content - sum(shares)
        for taker, share in zip(self.takers, shares):
            if left_over and taker.demand:
                share += 1
                left_over -= 1
            taker.receive(share)
        self._outgoing = content

    def settle(self, now):
        """Finish the minute; True if the tank begins to overflow."""
        self.previous = self.content
        content = self.content - self._outgoing + self.incoming
        self.taken += self._outgoing
        self.put_in += self.incoming
        self.incoming = 0
        was_overflowing = self.overflowing
        self.overflowing = content > self.size
        if self.overflowing:
            self.lost += content - self.size
            content = self.size
        self.content = content
        if content < self.lowest:
            self.lowest = content
            self.lowest_at = now
        elif content > self.highest:
            self.highest = content
            self.highest_at = now
        return self.overflowing and not was_overflowing

    def is_beyond(self, side, level):
        return self.content > level if side == "above" else self.content < level


class Link:
    """A pipe or a pump.  The river and the drain are None as end."""

    def __init__(self, name, source, target, rate):
        self.name = name
        self.source = source
        self.target = target
        self.rate = rate
        self.moved = 0
        self.demand = 0  # what it wants to take in every minute

    def receive(self, amount):
        self.moved += amount
        if self.target is not None:
            self.target.incoming += amount


class Pipe(Link):
    def __init__(self, name, source, target, rate):
        super().__init__(name, source, target, rate)
        self.state = "closed"
        self.open()

    def open(self):
        """Like all actions, returns whether this had an effect."""
        if self.state == "open":
            return False
        self.state = "open"
        self.demand = self.rate
        return True

    def close(self):
        if self.state == "closed":
            return False
        self.state = "closed"
        self.demand = 0
        return True


class Pump(Link):
    def __init__(self, name, source, target, rate, warmup):
        super().__init__(name, source, target, rate)
        self.warmup = warmup
        self.minutes = 0
        self.starts = 0
        self._set_state("off")

    def _set_state(self, state, until=None):
        self.state = state
        self.until = until  # the time at which the state ends by itself
        self.demand = self.rate if state == "running" else 0

    def start(self, now):
        if self.state != "off":
            return False
        self.starts += 1
        if self.warmup:
            self._set_state("warming", now + self.warmup)
        else:
            self._set_state("running")
        return True

    def stop(self):
        if self.state not in ("warming", "running"):
            return False
        self._set_state("off")
        return True

    def fail(self, until):
        self._set_state("broken", until)

    def end_state(self):
        """The time `until` is reached; returns what happens to the pump."""
        if self.state == "warming":
            self._set_state("running")
            return "running"
        self._set_state("off")
        return "repaired"


class Village:
    def __init__(self, name, tank, uses, now):
        self.name = name
        self.tank = tank
        self.uses = uses
        self.received = 0
        self.missing = 0
        self.short_minutes = 0
        self.is_short = False
        self.was_short = False
        self.update_demand(now)

    def update_demand(self, now):
        self.demand = self.uses[now // MINUTES_PER_PERIOD % len(self.uses)]

    def receive(self, amount):
        self.was_short = self.is_short
        self.is_short = amount < self.demand
        self.received += amount
        if self.is_short:
            self.missing += self.demand - amount
            self.short_minutes += 1


class Action:
    """One of the words open, close, start and stop for a pipe or pump."""

    PIPE_WORDS = ("open", "close")
    WORDS = PIPE_WORDS + ("start", "stop")

    def __init__(self, word, link):
        self.word = word
        self.link = link

    def __str__(self):
        return f"{self.word} {self.link.name}"

    def perform(self, now):
        """Returns whether it had an effect."""
        if self.word == "open":
            return self.link.open()
        if self.word == "close":
            return self.link.close()
        if self.word == "start":
            return self.link.start(now)
        return self.link.stop()


class Rule:
    def __init__(self, name, tank, side, level, action):
        self.name = name
        self.tank = tank
        self.side = side
        self.level = level
        self.action = action
        self.was_true = False

    def __str__(self):
        return (f"{self.name}: if {self.tank.name} {self.side} {self.level} "
                f"then {self.action}")

    def becomes_true(self):
        """Look at the rule; True if its action must be done now."""
        was_true = self.was_true
        self.was_true = self.tank.is_beyond(self.side, self.level)
        return self.was_true and not was_true


# -------------------------------------------------------------- network


def _ignore(_message):
    pass


class Network:
    def __init__(self):
        self.now = 0
        self.tanks = {}
        self.links = {}  # pipes and pumps together, in order
        self.villages = {}
        self.rules = {}
        self.plans = {}  # time -> actions, in the order in which they came
        self._river_links = []

    @property
    def pipes(self):
        return [link for link in self.links.values() if isinstance(link, Pipe)]

    @property
    def pumps(self):
        return [link for link in self.links.values() if isinstance(link, Pump)]

    def has_name(self, name):
        return name in (RIVER, DRAIN) or any(
            name in parts for parts in
            (self.tanks, self.links, self.villages, self.rules))

    def add_tank(self, name, size, content):
        self.tanks[name] = Tank(name, size, content, self.now)

    def add_link(self, link):
        self.links[link.name] = link
        if link.source is None:
            self._river_links.append(link)
        else:
            link.source.takers.append(link)

    def add_village(self, name, tank, uses):
        village = Village(name, tank, uses, self.now)
        self.villages[name] = village
        tank.takers.append(village)

    def plan(self, time, action):
        self.plans.setdefault(time, []).append(action)

    def advance(self, log=_ignore):
        """Let one minute pass; `log` gets every message, without the time."""
        self.now += 1
        self._end_pump_states(log)
        for action in self.plans.pop(self.now, ()):
            effect = action.perform(self.now)
            log(f"plan: {action}{_effect_note(effect)}")
        self._flow(log)
        for rule in self.rules.values():
            if rule.becomes_true():
                effect = rule.action.perform(self.now)
                log(f"rule {rule.name}: {rule.action}{_effect_note(effect)}")

    def _end_pump_states(self, log):
        for link in self.links.values():
            if isinstance(link, Pump) and link.until == self.now:
                log(f"pump {link.name} is {link.end_state()}")

    def _flow(self, log):
        villages = self.villages.values()
        if self.now % MINUTES_PER_PERIOD == 0:
            for village in villages:
                village.update_demand(self.now)
        for link in self.links.values():
            if link.demand and isinstance(link, Pump):
                link.minutes += 1
        for link in self._river_links:
            link.receive(link.demand)
        for tank in self.tanks.values():
            tank.give()
        for tank in self.tanks.values():
            if tank.settle(self.now):
                log(f"tank {tank.name} overflows")
        for village in villages:
            if village.is_short != village.was_short:
                state = "is short" if village.is_short else "has enough"
                log(f"village {village.name} {state}")

    def forecast(self, end):
        """A copy of the network at the time `end`.

        Its tanks know the lowest and highest content from now on.
        """
        future = copy.deepcopy(self)
        for tank in future.tanks.values():
            tank.reset_content(tank.content, future.now)
        while future.now < end:
            future.advance()
        return future

    def is_enough(self, tank_name, content, end):
        """Would no village be short up to `end` with this content now?"""
        future = copy.deepcopy(self)
        future.tanks[tank_name].reset_content(content, future.now)
        villages = list(future.villages.values())
        while future.now < end:
            future.advance()
            for village in villages:
                if village.is_short:
                    return False
        return True

    def way_to(self, village):
        """The links from the river to the tank of the village, or None."""
        links = list(self.links.values())
        distances = {village.tank: 0}  # number of links to the tank
        queue = [village.tank]
        for tank in queue:  # the queue grows meanwhile
            for link in links:
                if link.target is tank and link.source not in distances:
                    distances[link.source] = distances[tank] + 1
                    if link.source is not None:
                        queue.append(link.source)
        if None not in distances:
            return None
        way = []
        place = None
        while place is not village.tank:
            link = next(link for link in links
                        if link.source is place and link.target is not None
                        and distances.get(link.target) == distances[place] - 1)
            way.append(link)
            place = link.target
        return way


def _effect_note(effect):
    return "" if effect else " (no effect)"


# --------------------------------------------------------------- fields

NAME = re.compile(r"[a-z][a-z0-9]{0,11}")
NUMBER = re.compile(r"[0-9]+")
TIME = re.compile(r"([0-9]+):([01][0-9]|2[0-3]):([0-5][0-9])")


# A form is a function that returns the value of a field, or None if it is bad.

def name_form(text):
    return text if NAME.fullmatch(text) else None


def number_form(low, high):
    def parse(text):
        if NUMBER.fullmatch(text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def word_form(*words):
    return lambda text: text if text in words else None


def time_form(text):
    found = TIME.fullmatch(text)
    if found is None:
        return None
    day, hour, minute = map(int, found.groups())
    if not 1 <= day <= 99:
        return None
    return (day - 1) * MINUTES_PER_DAY + hour * 60 + minute


# ------------------------------------------------------------- commands


class Interpreter:
    def __init__(self):
        self._output = []
        self._begin()
        name = name_form
        time = time_form
        side = word_form("above", "below")
        level = number_form(0, 1_000_000)
        rate = number_form(1, 10_000)
        use = number_form(0, 10_000)
        action = word_form(*Action.WORDS)
        self._commands = {
            "new": (self._begin,),
            "tank": (self._tank, name, number_form(1, 1_000_000), level),
            "pipe": (self._pipe, name, name, name, rate),
            "pump": (self._pump, name, name, name, rate, number_form(0, 60)),
            "village": (self._village, name, name, use, use, use, use),
            "rule": (self._rule, name, word_form("if"), name, side, level,
                     word_form("then"), action, name),
            "drop": (self._drop, name),
            "at": (self._at, time, action, name),
            "open": (self._open, name),
            "close": (self._close, name),
            "start": (self._start, name),
            "stop": (self._stop, name),
            "fail": (self._fail, name, time),
            "log": (self._log, word_form("on", "off")),
            "run": (self._run, time),
            "until": (self._until, name, side, level, time),
            "show": (self._show,),
            "plans": (self._plans,),
            "chart": (self._chart, name, number_form(1, MINUTES_PER_DAY)),
            "report": (self._report,),
            "forecast": (self._forecast, time),
            "reserve": (self._reserve, name, time),
            "way": (self._way, name),
        }

    def _begin(self):
        self._network = Network()
        self._histories = {}  # tank name -> contents since it was added
        self._log_is_on = False

    def run(self, text):
        for number, line in enumerate(text.split("\n"), 1):
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                self._execute(words[0], words[1:])
            except CommandError as error:
                self._print(f"line {number}: {error}")
        return self._output

    def _execute(self, word, fields):
        if word not in self._commands:
            raise CommandError(f"unknown command {word}")
        command, *forms = self._commands[word]
        if len(fields) != len(forms):
            raise CommandError("wrong number of fields")
        values = []
        for field, form in zip(fields, forms):
            value = form(field)
            if value is None:
                raise CommandError(f"bad field {field}")
            values.append(value)
        if word == "tank" and values[2] > values[1]:
            # the only field whose range depends on another one
            raise CommandError(f"bad field {fields[2]}")
        command(*values)

    def _print(self, text):
        self._output.append(text)

    def _print_time(self):
        self._print(f"time {format_time(self._network.now)}")

    # Checks and look-ups, with their errors

    def _check_new_name(self, name):
        if self._network.has_name(name):
            raise CommandError(f"{name} is there already")

    def _check_later(self, time):
        if time <= self._network.now:
            raise CommandError(f"time {format_time(time)} is over")

    @staticmethod
    def _check_level(tank, level):
        if level > tank.size:
            raise CommandError(f"tank {tank.name} holds only {tank.size}")

    def _find_tank(self, name):
        if name not in self._network.tanks:
            raise CommandError(f"no tank {name}")
        return self._network.tanks[name]

    def _find_pipe(self, name):
        link = self._network.links.get(name)
        if not isinstance(link, Pipe):
            raise CommandError(f"no pipe {name}")
        return link

    def _find_pump(self, name):
        link = self._network.links.get(name)
        if not isinstance(link, Pump):
            raise CommandError(f"no pump {name}")
        return link

    def _find_action(self, word, name):
        find = self._find_pipe if word in Action.PIPE_WORDS else self._find_pump
        return Action(word, find(name))

    def _find_ends(self, source_name, target_name):
        source = None if source_name == RIVER else self._find_tank(source_name)
        target = None if target_name == DRAIN else self._find_tank(target_name)
        if source is not None and source is target:
            raise CommandError("FROM and TO are the same")
        return source, target

    # Commands that build the network

    def _tank(self, name, size, content):
        self._check_new_name(name)
        self._network.add_tank(name, size, content)
        self._histories[name] = [content]

    def _pipe(self, name, source, target, rate):
        self._check_new_name(name)
        ends = self._find_ends(source, target)
        self._network.add_link(Pipe(name, *ends, rate))

    def _pump(self, name, source, target, rate, warmup):
        self._check_new_name(name)
        ends = self._find_ends(source, target)
        self._network.add_link(Pump(name, *ends, rate, warmup))

    def _village(self, name, tank_name, *uses):
        self._check_new_name(name)
        self._network.add_village(name, self._find_tank(tank_name), uses)

    def _rule(self, name, _if, tank_name, side, level, _then, word, link_name):
        self._check_new_name(name)
        tank = self._find_tank(tank_name)
        self._check_level(tank, level)
        action = self._find_action(word, link_name)
        self._network.rules[name] = Rule(name, tank, side, level, action)

    def _drop(self, name):
        if name not in self._network.rules:
            raise CommandError(f"no rule {name}")
        del self._network.rules[name]

    # Commands that change pipes and pumps

    def _at(self, time, word, name):
        self._check_later(time)
        self._network.plan(time, self._find_action(word, name))

    def _open(self, name):
        if not self._find_pipe(name).open():
            raise CommandError(f"pipe {name} is open")

    def _close(self, name):
        if not self._find_pipe(name).close():
            raise CommandError(f"pipe {name} is closed")

    def _start(self, name):
        pump = self._find_pump(name)
        if not pump.start(self._network.now):
            raise CommandError(f"pump {name} is {pump.state}")

    def _stop(self, name):
        pump = self._find_pump(name)
        if not pump.stop():
            raise CommandError(f"pump {name} is {pump.state}")

    def _fail(self, name, time):
        pump = self._find_pump(name)
        if pump.state == "broken":
            raise CommandError(f"pump {name} is broken")
        self._check_later(time)
        pump.fail(time)

    # Commands that let time go on

    def _log(self, word):
        self._log_is_on = word == "on"

    def _write_log(self, message):
        self._print(f"{format_time(self._network.now)} {message}")

    def _advance(self):
        if self._log_is_on:
            self._network.advance(self._write_log)
        else:
            self._network.advance()
        for name, tank in self._network.tanks.items():
            self._histories[name].append(tank.content)

    def _run(self, time):
        self._check_later(time)
        while self._network.now < time:
            self._advance()

    def _until(self, name, side, level, time):
        tank = self._find_tank(name)
        self._check_level(tank, level)
        self._check_later(time)
        while self._network.now < time:
            self._advance()
            if tank.is_beyond(side, level):
                now = format_time(self._network.now)
                self._print(f"{name} is {side} {level} at {now}")
                return
        self._print(f"{name} is not {side} {level} until {format_time(time)}")

    # Commands that show something

    def _show(self):
        network = self._network
        self._print_time()
        width = max(map(len, network.tanks), default=0)
        for tank in network.tanks.values():
            gauge = "#" * (tank.content * GAUGE_WIDTH // tank.size)
            change = tank.content - tank.previous
            self._print(f"{tank.name:<{width}} [{gauge:.<{GAUGE_WIDTH}}] "
                        f"{tank.content}/{tank.size} "
                        f"{f'{change:+}' if change else '='}")
        pumps = network.pumps
        self._print_names("open", [p.name for p in network.pipes
                                   if p.state == "open"])
        self._print_names("running", [p.name for p in pumps
                                      if p.state == "running"])
        for state in ("warming", "broken"):
            self._print_names(state, [
                f"{p.name} until {format_time(p.until)}"
                for p in pumps if p.state == state])

    def _print_names(self, title, names):
        if names:
            self._print(f"{title}: {', '.join(names)}")

    def _plans(self):
        network = self._network
        for rule in network.rules.values():
            self._print(f"rule {rule}{' (true)' if rule.was_true else ''}")
        for time in sorted(network.plans):
            for action in network.plans[time]:
                self._print(f"at {format_time(time)} {action}")
        if not network.rules and not network.plans:
            self._print("no plans")

    def _chart(self, name, step):
        tank = self._find_tank(name)
        contents = self._histories[name][::-step][:MAX_CHART_COLUMNS]
        contents.reverse()
        for percent in range(100, 0, -10):
            bars = "".join(
                "#" if content * 100 > (percent - 10) * tank.size else " "
                for content in contents)
            self._print(f"{percent:3}% |{bars}".rstrip())
        now = self._network.now
        first = now - (len(contents) - 1) * step
        self._print(f"from {format_time(first)} to {format_time(now)}")

    def _report(self):
        network = self._network
        self._print_time()
        for tank in network.tanks.values():
            self._print(f"tank {tank.name}: {tank.content} of {tank.size}, "
                        f"{tank.put_in} in, {tank.taken} out, "
                        f"{tank.lost} lost, lowest {tank.lowest}, "
                        f"highest {tank.highest}")
        for pipe in network.pipes:
            self._print(f"pipe {pipe.name}: {pipe.moved} litres, {pipe.state}")
        for pump in network.pumps:
            self._print(f"pump {pump.name}: {pump.moved} litres, "
                        f"{pump.minutes} minutes, {pump.starts} starts, "
                        f"{pump.state}")
        for village in network.villages.values():
            wanted = village.received + village.missing
            percent = village.received * 100 // wanted if wanted else 100
            self._print(f"village {village.name}: {village.received} litres, "
                        f"{village.missing} missing, "
                        f"{village.short_minutes} minutes short, {percent}%")

    def _forecast(self, time):
        self._check_later(time)
        network = self._network
        if not network.tanks:  # then there are no villages either
            self._print("nothing to tell")
            return
        future = network.forecast(time)
        for tank in future.tanks.values():
            self._print(
                f"tank {tank.name}: {tank.content}, "
                f"lowest {tank.lowest} at {format_time(tank.lowest_at)}, "
                f"highest {tank.highest} at {format_time(tank.highest_at)}")
        for name, village in future.villages.items():
            missing = village.missing - network.villages[name].missing
            self._print(f"village {name}: {missing} missing")

    def _reserve(self, name, time):
        tank = self._find_tank(name)
        self._check_later(time)
        for tenths in range(11):
            content = tenths * tank.size // 10
            if self._network.is_enough(name, content, time):
                self._print(f"{name} needs {content}")
                return
        self._print(f"{name} cannot do it")

    def _way(self, name):
        village = self._network.villages.get(name)
        if village is None:
            raise CommandError(f"no village {name}")
        way = self._network.way_to(village)
        if way is None:
            self._print(f"no way to {name}")
            return
        names = [RIVER]
        for link in way:
            names += [link.name, link.target.name]
        self._print(" > ".join(names + [name]))


def main():
    output = Interpreter().run(sys.stdin.read())
    sys.stdout.write("".join(line + "\n" for line in output))


if __name__ == "__main__":
    main()
