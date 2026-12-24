"""Theatre lighting cue simulator.

Models a small tracking desk: a cue records only the channels which change,
and every other channel keeps the level it had.

    channel 1 Warm wash left        declares a channel
    group front = 1-4 7             a name for several channels
    dimmer A 2400 = 1 2             rated watts and the channels plugged in
    lamp 1 650                      watts of the lamp on a channel
    cue 5 up 3 down 6 House lights fade
      front @ 80                    levels in percent, or 'full' and 'out'
      all @ out
    cue 6 up 2 follow 4 ...         starts by itself 4 s after cue 5 started
    go 10                           starts the next cue 10 s into the show
    go 45.5 cue 5                   starts a chosen cue
    look 12                         asks for the levels 12 s into the show

Fades are straight lines, so load can only peak where a fade starts or ends.
"""

import math
import re
import sys
from dataclasses import dataclass, field

DEFAULT_LAMP = 1000     # watts
METER_WIDTH = 20


class CueError(Exception):
    pass


@dataclass
class Cue:
    number: float
    label: str = ""
    up: float = 0.0
    down: float = 0.0
    follow: float | None = None
    levels: dict[int, int] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return f"cue {self.number:g}" + (f" ({self.label})" if self.label else "")


@dataclass(frozen=True)
class Fade:
    """One channel moving from one level to another."""

    start: float
    end: float
    origin: float
    target: float

    def level(self, time: float) -> float:
        if time >= self.end:
            return self.target
        if time <= self.start:
            return self.origin
        progress = (time - self.start) / (self.end - self.start)
        return self.origin + progress * (self.target - self.origin)


@dataclass
class Dimmer:
    name: str
    rating: float
    channels: list[int]


# ----------------------------------------------------------------- the rig

@dataclass
class Show:
    channels: dict[int, str] = field(default_factory=dict)
    lamps: dict[int, float] = field(default_factory=dict)
    groups: dict[str, list[int]] = field(default_factory=dict)
    dimmers: list[Dimmer] = field(default_factory=list)
    cues: dict[float, Cue] = field(default_factory=dict)
    presses: list[tuple[float, float | None]] = field(default_factory=list)
    looks: list[float] = field(default_factory=list)

    def select(self, text: str) -> list[int]:
        """Channels named by numbers, ranges, groups or 'all'."""
        chosen: dict[int, None] = {}
        for word in text.split():
            if word == "all":
                numbers = list(self.channels)
            elif word in self.groups:
                numbers = self.groups[word]
            elif match := re.fullmatch(r"(\d+)(?:-(\d+))?", word):
                first = int(match[1])
                last = int(match[2] or first)
                if last < first:
                    raise CueError(f"range {word} is backwards")
                numbers = list(range(first, last + 1))
            else:
                raise CueError(f"no group called '{word}'")
            for number in numbers:
                if number not in self.channels:
                    raise CueError(f"no channel {number}")
                chosen[number] = None
        if not chosen:
            raise CueError("no channels are given")
        return list(chosen)

    def tracked(self) -> dict[float, dict[int, int]]:
        """Full state of the stage in each cue when all are run in order."""
        state = dict.fromkeys(self.channels, 0)
        states = {}
        for number in sorted(self.cues):
            state = state | self.cues[number].levels
            states[number] = state
        return states


class Playback:
    """The history of every channel while the cues are run."""

    def __init__(self, show: Show) -> None:
        self.show = show
        self.fades: dict[int, list[Fade]] = {number: [] for number in show.channels}
        self.order = sorted(show.cues)
        self.states = show.tracked()
        self.position = -1      # index of the latest cue in the order
        self.log: list[str] = []

    def level(self, channel: int, time: float) -> float:
        for fade in reversed(self.fades[channel]):
            if fade.start <= time:
                return fade.level(time)
        return 0.0

    def run(self) -> None:
        presses = sorted(self.show.presses, key=lambda press: press[0])
        for index, (time, wanted) in enumerate(presses):
            if wanted is not None:
                if wanted not in self.show.cues:
                    self.log.append(f"{time:7.1f}  no cue {wanted:g} to go to")
                    continue
                self.position = self.order.index(wanted)
            elif self.position + 1 < len(self.order):
                self.position += 1
            else:
                self.log.append(f"{time:7.1f}  no cues are left")
                continue
            until = presses[index + 1][0] if index + 1 < len(presses) else float("inf")
            self.start_with_followers(time, until, jumped=wanted is not None)

    def start_with_followers(self, time: float, until: float, jumped: bool) -> None:
        """Start the current cue, and those following it before the next press."""
        self.start(time, jumped, "go")
        while self.position + 1 < len(self.order):
            follow = self.show.cues[self.order[self.position + 1]].follow
            if follow is None:
                return
            if time + follow >= until:
                self.log.append(f"{until:7.1f}  the go came before the follow-on")
                return
            time += follow
            self.position += 1
            self.start(time, False, "follow-on")

    def start(self, time: float, jumped: bool, reason: str) -> None:
        cue = self.show.cues[self.order[self.position]]
        # Jumping must give the look of the cue as if run in order, so all
        # channels are sent there and not only the recorded ones.
        targets = self.states[cue.number] if jumped else cue.levels
        moving = 0
        for channel, target in targets.items():
            origin = self.level(channel, time)
            latest = self.fades[channel][-1].target if self.fades[channel] else 0
            if origin == target == latest:
                continue
            duration = cue.up if target > origin else cue.down
            self.fades[channel].append(Fade(time, time + duration, origin, target))
            moving += 1
        self.log.append(f"{time:7.1f}  {cue.title}, {reason}, {moving} channels move")

    def moments(self) -> list[float]:
        """All times at which the load may peak: fades starting or ending."""
        times = {0.0}
        for fades in self.fades.values():
            for fade in fades:
                times |= {fade.start, fade.end}
                if fade.start == fade.end:
                    # A snap hides the load reached just before it.
                    times.add(math.nextafter(fade.start, 0.0))
        return sorted(times)

    def load(self, channels: list[int], time: float) -> float:
        lamps = self.show.lamps
        return sum(self.level(channel, time) / 100 * lamps.get(channel, DEFAULT_LAMP)
                   for channel in channels)


# ------------------------------------------------------------------ parsing

def parse_seconds(text: str) -> float:
    if not re.fullmatch(r"\d+(\.\d+)?", text):
        raise CueError(f"'{text}' is not a time in seconds")
    return float(text)


def parse_cue(text: str) -> Cue:
    words = text.split()
    if not words or not re.fullmatch(r"\d+(\.\d+)?", words[0]):
        raise CueError("a cue needs a number")
    cue = Cue(float(words[0]))
    index = 1
    while index < len(words) and words[index] in ("up", "down", "follow"):
        if index + 1 == len(words):
            raise CueError(f"'{words[index]}' needs a time")
        setattr(cue, words[index], parse_seconds(words[index + 1]))
        index += 2
    cue.label = " ".join(words[index:])
    return cue


def parse_level(text: str) -> int:
    named = {"full": 100, "out": 0}
    if text in named:
        return named[text]
    if not text.isdigit() or int(text) > 100:
        raise CueError(f"'{text}' is not a level from 0 to 100")
    return int(text)


def split_equals(text: str) -> tuple[list[str], str]:
    left, equals, right = text.partition("=")
    if not equals:
        raise CueError("'=' is missing")
    return left.split(), right


class ShowReader:
    def __init__(self) -> None:
        self.show = Show()
        self.cue: Cue | None = None     # receives the lines of levels

    def read(self, line: str) -> None:
        if "@" in line:
            self.read_levels(line)
            return
        self.cue = None
        keyword, _, rest = line.strip().partition(" ")
        reader = getattr(self, f"read_{keyword}", None)
        if keyword not in ("channel", "group", "dimmer", "lamp", "cue", "go", "look"):
            raise CueError(f"unknown word '{keyword}'")
        reader(rest.strip())

    def read_levels(self, line: str) -> None:
        if self.cue is None:
            raise CueError("levels outside a cue")
        channels, _, level = line.partition("@")
        value = parse_level(level.strip())
        for channel in self.show.select(channels):
            self.cue.levels[channel] = value

    def read_channel(self, text: str) -> None:
        number, _, name = text.partition(" ")
        if not number.isdigit():
            raise CueError("a channel needs a number")
        if int(number) in self.show.channels:
            raise CueError(f"channel {number} is already declared")
        self.show.channels[int(number)] = name or "unnamed"

    def read_group(self, text: str) -> None:
        names, channels = split_equals(text)
        if len(names) != 1 or names[0] == "all" or names[0][0].isdigit():
            raise CueError("a group needs a name of one word, not 'all' or a number")
        self.show.groups[names[0]] = self.show.select(channels)

    def read_dimmer(self, text: str) -> None:
        words, channels = split_equals(text)
        if len(words) != 2 or not words[1].isdigit():
            raise CueError("write 'dimmer NAME WATTS = CHANNELS'")
        plugged = self.show.select(channels)
        for dimmer in self.show.dimmers:
            if shared := set(plugged) & set(dimmer.channels):
                raise CueError(f"channel {min(shared)} is already on dimmer {dimmer.name}")
        self.show.dimmers.append(Dimmer(words[0], float(words[1]), plugged))

    def read_lamp(self, text: str) -> None:
        channels, _, watts = text.rpartition(" ")
        if not watts.isdigit():
            raise CueError("write 'lamp CHANNELS WATTS'")
        self.show.lamps |= dict.fromkeys(self.show.select(channels), float(watts))

    def read_cue(self, text: str) -> None:
        cue = parse_cue(text)
        if cue.number in self.show.cues:
            raise CueError(f"cue {cue.number:g} is already recorded")
        self.show.cues[cue.number] = self.cue = cue

    def read_go(self, text: str) -> None:
        match text.split():
            case [time]:
                self.show.presses.append((parse_seconds(time), None))
            case [time, "cue", number]:
                self.show.presses.append((parse_seconds(time), parse_seconds(number)))
            case _:
                raise CueError("write 'go SECONDS' or 'go SECONDS cue NUMBER'")

    def read_look(self, text: str) -> None:
        self.show.looks.append(parse_seconds(text))


# ---------------------------------------------------------------- reporting

def print_cue_sheet(show: Show) -> None:
    print("cue sheet (* recorded, otherwise tracked)")
    print(" " * 12 + "".join(f"{number:>5}" for number in show.channels))
    for number, state in show.tracked().items():
        cue = show.cues[number]
        cells = (f"{level or '-'}{'*' if channel in cue.levels else ' '}"
                 for channel, level in state.items())
        print(f"  {number:<6g}    " + "".join(f"{cell:>5}" for cell in cells)
              + f"   {cue.label}".rstrip())
    print()


def print_look(playback: Playback, time: float) -> None:
    lit = [(channel, name, playback.level(channel, time))
           for channel, name in playback.show.channels.items()]
    lit = [entry for entry in lit if entry[2] > 0]
    print(f"at {time:g} s" + ("" if lit else ": blackout"))
    for channel, name, level in lit:
        meter = "=" * round(level / 100 * METER_WIDTH)
        print(f"  {channel:>3} {name:<18} {level:5.1f}% {meter}")


def print_loads(playback: Playback) -> None:
    moments = playback.moments()
    show = playback.show
    print("peak loads")
    for dimmer in show.dimmers:
        loads = [(playback.load(dimmer.channels, time), -time) for time in moments]
        watts, negative_time = max(loads)
        warning = "  OVERLOAD" if watts > dimmer.rating else ""
        print(f"  dimmer {dimmer.name:<4} {watts:6.0f} W of {dimmer.rating:.0f} W "
              f"at {abs(negative_time):g} s{warning}")
    plugged = {channel for dimmer in show.dimmers for channel in dimmer.channels}
    if loose := [str(channel) for channel in show.channels if channel not in plugged]:
        print(f"  on no dimmer: {' '.join(loose)}")
    total = max(playback.load(list(show.channels), time) for time in moments)
    print(f"  whole rig {total:.0f} W")


def main() -> None:
    reader = ShowReader()
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.partition("#")[0]
        if not line.strip():
            continue
        try:
            reader.read(line)
        except CueError as error:
            print(f"line {number}: {error}")
    show = reader.show
    if not show.channels:
        print("there are no channels")
        return

    print_cue_sheet(show)
    playback = Playback(show)
    playback.run()
    print("running the show")
    for entry in playback.log:
        print(entry)
    print()
    for time in show.looks:
        print_look(playback, time)
    print()
    print_loads(playback)


if __name__ == "__main__":
    main()
