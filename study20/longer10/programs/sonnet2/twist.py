#!/usr/bin/env python3
"""Turn a magic cube and study sequences of moves.

The cube is a string of 54 colours in the order in which ``show`` prints them.
A move is a permutation of those 54 sticker places, derived from a 3D model.
"""

import math
import re
import sys
from operator import itemgetter

FACES = "URFDLB"
MAX_SEQUENCE = 10000
MAX_REPEAT = 999
MAX_SOLVE = 6

# Outward normal of each face; x points to R, y to U, z to F.
NORMALS = {"U": (0, 1, 0), "R": (1, 0, 0), "F": (0, 0, 1),
           "D": (0, -1, 0), "L": (-1, 0, 0), "B": (0, 0, -1)}

# Piece places in the order used by ``cycles`` and ``paint``.
CENTRES = "U R F D L B".split()
EDGES = "UR UF UL UB RF RD RB FD FL DL DB LB".split()
CORNERS = "URF URB UFL ULB RFD RDB FDL DLB".split()

# The letters of one axis, in the order in which ``simplify`` prints them.
AXES = ("UuEdDy", "RrMlLx", "FfSbBz")


class CommandError(Exception):
    """A command failed; the message is printed with the line number."""


# --- geometry ----------------------------------------------------------------

def _net_stickers():
    """Return (cubie position, face normal) for each sticker in net order."""
    layouts = {
        "U": lambda row, col: (col - 1, 1, row - 1),
        "L": lambda row, col: (-1, 1 - row, col - 1),
        "F": lambda row, col: (col - 1, 1 - row, 1),
        "R": lambda row, col: (1, 1 - row, 1 - col),
        "B": lambda row, col: (1 - col, 1 - row, -1),
        "D": lambda row, col: (col - 1, -1, 1 - row),
    }

    def sticker(face, row, col):
        return layouts[face](row, col), NORMALS[face]

    cells = range(3)
    stickers = [sticker("U", r, c) for r in cells for c in cells]
    stickers += [sticker(f, r, c) for r in cells for f in "LFRB" for c in cells]
    stickers += [sticker("D", r, c) for r in cells for c in cells]
    return stickers


STICKERS = _net_stickers()
STICKER_INDEX = {sticker: i for i, sticker in enumerate(STICKERS)}
FACE_OF_NORMAL = {normal: face for face, normal in NORMALS.items()}


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _quarter_turn(vector, axis):
    """Rotate clockwise by 90 degrees, as seen from the tip of ``axis``."""
    along = _dot(axis, vector)
    return tuple(a * along - c for a, c in zip(axis, _cross(axis, vector)))


def _permutation(face, layers):
    """Permutation p with new[i] = old[p[i]] for one quarter turn."""
    axis = NORMALS[face]
    source = list(range(54))
    for i, (position, normal) in enumerate(STICKERS):
        if _dot(position, axis) in layers:
            moved = (_quarter_turn(position, axis), _quarter_turn(normal, axis))
            source[STICKER_INDEX[moved]] = i
    return tuple(source)


def _move_table():
    table = {}
    for face in FACES:
        table[face] = _permutation(face, (1,))
        table[face.lower()] = _permutation(face, (1, 0))
    for letter, face in (("M", "L"), ("E", "D"), ("S", "F")):
        table[letter] = _permutation(face, (0,))
    for letter, face in (("x", "R"), ("y", "U"), ("z", "F")):
        table[letter] = _permutation(face, (1, 0, -1))
    return table


MOVES = _move_table()
TURN = {letter: itemgetter(*perm) for letter, perm in MOVES.items()}


def apply_moves(state, moves):
    """Apply (letter, +1 or -1) quarter moves to a sequence of 54 items."""
    for letter, direction in moves:
        for _ in range(direction % 4):
            state = TURN[letter](state)
    return state


SOLVED = "".join(FACE_OF_NORMAL[normal] for _, normal in STICKERS)


def _rotations_of_solved():
    """The solved cube in all 24 orientations, keyed by the six middles."""
    found = {}
    pending = [SOLVED]
    while pending:
        cube = pending.pop()
        key = centres_of(cube)
        if key not in found:
            found[key] = cube
            pending.extend("".join(TURN[axis](cube)) for axis in "xy")
    return found


def _place_stickers(name):
    """Sticker indices of a piece place, the one giving its name first.

    The stickers of a corner are listed clockwise as seen from outside.
    """
    normals = [NORMALS[face] for face in name]
    position = tuple(sum(axis) for axis in zip(*normals))
    if len(normals) == 3 and _dot(normals[0], _cross(normals[1], normals[2])) > 0:
        normals[1], normals[2] = normals[2], normals[1]
    return tuple(STICKER_INDEX[position, normal] for normal in normals)


def _sticker_name(index):
    position, normal = STICKERS[index]
    others = [face for face in FACES
              if NORMALS[face] != normal and _dot(position, NORMALS[face]) == 1]
    return FACE_OF_NORMAL[normal] + "".join(others)


PLACES = {name: _place_stickers(name) for name in CENTRES + EDGES + CORNERS}
STICKER_NAMES = [_sticker_name(i) for i in range(54)]
PLACE_OF_STICKER = {i: name for name, place in PLACES.items() for i in place}


def centres_of(cube):
    return "".join(cube[PLACES[face][0]] for face in FACES)


ROTATIONS = _rotations_of_solved()


# --- sequences ---------------------------------------------------------------

TOKEN = re.compile(r"(?P<move>[URFDLBurfdlbMESxyz])|(?P<name>\$[a-z]+)"
                   r"|(?P<number>[0-9]+)|(?P<sign>['()\[\],:=])")


class Token:
    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


def tokenize(line, start):
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN.match(line, position)
        if not match:
            raise CommandError(
                f"column {position + 1}: unexpected character {line[position]}")
        kind = match.lastgroup
        if kind == "sign":
            kind = match.group()
        tokens.append(Token(kind, match.group(), position + 1))
        position = match.end()
    return tokens


class TokenStream:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position].kind
        return None

    def accept(self, *kinds):
        if self.peek() in kinds:
            self.position += 1
            return self.tokens[self.position - 1]
        return None

    def expect(self, *kinds):
        token = self.accept(*kinds)
        if token is None:
            self.fail()
        return token

    def fail(self):
        if self.position == len(self.tokens):
            raise CommandError("unexpected end of line")
        token = self.tokens[self.position]
        raise CommandError(f"column {token.column}: unexpected {token.text}")


def parse_sequence(stream):
    """Parse a SEQ up to the end of the line into a postfix program.

    No recursion is used, so that deeply nested brackets are no problem.
    Instructions: ("move", letter), ("name", name), ("concat",),
    ("commutator",), ("conjugate",), ("repeat", count, inverted).
    """
    program = []
    # One frame per open bracket: [what may close it, items so far, operator]
    frames = [[(None,), 0, None]]
    while True:
        token = stream.expect("move", "name", "(", "[")
        if token.kind == "(":
            frames.append([(")",), 0, None])
            continue
        if token.kind == "[":
            frames.append([(",", ":"), 0, None])
            continue
        program.append((token.kind, token.text))

        while True:  # an item is complete: suffix, then what follows it
            number = stream.accept("number")
            inverted = stream.accept("'") is not None
            if number or inverted:
                program.append(("repeat", number, inverted))
            frame = frames[-1]
            frame[1] += 1
            if frame[1] > 1:
                program.append(("concat",))
            closers = frame[0]
            if stream.peek() in ("move", "name", "(", "["):
                break
            if closers == (None,):
                if stream.peek() is not None:
                    stream.fail()
                return program
            closer = stream.expect(*closers).kind
            if closer in (",", ":"):
                operator = "commutator" if closer == "," else "conjugate"
                frames[-1] = [("]",), 0, operator]
                break
            frames.pop()
            if closer == "]":
                program.append((frame[2],))


def parse_number(text, low, high):
    """The value of a string of digits if it lies in the range, else None."""
    if not re.fullmatch("[0-9]+", text):
        return None
    digits = text.lstrip("0") or "0"
    if len(digits) > len(str(high)) or not low <= int(digits) <= high:
        return None
    return int(digits)


def check_references(tokens, names):
    for token in tokens:
        if token.kind == "name" and token.text not in names:
            raise CommandError(
                f"column {token.column}: unknown sequence {token.text}")
        if (token.kind == "number"
                and parse_number(token.text, 1, MAX_REPEAT) is None):
            raise CommandError(
                f"column {token.column}: bad number {token.text}")


def run_program(program, leaf, concat, invert, repeat):
    """Evaluate a postfix program over any representation of sequences."""
    stack = []
    for instruction in program:
        operation = instruction[0]
        if operation in ("move", "name"):
            stack.append(leaf(operation, instruction[1]))
        elif operation == "repeat":
            _, number, inverted = instruction
            value = stack.pop()
            if number:
                value = repeat(value, int(number.text))
            stack.append(invert(value) if inverted else value)
        else:
            second = stack.pop()
            first = stack.pop()
            if operation == "concat":
                value = concat(first, second)
            elif operation == "conjugate":
                value = concat(concat(first, second), invert(first))
            else:
                value = concat(concat(concat(first, second), invert(first)),
                               invert(second))
            stack.append(value)
    return stack[0]


def inverse(moves):
    return [(letter, -direction) for letter, direction in reversed(moves)]


def expand(program, names):
    """Write a sequence out in full as quarter moves."""
    length = run_program(
        program,
        leaf=lambda kind, text: 1 if kind == "move" else len(names[text]),
        concat=lambda a, b: a + b,
        invert=lambda a: a,
        repeat=lambda a, n: a * n)
    if length > MAX_SEQUENCE:
        raise CommandError("too long")
    return run_program(
        program,
        leaf=lambda kind, text:
            [(text, 1)] if kind == "move" else list(names[text]),
        concat=lambda a, b: a + b,
        invert=inverse,
        repeat=lambda a, n: a * n)


def simplify(moves):
    """Combine the moves of each run; return the printed moves."""
    runs = []  # [axis, {letter: quarters mod 4}], zero entries left out
    for letter, direction in moves:
        axis = next(a for a in AXES if letter in a)
        if not runs or runs[-1][0] != axis:
            runs.append([axis, {}])
        counts = runs[-1][1]
        quarters = (counts.pop(letter, 0) + direction) % 4
        if quarters:
            counts[letter] = quarters
        if not counts:
            runs.pop()
    suffix = {1: "", 2: "2", 3: "'"}
    return [letter + suffix[counts[letter]]
            for axis, counts in runs for letter in axis if letter in counts]


def destinations(moves):
    """For each sticker place, the place to which its sticker is carried."""
    sources = apply_moves(tuple(range(54)), moves)
    result = [0] * 54
    for target, source in enumerate(sources):
        result[source] = target
    return result


def order_of(moves):
    carried = destinations(moves)
    seen = set()
    order = 1
    for start in range(54):
        length = 0
        place = start
        while place not in seen:
            seen.add(place)
            place = carried[place]
            length += 1
        if length:
            order = math.lcm(order, length)
    return order


def cycles_of(moves):
    carried = destinations(moves)
    done = set()
    cycles = []
    for name, stickers in PLACES.items():
        if name in done:
            continue
        start = stickers[0]
        words = [STICKER_NAMES[start]]
        done.add(name)
        current = carried[start]
        while PLACE_OF_STICKER[current] != name:
            done.add(PLACE_OF_STICKER[current])
            words.append(STICKER_NAMES[current])
            current = carried[current]
        if current != start:
            words += [">", STICKER_NAMES[current]]
        if len(words) > 1:
            cycles.append(f"({' '.join(words)})")
    return " ".join(cycles) or "nothing moves"


# --- solving -----------------------------------------------------------------

class Solver:
    """Search from both ends for the first shortest solution in face turns."""

    TABLE_DEPTH = MAX_SOLVE // 2

    def __init__(self):
        # (face, printed name, permutation) in the order of preference
        self.turns = []
        for face in FACES:
            state = tuple(range(54))
            for suffix in ("", "2", "'"):
                state = TURN[face](state)
                self.turns.append((face, face + suffix, itemgetter(*state)))
        self._distances = None

    @property
    def distances(self):
        """Distance to the solved cube of every state close to it."""
        if self._distances is None:
            self._distances = {tuple(SOLVED): 0}
            frontier = [tuple(SOLVED)]
            for depth in range(1, self.TABLE_DEPTH + 1):
                following = []
                for state in frontier:
                    for _, _, turn in self.turns:
                        neighbour = turn(state)
                        if neighbour not in self._distances:
                            self._distances[neighbour] = depth
                            following.append(neighbour)
                frontier = following
        return self._distances

    def solve(self, cube, limit):
        """Turn names of the solution, or None if it needs more than limit."""
        # Face turns leave the middles alone, so rename each colour to the
        # face whose middle has it; the goal is then always SOLVED.
        names = str.maketrans(centres_of(cube), FACES)
        start = tuple(cube.translate(names))
        for length in range(limit + 1):
            path = self._search(start, length, None)
            if path is not None:
                return path
        return None

    def _search(self, state, remaining, last_face):
        if remaining <= self.TABLE_DEPTH:
            if self.distances.get(state) != remaining:
                return None
            return self._descend(state, remaining)
        for face, name, turn in self.turns:
            # Turns of opposite faces commute; only one order is tried.
            if face == last_face or (last_face, face) in (
                    ("D", "U"), ("L", "R"), ("B", "F")):
                continue
            rest = self._search(turn(state), remaining - 1, face)
            if rest is not None:
                return [name] + rest
        return None

    def _descend(self, state, distance):
        path = []
        while distance:
            distance -= 1
            for _, name, turn in self.turns:
                if self.distances.get(turn(state)) == distance:
                    path.append(name)
                    state = turn(state)
                    break
        return path


# --- painting ----------------------------------------------------------------

def _rotate(items, amount):
    return items[amount:] + items[:amount]


def _piece_key(colours):
    """Equal for all ways in which one and the same piece can lie."""
    if len(colours) == 2:
        return tuple(sorted(colours))
    return min(_rotate(colours, k) for k in range(3))


def _parity(permutation):
    seen = set()
    swaps = 0
    for start in permutation:
        place = start
        length = 0
        while place not in seen:
            seen.add(place)
            place = permutation[place]
            length += 1
        swaps += max(length - 1, 0)
    return swaps % 2


def check_painting(text):
    """Raise an error unless the stickers form a cube that can be solved."""
    if len(text) != 54 or set(text) - set(FACES):
        raise CommandError("malformed cube")
    for face in FACES:
        if text.count(face) != 9:
            raise CommandError(f"{text.count(face)} stickers of {face}")
    solved = ROTATIONS.get(centres_of(text))
    if solved is None:
        raise CommandError("impossible middles")

    def colours(cube, name):
        return tuple(cube[i] for i in PLACES[name])

    homes = {_piece_key(colours(solved, name)): name
             for name in EDGES + CORNERS}
    found = {}  # home name -> the place where the piece is now
    twist = flips = 0
    for name in EDGES + CORNERS:
        here = colours(text, name)
        home = homes.get(_piece_key(here))
        if home is None:
            raise CommandError(f"impossible piece at {name}")
        if home in found:
            raise CommandError(f"piece at {name} is also at {found[home]}")
        found[home] = name
        offset = here.index(colours(solved, home)[0])
        if len(here) == 3:
            twist += offset
        else:
            flips += offset

    problems = []
    if twist % 3:
        problems.append("a corner is twisted")
    if flips % 2:
        problems.append("an edge is flipped")
    if _parity({place: home for home, place in found.items()}):
        problems.append("two pieces are swapped")
    if problems:
        raise CommandError("cannot be solved: " + ", ".join(problems))


def status_of(cube):
    middles = centres_of(cube)
    face_colour = dict(zip(FACES, middles))

    def in_order(name):
        return all(cube[i] == face_colour[FACE_OF_NORMAL[STICKERS[i][1]]]
                   for i in PLACES[name])

    uniform = sum(
        len({cube[i] for i in range(54) if STICKERS[i][1] == NORMALS[face]}) == 1
        for face in FACES)
    if uniform == 6:
        return "solved"
    edges = sum(map(in_order, EDGES))
    corners = sum(map(in_order, CORNERS))
    return f"edges {edges} of 12, corners {corners} of 8, faces {uniform} of 6"


def net_lines(cube):
    top = ["   " + cube[i:i + 3] for i in range(0, 9, 3)]
    middle = [cube[i:i + 12] for i in range(9, 45, 12)]
    bottom = ["   " + cube[i:i + 3] for i in range(45, 54, 3)]
    return top + middle + bottom


# --- commands ----------------------------------------------------------------

class Session:
    SEQUENCE_COMMANDS = ("name", "turn", "simplify", "order", "cycles")
    FIELD_COUNTS = {"solve": 1, "paint": 1, "new": 0, "undo": 0,
                    "show": 0, "status": 0}

    def __init__(self):
        self.cube = SOLVED
        self.history = []
        self.names = {}
        self.solver = Solver()

    def execute(self, line):
        """Carry out one line and return the lines to print."""
        word = re.search("[^ ]+", line)
        command = word.group()
        if command in self.SEQUENCE_COMMANDS:
            return self._sequence_command(command, line, word.end())
        if command not in self.FIELD_COUNTS:
            raise CommandError(f"unknown command {command}")
        fields = line[word.end():].split()
        if len(fields) != self.FIELD_COUNTS[command]:
            raise CommandError("wrong number of fields")
        return getattr(self, "_do_" + command)(*fields) or []

    def _sequence_command(self, command, line, start):
        tokens = tokenize(line, start)
        stream = TokenStream(tokens)
        if command == "name":
            name = stream.expect("name").text
            stream.expect("=")
        body = tokens[stream.position:]
        program = parse_sequence(stream)
        check_references(body, self.names)
        moves = expand(program, self.names)

        if command == "name":
            self.names[name] = moves
        elif command == "turn":
            self._change("".join(apply_moves(self.cube, moves)))
        elif command == "simplify":
            words = simplify(moves)
            if not words:
                return ["0 moves"]
            return [f"{len(words)} moves: {' '.join(words)}"]
        elif command == "order":
            return [f"order {order_of(moves)}"]
        else:
            return [cycles_of(moves)]
        return []

    def _change(self, cube):
        self.history.append(self.cube)
        self.cube = cube

    def _do_solve(self, field):
        limit = parse_number(field, 1, MAX_SOLVE)
        if limit is None:
            raise CommandError(f"bad field {field}")
        path = self.solver.solve(self.cube, limit)
        if path is None:
            return [f"no solution within {limit} turns"]
        if not path:
            return ["already solved"]
        return ["solution: " + " ".join(path)]

    def _do_paint(self, text):
        check_painting(text)
        self._change(text)

    def _do_new(self):
        self._change(SOLVED)

    def _do_undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        self.cube = self.history.pop()

    def _do_show(self):
        return net_lines(self.cube)

    def _do_status(self):
        return [status_of(self.cube)]


def main():
    session = Session()
    for number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        line = raw.rstrip(" \r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            for output in session.execute(line):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
