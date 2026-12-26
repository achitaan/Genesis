"""Turn a magic cube and study sequences of moves.

Reads commands from standard input and prints their results.

A cube is a sequence of 54 colours in the order in which "show" prints them.
A sequence of moves is a tuple of quarter turns (letter, direction) with
direction 1 (forwards) or -1 (backwards), always written out in full.
"""

import re
import sys
from math import lcm
from operator import itemgetter

FACES = "URFDLB"
MAX_REPEAT = 999
MAX_MOVES = 10000
MAX_SOLVE_TURNS = 6
TABLE_DEPTH = 3

# The letters of each axis, in the order in which "simplify" prints them.
AXES = ("UuEdDy", "RrMlLx", "FfSbBz")
AXIS_OF = {letter: axis for axis in AXES for letter in axis}

EDGE_PLACES = "UR UF UL UB RF RD RB FD FL DL DB LB".split()
CORNER_PLACES = "URF URB UFL ULB RFD RDB FDL DLB".split()
PLACES = list(FACES) + EDGE_PLACES + CORNER_PLACES


class CommandError(Exception):
    """A command cannot be carried out; the text is the message to print."""


# ---------------------------------------------------------------------------
# Geometry: x points to R, y to U and z to F.

NORMALS = {
    "U": (0, 1, 0), "R": (1, 0, 0), "F": (0, 0, 1),
    "D": (0, -1, 0), "L": (-1, 0, 0), "B": (0, 0, -1),
}
FACE_OF_NORMAL = {normal: face for face, normal in NORMALS.items()}

# Quarter turns, clockwise for somebody who looks at R, U or F from outside.
ROTATIONS = {
    0: lambda x, y, z: (x, z, -y),
    1: lambda x, y, z: (-z, y, x),
    2: lambda x, y, z: (y, -x, z),
}

# letter: (axis, layers that turn, quarters in the direction of ROTATIONS)
MOVES = {
    "R": (0, (1,), 1), "r": (0, (0, 1), 1), "x": (0, (-1, 0, 1), 1),
    "L": (0, (-1,), 3), "l": (0, (-1, 0), 3), "M": (0, (0,), 3),
    "U": (1, (1,), 1), "u": (1, (0, 1), 1), "y": (1, (-1, 0, 1), 1),
    "D": (1, (-1,), 3), "d": (1, (-1, 0), 3), "E": (1, (0,), 3),
    "F": (2, (1,), 1), "f": (2, (0, 1), 1), "z": (2, (-1, 0, 1), 1),
    "B": (2, (-1,), 3), "b": (2, (-1, 0), 3), "S": (2, (0,), 1),
}


def cell_position(face, row, col):
    """The position of the small cube that shows a sticker of the net."""
    across, up = col - 1, 1 - row
    return {
        "U": (across, 1, -up),
        "D": (across, -1, up),
        "F": (across, up, 1),
        "B": (-across, up, -1),
        "R": (1, up, -across),
        "L": (-1, up, across),
    }[face]


def build_stickers():
    """All stickers as (position, face), in the order in which show prints them."""
    cells = [("U", row, col) for row in range(3) for col in range(3)]
    cells += [(face, row, col)
              for row in range(3) for face in "LFRB" for col in range(3)]
    cells += [("D", row, col) for row in range(3) for col in range(3)]
    return [(cell_position(*cell), cell[0]) for cell in cells]


STICKERS = build_stickers()
STICKER_INDEX = {sticker: index for index, sticker in enumerate(STICKERS)}
SOLVED = tuple(face for _, face in STICKERS)


def piece_faces(position):
    """The faces at which the piece at a position lies, in the order of FACES."""
    return [face for face in FACES
            if sum(a * b for a, b in zip(NORMALS[face], position)) == 1]


def sticker_name(index):
    position, face = STICKERS[index]
    return face + "".join(f for f in piece_faces(position) if f != face)


PLACE_OF = ["".join(piece_faces(position)) for position, _ in STICKERS]
STICKER_NAMED = {sticker_name(index): index for index in range(len(STICKERS))}
MIDDLES = [STICKER_NAMED[face] for face in FACES]
FACE_STICKERS = [[i for i, (_, f) in enumerate(STICKERS) if f == face]
                 for face in FACES]


def clockwise_faces(place):
    """The faces of a corner place, clockwise from the first, or of an edge."""
    if len(place) < 3:
        return place
    a, b, c = (NORMALS[face] for face in place)
    determinant = (a[0] * (b[1] * c[2] - b[2] * c[1])
                   - a[1] * (b[0] * c[2] - b[2] * c[0])
                   + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return place if determinant < 0 else place[0] + place[2] + place[1]


def place_stickers(place):
    """The stickers of a place, in the order of clockwise_faces."""
    position = STICKERS[STICKER_NAMED[place]][0]
    return [STICKER_INDEX[position, face] for face in clockwise_faces(place)]


EDGES = {place: place_stickers(place) for place in EDGE_PLACES}
CORNERS = {place: place_stickers(place) for place in CORNER_PLACES}


def build_move(letter, direction):
    """A function that carries out a quarter turn on a cube."""
    axis, layers, quarters = MOVES[letter]
    rotate = ROTATIONS[axis]
    source = list(range(len(STICKERS)))
    for index, (position, face) in enumerate(STICKERS):
        if position[axis] in layers:
            normal = NORMALS[face]
            for _ in range(quarters * direction % 4):
                position, normal = rotate(*position), rotate(*normal)
            source[STICKER_INDEX[position, FACE_OF_NORMAL[normal]]] = index
    return itemgetter(*source)


QUARTER_TURNS = {(letter, direction): build_move(letter, direction)
                 for letter in MOVES for direction in (1, -1)}


def carry_out(moves, cube):
    for move in moves:
        cube = QUARTER_TURNS[move](cube)
    return cube


def destinations(moves):
    """For each sticker place, the place to which the moves carry its sticker."""
    result = [0] * len(STICKERS)
    for place, origin in enumerate(carry_out(moves, tuple(range(len(STICKERS))))):
        result[origin] = place
    return result


# ---------------------------------------------------------------------------
# Reading sequences

TOKEN = re.compile(r"[%s]|\$[a-z]+|[0-9]+|['()\[\],:=]" % "".join(MOVES))


def tokenize(line, start):
    """The tokens of the line from index start on, as (text, column)."""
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
        tokens.append((match.group(), position + 1))
        position = match.end()
    return tokens


def unexpected(token):
    text, column = token
    return CommandError(f"column {column}: unexpected {text}")


# In the functions below None stands for a sequence that is too long. Whatever
# contains such a sequence is too long as well.

def join(parts):
    if any(part is None for part in parts) or sum(map(len, parts)) > MAX_MOVES:
        return None
    if len(parts) == 1:
        return parts[0]
    return tuple(move for part in parts for move in part)


def repeat(moves, times):
    if moves is None or len(moves) * times > MAX_MOVES:
        return None
    return moves * times


def invert(moves):
    if moves is None:
        return None
    return tuple((letter, -direction) for letter, direction in reversed(moves))


class Group:
    """A part of a sequence between brackets that is still being read."""

    def __init__(self, bracket=""):
        self.bracket = bracket
        self.items = []
        self.first = None       # what stands before the separator
        self.separator = None   # "," or ":" once it was read

    def separate(self, separator):
        self.first = join(self.items)
        self.separator = separator
        self.items = []

    def value(self):
        moves = join(self.items)
        if self.separator is None:
            return moves
        parts = [self.first, moves, invert(self.first)]
        if self.separator == ",":
            parts.append(invert(moves))
        return join(parts)


class SequenceParser:
    """Turns tokens into a sequence of moves.

    Open brackets are kept on a stack of their own, so that deep nesting is no
    problem. Unknown names and bad numbers only count if there is no
    syntax error, so the first of them is remembered until the end.
    """

    def __init__(self, names):
        self.names = names
        self.groups = [Group()]
        self.number_allowed = False
        self.quote_allowed = False
        self.first_error = None

    def parse(self, tokens):
        for token in tokens:
            if not self.accept(token):
                raise unexpected(token)
        if len(self.groups) > 1 or not self.groups[0].items:
            raise CommandError("unexpected end of line")
        if self.first_error:
            raise self.first_error
        moves = self.groups[0].value()
        if moves is None:
            raise CommandError("too long")
        return moves

    def accept(self, token):
        """Take the next token; returns False if it cannot stand here."""
        text, column = token
        group = self.groups[-1]
        if text in MOVES:
            self.add_item(((text, 1),))
        elif text[0] == "$":
            if text not in self.names:
                self.note_error(f"column {column}: unknown sequence {text}")
            self.add_item(self.names.get(text, ()))
        elif text in ("(", "["):
            self.groups.append(Group(text))
            self.number_allowed = self.quote_allowed = False
        elif text.isdigit():
            if not self.number_allowed:
                return False
            times = int(text)
            if not 1 <= times <= MAX_REPEAT:
                self.note_error(f"column {column}: bad number {text}")
                times = 1
            group.items[-1] = repeat(group.items[-1], times)
            self.number_allowed = False
        elif text == "'":
            if not self.quote_allowed:
                return False
            group.items[-1] = invert(group.items[-1])
            self.number_allowed = self.quote_allowed = False
        elif not group.items:
            return False
        elif text in (",", ":"):
            if group.bracket != "[" or group.separator:
                return False
            group.separate(text)
            self.number_allowed = self.quote_allowed = False
        elif (text == ")" and group.bracket == "("
              or text == "]" and group.separator):
            self.groups.pop()
            self.add_item(group.value())
        else:
            return False
        return True

    def add_item(self, moves):
        self.groups[-1].items.append(moves)
        self.number_allowed = self.quote_allowed = True

    def note_error(self, message):
        if self.first_error is None:
            self.first_error = CommandError(message)


# ---------------------------------------------------------------------------
# Studying sequences

def simplify(moves):
    """The moves of the simplified sequence, as they are printed."""
    runs = []   # (axis, quarters by letter); only the last one can be empty

    def drop_empty_run():
        if runs and not any(runs[-1][1].values()):
            runs.pop()

    for letter, direction in moves:
        axis = AXIS_OF[letter]
        if runs and runs[-1][0] != axis:
            drop_empty_run()
        if not runs or runs[-1][0] != axis:
            runs.append((axis, dict.fromkeys(axis, 0)))
        quarters = runs[-1][1]
        quarters[letter] = (quarters[letter] + direction) % 4
    drop_empty_run()
    return [letter + ("", "2", "'")[count - 1]
            for _, quarters in runs
            for letter, count in quarters.items() if count]


def order(moves):
    """How often the moves must be repeated until nothing has changed."""
    target = destinations(moves)
    seen = set()
    result = 1
    for start in range(len(target)):
        length = 0
        sticker = start
        while sticker not in seen:
            seen.add(sticker)
            sticker = target[sticker]
            length += 1
        if length:
            result = lcm(result, length)
    return result


def cycles(moves):
    """The cycles in which the moves carry the pieces, as they are printed."""
    target = destinations(moves)
    seen = set()
    result = []
    for start in PLACES:
        if start in seen:
            continue
        first = STICKER_NAMED[start]
        route = [first]     # the sticker places on the way of one sticker
        sticker = target[first]
        while PLACE_OF[sticker] != start:
            route.append(sticker)
            sticker = target[sticker]
        seen.update(PLACE_OF[passed] for passed in route)
        text = " ".join(map(sticker_name, route))
        if sticker != first:
            text += " > " + sticker_name(sticker)
        elif len(route) == 1:
            continue
        result.append(f"({text})")
    return result


# ---------------------------------------------------------------------------
# Studying cubes

def relabel(cube):
    """The cube with each colour replaced by the face whose middle shows it."""
    face_of_colour = {cube[middle]: face for face, middle in zip(FACES, MIDDLES)}
    return tuple(face_of_colour[colour] for colour in cube)


def count_uniform_faces(cube):
    return sum(len({cube[i] for i in stickers}) == 1 for stickers in FACE_STICKERS)


def count_right_pieces(cube, places):
    labels = relabel(cube)
    return sum(all(labels[i] == SOLVED[i] for i in stickers)
               for stickers in places.values())


def all_middles():
    """The middle stickers of a whole new cube in all its positions."""
    found = set()
    waiting = [SOLVED]
    while waiting:
        cube = waiting.pop()
        middles = tuple(cube[i] for i in MIDDLES)
        if middles not in found:
            found.add(middles)
            waiting += [carry_out([(letter, 1)], cube) for letter in "xyz"]
    return found


def locate_pieces(labels, places):
    """Which piece lies at each place, as a list of (home, turned).

    A piece is named by its home on the solved cube; turned says how many steps
    clockwise its first sticker lies away from the first one of the place.
    """
    homes = {}
    for home in places:
        faces = clockwise_faces(home)
        for turned in range(len(faces)):
            shown = faces[-turned:] + faces[:-turned] if turned else faces
            homes[shown] = (home, turned)
    found = {}
    for place, stickers in places.items():
        shown = "".join(labels[i] for i in stickers)
        if shown not in homes:
            raise CommandError(f"impossible piece at {place}")
        home, turned = homes[shown]
        if home in found:
            raise CommandError(f"piece at {place} is also at {found[home][0]}")
        found[home] = (place, turned)
    return [(home, turned) for home, (_, turned) in found.items()]


def is_odd(pieces, places):
    """Whether an odd number of swaps brings all pieces to their places."""
    numbers = {place: number for number, place in enumerate(places)}
    arrangement = [numbers[home] for home, _ in pieces]
    inversions = sum(a > b for i, a in enumerate(arrangement)
                     for b in arrangement[i + 1:])
    return inversions % 2 == 1


def check_cube(stickers):
    """Raise a CommandError unless the stickers form a cube that can be solved."""
    if len(stickers) != len(STICKERS) or set(stickers) - set(FACES):
        raise CommandError("malformed cube")
    for colour in FACES:
        count = stickers.count(colour)
        if count != 9:
            raise CommandError(f"{count} stickers of {colour}")
    if tuple(stickers[i] for i in MIDDLES) not in all_middles():
        raise CommandError("impossible middles")

    labels = relabel(stickers)
    edges = locate_pieces(labels, EDGES)
    corners = locate_pieces(labels, CORNERS)
    faults = []
    if sum(turned for _, turned in corners) % 3:
        faults.append("a corner is twisted")
    if sum(turned for _, turned in edges) % 2:
        faults.append("an edge is flipped")
    if is_odd(edges, EDGES) != is_odd(corners, CORNERS):
        faults.append("two pieces are swapped")
    if faults:
        raise CommandError("cannot be solved: " + ", ".join(faults))


class Solver:
    """Looks for shortest solutions.

    A table holds all cubes that are at most TABLE_DEPTH turns away from the
    solved one, so that only the turns before those have to be searched.
    """

    def __init__(self):
        self.turns = []
        for face in FACES:
            once, back = QUARTER_TURNS[face, 1], QUARTER_TURNS[face, -1]
            twice = itemgetter(*once(once(range(len(STICKERS)))))
            self.turns += [(face, once), (face + "2", twice), (face + "'", back)]
        self.distance = {SOLVED: 0}
        latest = [SOLVED]
        for depth in range(1, TABLE_DEPTH + 1):
            reached = {turn(cube) for cube in latest for _, turn in self.turns}
            latest = [cube for cube in reached if cube not in self.distance]
            self.distance.update(dict.fromkeys(latest, depth))

    def solve(self, cube, limit):
        """The first shortest solution as a list of names, or None."""
        labels = relabel(cube)
        for length in range(limit + 1):
            solution = self.search(labels, length)
            if solution is not None:
                return solution
        return None

    def search(self, cube, length):
        """The first solution with this length, if there is no shorter one."""
        if length <= TABLE_DEPTH and self.distance.get(cube) != length:
            return None
        if length == 0:
            return []
        for name, turn in self.turns:
            rest = self.search(turn(cube), length - 1)
            if rest is not None:
                return [name] + rest
        return None


# ---------------------------------------------------------------------------
# Commands

class Session:
    """The cube, the named sequences and the commands that work on them."""

    def __init__(self):
        self.cube = SOLVED
        self.history = []
        self.names = {}
        self.solver = None      # built when it is needed for the first time
        self.sequence_commands = {
            "turn": self.turn,
            "simplify": self.simplify,
            "order": lambda moves: [f"order {order(moves)}"],
            "cycles": lambda moves: [" ".join(cycles(moves)) or "nothing moves"],
        }
        # command: (function, number of fields)
        self.field_commands = {
            "solve": (self.solve, 1),
            "paint": (self.paint, 1),
            "new": (self.new, 0),
            "undo": (self.undo, 0),
            "show": (self.show, 0),
            "status": (self.status, 0),
        }

    def execute(self, line):
        """Carry out a line that is not blank; returns the lines to print."""
        word, *fields = line.split()
        if word in self.field_commands:
            function, count = self.field_commands[word]
            if len(fields) != count:
                raise CommandError("wrong number of fields")
            return function(*fields)
        if word != "name" and word not in self.sequence_commands:
            raise CommandError(f"unknown command {word}")
        tokens = tokenize(line, line.index(word) + len(word))
        if word == "name":
            return self.name(tokens)
        return self.sequence_commands[word](self.parse(tokens))

    def parse(self, tokens):
        return SequenceParser(self.names).parse(tokens)

    def replace_cube(self, cube):
        self.history.append(self.cube)
        self.cube = cube

    def name(self, tokens):
        if tokens and tokens[0][0][0] != "$":
            raise unexpected(tokens[0])
        if len(tokens) > 1 and tokens[1][0] != "=":
            raise unexpected(tokens[1])
        moves = self.parse(tokens[2:])
        self.names[tokens[0][0]] = moves
        return []

    def turn(self, moves):
        self.replace_cube(carry_out(moves, self.cube))
        return []

    def simplify(self, moves):
        result = simplify(moves)
        if not result:
            return ["0 moves"]
        return [f"{len(result)} moves: {' '.join(result)}"]

    def solve(self, field):
        if not re.fullmatch("[0-9]+", field) or not 1 <= int(field) <= MAX_SOLVE_TURNS:
            raise CommandError(f"bad field {field}")
        if self.solver is None:
            self.solver = Solver()
        limit = int(field)
        solution = self.solver.solve(self.cube, limit)
        if solution is None:
            return [f"no solution within {limit} turns"]
        if not solution:
            return ["already solved"]
        return ["solution: " + " ".join(solution)]

    def paint(self, stickers):
        check_cube(stickers)
        self.replace_cube(tuple(stickers))
        return []

    def new(self):
        self.replace_cube(SOLVED)
        return []

    def undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        self.cube = self.history.pop()
        return []

    def show(self):
        text = "".join(self.cube)
        upper = ["   " + text[i:i + 3] for i in range(0, 9, 3)]
        belt = [text[i:i + 12] for i in range(9, 45, 12)]
        lower = ["   " + text[i:i + 3] for i in range(45, 54, 3)]
        return upper + belt + lower

    def status(self):
        faces = count_uniform_faces(self.cube)
        if faces == len(FACES):
            return ["solved"]
        edges = count_right_pieces(self.cube, EDGES)
        corners = count_right_pieces(self.cube, CORNERS)
        return [f"edges {edges} of 12, corners {corners} of 8, faces {faces} of 6"]


def main():
    sys.set_int_max_str_digits(0)   # numbers may have any number of digits
    session = Session()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = session.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
