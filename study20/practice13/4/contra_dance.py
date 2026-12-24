"""Check contra dance choreography.

A contra dance has four 16-beat phrases (A1 A2 B1 B2). Each figure moves
dancers among the four places of a minor set:

    places, looking from the top of the set:   0 1
                                               3 2

Input:

    dance TITLE
    formation improper|becket
    FIGURE [argument] [beats]
    end

The checker reports timing per phrase, where everyone ends up, figures
that do not flow well, and whether the dance progresses correctly.
"""
import sys

ROLES = ("L1", "R1", "L2", "R2")  # lark/robin of couple 1 and couple 2
FORMATIONS = {
    # role standing at places 0, 1, 2, 3
    "improper": ("R1", "L1", "R2", "L2"),
    "becket": ("L1", "R2", "L2", "R1"),
}
PHRASES = ("A1", "A2", "B1", "B2")
PHRASE_BEATS = 16


class Figure:
    """One named figure: default length and effect on the four places."""

    def __init__(self, beats, move, hand=None, needs=None, allowed=None):
        self.default_beats = beats
        self.move = move          # function(argument) -> permutation
        self.hand = hand          # function(argument) -> "left"/"right"
        self.needs = needs        # description of a required argument
        self.allowed = allowed or {}

    def permutation(self, argument):
        return self.move(argument)


def identity(_):
    return (0, 1, 2, 3)


def rotation(quarters):
    return tuple((place + quarters) % 4 for place in range(4))


ACROSS = (1, 0, 3, 2)
ALONG = (3, 2, 1, 0)
DIAGONAL = (2, 3, 0, 1)


def circle(argument):
    # Circling left three places is written "circle left3".
    direction, places = argument
    return rotation(-places if direction == "left" else places)


def star(argument):
    direction, places = argument
    return rotation(places if direction == "left" else -places)


def turning(prefix, counts):
    return {f"{prefix}{n}": (prefix, n) for n in counts}


CIRCLE_ARGS = {**turning("left", (1, 2, 3, 4)), **turning("right", (1, 2, 3, 4))}
CHAIN_ARGS = {"across": "across", "along": "along"}

FIGURES = {
    "balance": Figure(4, identity),
    "swing": Figure(8, identity),
    "longlines": Figure(8, identity),
    "do-si-do": Figure(8, identity),
    "circle": Figure(8, circle, needs="leftN or rightN", allowed=CIRCLE_ARGS),
    "star": Figure(8, star, hand=lambda a: a[0],
                   needs="leftN or rightN", allowed=CIRCLE_ARGS),
    "allemande": Figure(8, identity, hand=lambda a: a,
                        needs="left or right",
                        allowed={"left": "left", "right": "right"}),
    "chain": Figure(8, lambda _: DIAGONAL, hand=lambda _: "right",
                    needs="across or along", allowed=CHAIN_ARGS),
    "pass-through": Figure(4, lambda a: ALONG if a == "along" else ACROSS,
                           needs="across or along", allowed=CHAIN_ARGS),
    "right-left-through": Figure(8, lambda _: DIAGONAL),
    "petronella": Figure(8, lambda _: rotation(1)),
    "hey": Figure(16, identity),
    "half-hey": Figure(8, lambda _: ACROSS),
    "slide-left": Figure(4, identity),
}


class Dance:
    def __init__(self, title):
        self.title = title
        self.formation = "improper"
        self.steps = []          # (name, argument, beats)
        self.faults = []

    def add(self, words):
        name, *rest = words
        figure = FIGURES.get(name)
        if figure is None:
            raise ValueError(f"unknown figure '{name}'")
        argument = None
        if figure.needs:
            if not rest or rest[0] not in figure.allowed:
                raise ValueError(f"{name} needs {figure.needs}")
            argument = figure.allowed[rest.pop(0)]
        beats = figure.default_beats
        if rest:
            text = rest.pop(0)
            if not text.isdigit() or int(text) == 0:
                raise ValueError(f"bad beat count '{text}'")
            beats = int(text)
        if rest:
            raise ValueError(f"too many words after {name}")
        self.steps.append((name, argument, beats))


def describe(name, argument):
    if argument is None:
        return name
    if isinstance(argument, tuple):
        return f"{name} {argument[0]} {argument[1]}/4"
    return f"{name} {argument}"


def arrangement(places):
    return f"{places[0]} {places[1]} / {places[3]} {places[2]}"


def apply(places, permutation):
    result = [None] * 4
    for source, target in enumerate(permutation):
        result[target] = places[source]
    return tuple(result)


def progressed(formation):
    """The arrangement a dance must finish in, seen with the new couple.

    In improper dances the figures themselves trade couples between ends
    of the set. In becket the slide moves each couple on to new neighbours,
    so within the new minor set everyone must be back where they started.
    """
    start = FORMATIONS[formation]
    return apply(start, ALONG) if formation == "improper" else start


def timeline(dance):
    """Yield (start_beat, step) and collect phrase-boundary faults."""
    beat = 0
    for step in dance.steps:
        first = beat // PHRASE_BEATS
        last = (beat + step[2] - 1) // PHRASE_BEATS
        if first != last:
            dance.faults.append(f"{step[0]} at beat {beat + 1} "
                                "crosses a phrase boundary")
        yield beat, step
        beat += step[2]


def flow_faults(steps):
    for (name_a, arg_a, _), (name_b, arg_b, _) in zip(steps, steps[1:]):
        hand_a = FIGURES[name_a].hand
        hand_b = FIGURES[name_b].hand
        if hand_a and hand_b and hand_a(arg_a) == hand_b(arg_b):
            yield (f"same hand twice: {describe(name_a, arg_a)} then "
                   f"{describe(name_b, arg_b)}")
        if name_a == name_b == "swing":
            yield "two swings in a row"
        if name_a == name_b == "circle" and arg_a[0] != arg_b[0]:
            yield "circle reverses direction without a break"


def analyse(dance):
    print(f"== {dance.title} ({dance.formation}) ==")
    places = FORMATIONS[dance.formation]
    print(f"  start          {arrangement(places)}")
    total = 0
    for beat, (name, argument, beats) in timeline(dance):
        phrase = beat // PHRASE_BEATS
        label = PHRASES[phrase] if phrase < len(PHRASES) else "??"
        places = apply(places, FIGURES[name].permutation(argument))
        print(f"  {label} {beat % PHRASE_BEATS + 1:2} ({beats:2}) "
              f"{describe(name, argument):<22} {arrangement(places)}")
        total = beat + beats

    expected_total = PHRASE_BEATS * len(PHRASES)
    if total != expected_total:
        dance.faults.append(f"dance lasts {total} beats, not {expected_total}")
    dance.faults.extend(flow_faults(dance.steps))
    if not any(name == "swing" for name, _, _ in dance.steps):
        dance.faults.append("nobody gets to swing")
    slides = sum(name == "slide-left" for name, _, _ in dance.steps)
    if dance.formation == "becket" and slides != 1:
        dance.faults.append(f"becket needs one slide-left, found {slides}")

    goal = progressed(dance.formation)
    if places == goal:
        print("  progression: correct")
    else:
        wrong = [role for role in ROLES
                 if places.index(role) != goal.index(role)]
        print(f"  progression: wrong for {', '.join(wrong)}")
        print(f"  needed         {arrangement(goal)}")
        dance.faults.append("does not progress")
    for fault in dance.faults:
        print(f"  ! {fault}")
    verdict = "danceable" if not dance.faults else f"{len(dance.faults)} fault(s)"
    print(f"  verdict: {verdict}\n")
    return not dance.faults


def read_dances(stream):
    dance = None
    for number, line in enumerate(stream, 1):
        words = line.split("#")[0].split()
        if not words:
            continue
        keyword = words[0]
        try:
            if keyword == "dance":
                if dance is not None:
                    raise ValueError("previous dance has no 'end'")
                dance = Dance(" ".join(words[1:]) or "untitled")
            elif dance is None:
                raise ValueError(f"'{keyword}' outside a dance")
            elif keyword == "end":
                yield dance
                dance = None
            elif keyword == "formation":
                if len(words) != 2 or words[1] not in FORMATIONS:
                    raise ValueError("formation must be improper or becket")
                if dance.steps:
                    raise ValueError("formation must come before figures")
                dance.formation = words[1]
            else:
                dance.add(words)
        except ValueError as error:
            print(f"line {number}: {error}")
    if dance is not None:
        print(f"end of input: '{dance.title}' was never ended")


def main():
    results = [analyse(dance) for dance in read_dances(sys.stdin)]
    print(f"{len(results)} dance(s) checked, {sum(results)} without faults")


if __name__ == "__main__":
    main()
