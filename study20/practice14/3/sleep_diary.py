"""Analyse a sleep diary.

One night per line:

    DATE BEDTIME LIGHTS_OUT_DELAY WAKE_TIME [awake=MIN] [nap=MIN] [caffeine=HH:MM]
         [alcohol=UNITS] [quality=1-5] [tag,tag]

DATE is the evening the night began (YYYY-MM-DD), times are 24-hour HH:MM and
LIGHTS_OUT_DELAY is the minutes taken to fall asleep.  A line "target H:MM"
sets the nightly sleep goal.  '#' starts a comment.
"""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import fmean, median, pstdev

DAY_MINUTES = 24 * 60
DEFAULT_TARGET = 8 * 60
CLOCK = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")
MIN_GROUP = 3
LATE_CAFFEINE = 14 * 60


@dataclass(frozen=True)
class Night:
    day: date
    bedtime: int        # minutes after midnight
    latency: int
    wake: int
    awake: int = 0
    nap: int = 0
    caffeine: int | None = None
    alcohol: float = 0.0
    quality: int | None = None
    tags: frozenset[str] = frozenset()

    @property
    def in_bed(self) -> int:
        return (self.wake - self.bedtime) % DAY_MINUTES

    @property
    def asleep(self) -> int:
        return self.in_bed - self.latency - self.awake

    @property
    def efficiency(self) -> float:
        return self.asleep / self.in_bed

    @property
    def midpoint(self) -> float:
        """Clock time halfway between falling asleep and waking."""
        onset = self.bedtime + self.latency
        return (onset + (self.in_bed - self.latency) / 2) % DAY_MINUTES

    @property
    def free_day(self) -> bool:
        """Friday and Saturday nights usually have no alarm the next morning."""
        return self.day.weekday() in (4, 5)


def parse_clock(text: str) -> int:
    match = CLOCK.fullmatch(text)
    if not match:
        raise ValueError(f"bad time {text!r}")
    return int(match[1]) * 60 + int(match[2])


def parse_minutes(text: str, what: str) -> int:
    if not text.isdecimal() or int(text) >= DAY_MINUTES:
        raise ValueError(f"bad {what} {text!r}")
    return int(text)


def parse_quality(text: str) -> int:
    if text not in ("1", "2", "3", "4", "5"):
        raise ValueError(f"quality must be 1-5, not {text!r}")
    return int(text)


def parse_alcohol(text: str) -> float:
    try:
        units = float(text)
    except ValueError:
        raise ValueError(f"bad alcohol {text!r}") from None
    if not 0 <= units <= 50:
        raise ValueError(f"implausible alcohol {text!r}")
    return units


FIELD_PARSERS: dict[str, Callable[[str], int | float]] = {
    "awake": lambda text: parse_minutes(text, "awake"),
    "nap": lambda text: parse_minutes(text, "nap"),
    "caffeine": parse_clock,
    "alcohol": parse_alcohol,
    "quality": parse_quality,
}


def parse_night(words: Sequence[str]) -> Night:
    if len(words) < 4:
        raise ValueError("expected DATE BEDTIME DELAY WAKE")
    try:
        day = date.fromisoformat(words[0])
    except ValueError:
        raise ValueError(f"bad date {words[0]!r}") from None
    fields: dict[str, object] = {}
    tags: set[str] = set()
    for word in words[4:]:
        key, equals, value = word.partition("=")
        if not equals:
            tags.update(t.lower() for t in word.split(",") if t)
        elif key not in FIELD_PARSERS:
            raise ValueError(f"unknown field {key!r}")
        elif key in fields:
            raise ValueError(f"field {key!r} given twice")
        else:
            fields[key] = FIELD_PARSERS[key](value)
    night = Night(
        day, parse_clock(words[1]), parse_minutes(words[2], "delay"),
        parse_clock(words[3]), tags=frozenset(tags), **fields,
    )
    if night.asleep <= 0:
        raise ValueError("no sleep left after delay and waking time")
    return night


def read_diary(text: str) -> tuple[list[Night], int, list[str]]:
    nights: dict[date, Night] = {}
    target = DEFAULT_TARGET
    problems = []
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            if words[0] == "target":
                if len(words) != 2:
                    raise ValueError("target needs one H:MM value")
                target = parse_clock(words[1])
            else:
                night = parse_night(words)
                if night.day in nights:
                    raise ValueError(f"second entry for {night.day}")
                nights[night.day] = night
        except ValueError as error:
            problems.append(f"line {number}: {error}")
    return [nights[d] for d in sorted(nights)], target, problems


def hours(minutes: float) -> str:
    sign = "-" if minutes < 0 else ""
    whole, rest = divmod(round(abs(minutes)), 60)
    return f"{sign}{whole}h{rest:02}"


def clock(minutes: float) -> str:
    hour, minute = divmod(round(minutes) % DAY_MINUTES, 60)
    return f"{hour:02}:{minute:02}"


def circular_mean(times: Sequence[float]) -> float:
    """Average clock times so that 23:50 and 00:10 average to midnight."""
    angles = [t / DAY_MINUTES * math.tau for t in times]
    mean = math.atan2(sum(map(math.sin, angles)), sum(map(math.cos, angles)))
    return (mean / math.tau * DAY_MINUTES) % DAY_MINUTES


def offset(time: float, reference: float) -> float:
    """Signed distance from reference to time, the short way round the clock."""
    half = DAY_MINUTES / 2
    return (time - reference + half) % DAY_MINUTES - half


def correlation(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) < MIN_GROUP or pstdev(xs) == 0 or pstdev(ys) == 0:
        return None
    mx, my = fmean(xs), fmean(ys)
    covariance = fmean((x - mx) * (y - my) for x, y in zip(xs, ys))
    return covariance / (pstdev(xs) * pstdev(ys))


def nightly_log(nights: list[Night], target: int) -> list[str]:
    lines = ["date        day  bed    up     asleep  eff   debt"]
    debt = 0
    previous: date | None = None
    for night in nights:
        if previous and night.day - previous > timedelta(days=1):
            lines.append(f"  ... {(night.day - previous).days - 1} night(s) missing")
        previous = night.day
        # Naps repay debt; surplus sleep cannot be banked beyond zero.
        debt = max(0, debt + target - night.asleep - night.nap)
        lines.append(
            f"{night.day}  {night.day:%a}  {clock(night.bedtime)}  {clock(night.wake)}  "
            f"{hours(night.asleep):>6}  {night.efficiency:4.0%}  {hours(debt):>5}")
    return lines


def overview(nights: list[Night], target: int) -> list[str]:
    asleep = [n.asleep for n in nights]
    mid = circular_mean([n.midpoint for n in nights])
    spread = math.sqrt(fmean(offset(n.midpoint, mid) ** 2 for n in nights))
    reached = sum(a >= target for a in asleep)
    lines = [
        f"nights: {len(nights)}, target {hours(target)}, reached on {reached}",
        f"sleep: mean {hours(fmean(asleep))}, median {hours(median(asleep))}, "
        f"range {hours(min(asleep))} to {hours(max(asleep))}",
        f"efficiency: {fmean(n.efficiency for n in nights):.1%}",
        f"mid-sleep: {clock(mid)}, variation {hours(spread)}",
    ]
    free = [n.midpoint for n in nights if n.free_day]
    work = [n.midpoint for n in nights if not n.free_day]
    if free and work:
        jetlag = offset(circular_mean(free), circular_mean(work))
        lines.append(f"social jet lag: {hours(jetlag)}")
    return lines


FACTORS: tuple[tuple[str, Callable[[Night], bool]], ...] = (
    ("late caffeine", lambda n: n.caffeine is not None and n.caffeine >= LATE_CAFFEINE),
    ("alcohol", lambda n: n.alcohol > 0),
    ("napped", lambda n: n.nap > 0),
    ("free-day night", lambda n: n.free_day),
)


def factor_effects(nights: list[Night]) -> list[str]:
    """Compare nights with and without each factor or tag."""
    factors = list(FACTORS)
    for tag in sorted(set().union(*(n.tags for n in nights))):
        factors.append((f"#{tag}", lambda n, tag=tag: tag in n.tags))
    lines = []
    for label, applies in factors:
        with_it = [n for n in nights if applies(n)]
        without = [n for n in nights if not applies(n)]
        if min(len(with_it), len(without)) < MIN_GROUP:
            lines.append(f"{label:<16} too few nights to compare ({len(with_it)} vs {len(without)})")
            continue
        sleep = fmean(n.asleep for n in with_it) - fmean(n.asleep for n in without)
        delay = fmean(n.latency for n in with_it) - fmean(n.latency for n in without)
        lines.append(
            f"{label:<16} sleep {'+' if sleep >= 0 else ''}{hours(sleep)}, "
            f"falling asleep {delay:+.0f} min (n={len(with_it)})")
    return lines


def quality_links(nights: list[Night]) -> list[str]:
    rated = [n for n in nights if n.quality is not None]
    measures = (
        ("time asleep", lambda n: n.asleep),
        ("efficiency", lambda n: n.efficiency),
        ("delay", lambda n: n.latency),
        ("alcohol", lambda n: n.alcohol),
    )
    lines = [f"rated nights: {len(rated)}"]
    for label, measure in measures:
        r = correlation([measure(n) for n in rated], [n.quality for n in rated])
        lines.append(f"  {label:<12} {'n/a' if r is None else format(r, '+.2f')}")
    return lines


def advice(nights: list[Night], target: int) -> list[str]:
    recent = nights[-7:]
    tips = []
    if fmean(n.asleep for n in recent) < target - 45:
        tips.append("Recent nights are well short of target; try an earlier bedtime.")
    if fmean(n.efficiency for n in recent) < 0.85:
        tips.append("Efficiency is below 85%; spend less time awake in bed.")
    bed = circular_mean([n.bedtime for n in recent])
    if max(abs(offset(n.bedtime, bed)) for n in recent) > 90:
        tips.append(f"Bedtimes vary a lot; aim for around {clock(bed)}.")
    return tips or ["Nothing stands out in the last seven entries."]


def main() -> None:
    nights, target, problems = read_diary(sys.stdin.read())
    for problem in problems:
        print(f"skipped {problem}")
    if not nights:
        print("no usable nights")
        return
    sections = (
        ("Log", nightly_log(nights, target)),
        ("Overview", overview(nights, target)),
        ("Factors", factor_effects(nights)),
        ("What goes with a good rating", quality_links(nights)),
        ("Suggestions", advice(nights, target)),
    )
    for title, lines in sections:
        print(f"\n== {title} ==")
        print("\n".join(lines))


if __name__ == "__main__":
    main()
