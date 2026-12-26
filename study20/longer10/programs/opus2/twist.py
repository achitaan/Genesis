"""Turn a magic cube and study sequences of moves (commands on stdin)."""

import re
import sys
from collections import namedtuple
from math import lcm
from operator import itemgetter

FACES = "URFDLB"
MAX_REPEAT = 999
MAX_MOVES = 10000
MAX_TURNS = 6


class CommandError(Exception):
    """A command that fails; the message is shown with the line number."""


# --------------------------------------------------------------------------
# Geometry: R is +x, U is +y, F is +z.
#
# A cube state is a tuple of 54 values in the order in which the net is
# printed. A permutation is such a tuple too: at each place it holds the
# number of the place from which the sticker there came.

NORMALS = {
    "U": (0, 1, 0), "R": (1, 0, 0), "F": (0, 0, 1),
    "D": (0, -1, 0), "L": (-1, 0, 0), "B": (0, 0, -1),
}
FACE_OF_NORMAL = {normal: face for face, normal in NORMALS.items()}

# For each face, the piece position of the sticker in a row and column.
NET_POSITIONS = {
    "U": lambda row, col: (col - 1, 1, row - 1),
    "D": lambda row, col: (col - 1, -1, 1 - row),
    "F": lambda row, col: (col - 1, 1 - row, 1),
    "B": lambda row, col: (1 - col, 1 - row, -1),
    "R": lambda row, col: (1, 1 - row, 1 - col),
    "L": lambda row, col: (-1, 1 - row, col - 1),
}
NET_BANDS = ("U", "LFRB", "D")

# The layers each move turns, given as distances from the centre towards the
# face whose turning direction the move has.
MOVE_LAYERS = {
    **{face: (face, (1,)) for face in FACES},
    **{face.lower(): (face, (0, 1)) for face in FACES},
    "M": ("L", (0,)), "E": ("D", (0,)), "S": ("F", (0,)),
    "x": ("R", (-1, 0, 1)), "y": ("U", (-1, 0, 1)), "z": ("F", (-1, 0, 1)),
}


def dot(a, b):
    return sum(p * q for p, q in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def rotate_clockwise(vector, axis):
    """Quarter turn, clockwise for somebody who looks against the axis."""
    along = dot(vector, axis)
    side = cross(axis, vector)
    return tuple(along * a - s for a, s in zip(axis, side))


def net_stickers():
    """(piece position, normal) of all stickers in the order of the net."""
    return [(NET_POSITIONS[face](row, col), NORMALS[face])
            for band in NET_BANDS
            for row in range(3)
            for face in band
            for col in range(3)]


STICKERS = net_stickers()
STICKER_NUMBER = {sticker: i for i, sticker in enumerate(STICKERS)}
IDENTITY = tuple(range(len(STICKERS)))
NEW_CUBE = tuple(FACE_OF_NORMAL[normal] for _, normal in STICKERS)
FACE_PLACES = {face: [i for i in IDENTITY if NEW_CUBE[i] == face]
               for face in FACES}
MIDDLES = {face: places[4] for face, places in FACE_PLACES.items()}


def inverse_permutation(permutation):
    result = [0] * len(permutation)
    for place, source in enumerate(permutation):
        result[source] = place
    return tuple(result)


def move_permutation(letter):
    face, layers = MOVE_LAYERS[letter]
    axis = NORMALS[face]
    sources = list(IDENTITY)
    for i, (position, normal) in enumerate(STICKERS):
        if dot(position, axis) in layers:
            target = (rotate_clockwise(position, axis),
                      rotate_clockwise(normal, axis))
            sources[STICKER_NUMBER[target]] = i
    return tuple(sources)


def quarter_turns():
    """For each quarter move, such as R or R', a function on cube states."""
    turns = {}
    for letter in MOVE_LAYERS:
        permutation = move_permutation(letter)
        turns[letter] = itemgetter(*permutation)
        turns[letter + "'"] = itemgetter(*inverse_permutation(permutation))
    return turns


QUARTER_TURNS = quarter_turns()


def apply_moves(state, moves):
    for move in moves:
        state = QUARTER_TURNS[move](state)
    return state


# --------------------------------------------------------------------------
# Names of places, and pieces


def piece_places():
    """Name every sticker place, and group the places into pieces.

    Returns the names of all sticker places and three lists (middles, edges,
    corners) of pieces in the order of their names. A piece is a tuple of
    sticker places: the one that gives the piece its name comes first, the
    others follow clockwise around the piece.
    """
    by_position = {}
    for i, (position, _) in enumerate(STICKERS):
        by_position.setdefault(position, []).append(i)

    names = [""] * len(STICKERS)
    pieces = ([], [], [])
    for places in by_position.values():
        places.sort(key=lambda i: FACES.index(NEW_CUBE[i]))
        letters = [NEW_CUBE[i] for i in places]
        for i, letter in zip(places, letters):
            names[i] = letter + "".join(x for x in letters if x != letter)
        if len(places) == 3:
            a, b, c = (STICKERS[i][1] for i in places)
            if dot(cross(a, b), c) > 0:
                places[1], places[2] = places[2], places[1]
        pieces[len(places) - 1].append(tuple(places))

    for group in pieces:
        group.sort(key=lambda piece: [FACES.index(x) for x in names[piece[0]]])
    return names, pieces


PLACE_NAMES, (MIDDLE_PIECES, EDGES, CORNERS) = piece_places()
PIECES = MIDDLE_PIECES + EDGES + CORNERS
PIECE_AT = {place: piece for piece in PIECES for place in piece}


# --------------------------------------------------------------------------
# Reading sequences

Token = namedtuple("Token", "text column")

TOKEN = re.compile(r"\$[a-z]+|[0-9]+|[URFDLBurfdlbMESxyz]|['()\[\],:=]")


def tokenize(line, start):
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN.match(line, position)
        if not match:
            raise CommandError(f"column {position + 1}: "
                               f"unexpected character {line[position]}")
        tokens.append(Token(match.group(), position + 1))
        position = match.end()
    return tokens


# The tree of a parsed sequence. A Sequence holds Items; the body of an Item
# is a Token (a move or a name), a Sequence or a Bracket.
Sequence = namedtuple("Sequence", "items")
Item = namedtuple("Item", "body count inverted")
Bracket = namedtuple("Bracket", "first second is_commutator")


class Parser:
    """Recursive descent over the tokens of one command."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position].text
        return ""

    def take(self):
        token = self.tokens[self.position]
        self.position += 1
        return token

    def fail(self):
        if self.position == len(self.tokens):
            raise CommandError("unexpected end of line")
        token = self.tokens[self.position]
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def expect(self, *texts):
        if self.peek() not in texts or not self.peek():
            self.fail()
        return self.take()

    def definition_name(self):
        """Read the "$NAME =" of a definition."""
        if not self.peek().startswith("$"):
            self.fail()
        name = self.take().text
        self.expect("=")
        return name

    def whole_sequence(self):
        """Read a sequence that takes all the tokens that are left."""
        sequence = self.sequence()
        if self.position < len(self.tokens):
            self.fail()
        return sequence

    def sequence(self):
        items = []
        while self.at_item():
            items.append(self.item())
        if not items:
            self.fail()
        return Sequence(items)

    def at_item(self):
        text = self.peek()
        return text in MOVE_LAYERS or text.startswith(("$", "(", "["))

    def item(self):
        token = self.take()
        if token.text == "(":
            body = self.sequence()
            self.expect(")")
        elif token.text == "[":
            first = self.sequence()
            separator = self.expect(",", ":")
            second = self.sequence()
            self.expect("]")
            body = Bracket(first, second, separator.text == ",")
        else:
            body = token
        count = int(self.take().text) if self.peek().isdigit() else 1
        inverted = self.peek() == "'"
        if inverted:
            self.take()
        return Item(body, count, inverted)


def check_values(tokens, names):
    """Check the names and numbers used in a sequence."""
    for text, column in tokens:
        if text.startswith("$") and text not in names:
            raise CommandError(f"column {column}: unknown sequence {text}")
        if text.isdigit() and not 1 <= int(text) <= MAX_REPEAT:
            raise CommandError(f"column {column}: bad number {text}")


def invert(moves):
    return tuple(move[0] if move.endswith("'") else move + "'"
                 for move in reversed(moves))


def expand(node, names):
    """Write out a parsed sequence as a tuple of quarter moves.

    No part is longer than the whole, so it is right to give up as soon as
    any part is too long.
    """
    if isinstance(node, Token):
        return names[node.text] if node.text in names else (node.text,)

    if isinstance(node, Item):
        moves = expand(node.body, names)
        check_length(len(moves) * node.count)
        moves *= node.count
        return invert(moves) if node.inverted else moves

    if isinstance(node, Bracket):
        first = expand(node.first, names)
        second = expand(node.second, names)
        moves = first + second + invert(first)
        if node.is_commutator:
            moves += invert(second)
        check_length(len(moves))
        return moves

    moves = []
    for item in node.items:
        moves.extend(expand(item, names))
        check_length(len(moves))
    return tuple(moves)


def check_length(length):
    if length > MAX_MOVES:
        raise CommandError("too long")


# --------------------------------------------------------------------------
# Studying sequences

AXIS_LETTERS = ("UuEdDy", "RrMlLx", "FfSbBz")
AXIS_OF = {letter: axis for axis in AXIS_LETTERS for letter in axis}
SUFFIXES = {1: "", 2: "2", 3: "'"}


def simplify(moves):
    """Combine the moves of neighbours that turn around the same axis."""
    runs = []  # pairs of an axis and the quarters of each of its letters
    for move in moves:
        letter = move[0]
        axis = AXIS_OF[letter]
        if not runs or runs[-1][0] != axis:
            runs.append((axis, dict.fromkeys(axis, 0)))
        quarters = runs[-1][1]
        step = -1 if move.endswith("'") else 1
        quarters[letter] = (quarters[letter] + step) % 4
        if not any(quarters.values()):
            runs.pop()
    return [letter + SUFFIXES[count]
            for _, quarters in runs
            for letter, count in quarters.items() if count]


def sequence_order(moves):
    """How often the moves must be done until all stickers are back."""
    sources = apply_moves(IDENTITY, moves)
    order = 1
    seen = set()
    for start in IDENTITY:
        length = 0
        place = start
        while place not in seen:
            seen.add(place)
            place = sources[place]
            length += 1
        if length:
            order = lcm(order, length)
    return order


def piece_cycles(moves):
    """Describe where the moves carry the pieces, one text per cycle."""
    targets = inverse_permutation(apply_moves(IDENTITY, moves))
    cycles = []
    seen = set()
    for piece in PIECES:
        if piece in seen:
            continue
        start = place = piece[0]
        names = []
        while PIECE_AT[place] not in seen:
            seen.add(PIECE_AT[place])
            names.append(PLACE_NAMES[place])
            place = targets[place]
        if place != start:
            names += [">", PLACE_NAMES[place]]
        if len(names) > 1:
            cycles.append("(" + " ".join(names) + ")")
    return cycles


# --------------------------------------------------------------------------
# Solving

TURNS = [(face, face + suffix, (face + quarter,) * count)
         for face in FACES
         for suffix, quarter, count in (("", "", 1), ("2", "", 2),
                                        ("'", "'", 1))]


class Solver:
    """Finds shortest solutions with a table of all nearly solved cubes."""

    TABLE_DEPTH = 3

    def __init__(self):
        self.distances = {NEW_CUBE: 0}
        frontier = [NEW_CUBE]
        for distance in range(1, self.TABLE_DEPTH + 1):
            reached = []
            for state in frontier:
                for _, _, moves in TURNS:
                    after = apply_moves(state, moves)
                    if after not in self.distances:
                        self.distances[after] = distance
                        reached.append(after)
            frontier = reached

    def solve(self, state, max_turns):
        """Names of the turns of the first shortest solution, or None."""
        # Rename the colours so that the goal is always a new cube.
        face_of_colour = {state[place]: face
                          for face, place in MIDDLES.items()}
        state = tuple(face_of_colour[colour] for colour in state)
        for length in range(max_turns + 1):
            solution = self._search(state, length, None)
            if solution is not None:
                return solution
        return None

    def _search(self, state, length, last_face):
        """First solution of exactly this length; no shorter one exists."""
        if (length <= self.TABLE_DEPTH
                and self.distances.get(state) != length):
            return None
        if length == 0:
            return []
        for face, name, moves in TURNS:
            if face != last_face:
                rest = self._search(apply_moves(state, moves), length - 1,
                                    face)
                if rest is not None:
                    return [name] + rest
        return None


# --------------------------------------------------------------------------
# Checking painted cubes


def possible_middles():
    """The colours of the middles for all ways to hold a new cube."""
    found = set()
    waiting = [NEW_CUBE]
    while waiting:
        state = waiting.pop()
        middles = tuple(state[MIDDLES[face]] for face in FACES)
        if middles not in found:
            found.add(middles)
            waiting += [apply_moves(state, turn) for turn in "xy"]
    return found


def turned(items, count):
    return items[count:] + items[:count]


def identify_pieces(state, solved, places):
    """Find out which piece is at each of the places, and how it lies.

    Returns two dicts: from place to the home of the piece there, and from
    place to the number of steps from its naming sticker place to the place
    of the naming sticker of the piece.
    """
    looks = {}
    for home in places:
        colours = tuple(solved[i] for i in home)
        for steps in range(len(home)):
            # The naming sticker lies "steps" places further on.
            looks[turned(colours, len(home) - steps)] = (home, steps)

    homes = {}
    twists = {}
    place_of = {}
    for place in places:
        name = PLACE_NAMES[place[0]]
        look = looks.get(tuple(state[i] for i in place))
        if look is None:
            raise CommandError(f"impossible piece at {name}")
        home, steps = look
        if home in place_of:
            earlier = PLACE_NAMES[place_of[home][0]]
            raise CommandError(f"piece at {name} is also at {earlier}")
        place_of[home] = place
        homes[place] = home
        twists[place] = steps
    return homes, twists


def swaps_needed(homes):
    """Number of swaps of two pieces that bring all pieces home."""
    swaps = len(homes)
    seen = set()
    for start in homes:
        if start not in seen:
            swaps -= 1
            place = start
            while place not in seen:
                seen.add(place)
                place = homes[place]
    return swaps


def check_painted(stickers):
    """Raise an error unless the stickers are a cube that can be solved."""
    if not re.fullmatch(f"[{FACES}]{{{len(STICKERS)}}}", stickers):
        raise CommandError("malformed cube")
    for face in FACES:
        count = stickers.count(face)
        if count != 9:
            raise CommandError(f"{count} stickers of {face}")
    middles = tuple(stickers[MIDDLES[face]] for face in FACES)
    if middles not in possible_middles():
        raise CommandError("impossible middles")

    colour_of_face = dict(zip(FACES, middles))
    solved = [colour_of_face[face] for face in NEW_CUBE]
    edge_homes, flips = identify_pieces(stickers, solved, EDGES)
    corner_homes, twists = identify_pieces(stickers, solved, CORNERS)

    problems = []
    if sum(twists.values()) % 3:
        problems.append("a corner is twisted")
    if sum(flips.values()) % 2:
        problems.append("an edge is flipped")
    if (swaps_needed(edge_homes) + swaps_needed(corner_homes)) % 2:
        problems.append("two pieces are swapped")
    if problems:
        raise CommandError("cannot be solved: " + ", ".join(problems))


# --------------------------------------------------------------------------
# Commands


class Workshop:
    """The cube, its history and the named sequences."""

    def __init__(self):
        self.state = NEW_CUBE
        self.history = []
        self.names = {}
        self.solver = None
        self.sequence_commands = {
            "turn": self.turn,
            "simplify": self.simplify,
            "order": self.order,
            "cycles": self.cycles,
        }
        # Commands with plain fields, and how many of them
        self.field_commands = {
            "solve": (self.solve, 1),
            "paint": (self.paint, 1),
            "new": (self.new, 0),
            "undo": (self.undo, 0),
            "show": (self.show, 0),
            "status": (self.status, 0),
        }

    def execute(self, line):
        """Carry out the command in a line; returns the lines to print."""
        word, *fields = line.split()
        rest_start = line.index(word) + len(word)
        if word == "name":
            self.define(tokenize(line, rest_start))
            return []
        if word in self.sequence_commands:
            tokens = tokenize(line, rest_start)
            sequence = Parser(tokens).whole_sequence()
            check_values(tokens, self.names)
            moves = expand(sequence, self.names)
            return self.sequence_commands[word](moves) or []
        if word in self.field_commands:
            command, field_count = self.field_commands[word]
            if len(fields) != field_count:
                raise CommandError("wrong number of fields")
            return command(*fields) or []
        raise CommandError(f"unknown command {word}")

    def define(self, tokens):
        parser = Parser(tokens)
        name = parser.definition_name()
        value_tokens = tokens[parser.position:]
        sequence = parser.whole_sequence()
        check_values(value_tokens, self.names)
        self.names[name] = expand(sequence, self.names)

    def replace_state(self, state):
        self.history.append(self.state)
        self.state = state

    def turn(self, moves):
        self.replace_state(apply_moves(self.state, moves))

    def simplify(self, moves):
        result = simplify(moves)
        if not result:
            return ["0 moves"]
        return [f"{len(result)} moves: " + " ".join(result)]

    def order(self, moves):
        return [f"order {sequence_order(moves)}"]

    def cycles(self, moves):
        return [" ".join(piece_cycles(moves)) or "nothing moves"]

    def solve(self, field):
        if not re.fullmatch("[0-9]+", field) or not 1 <= int(field) <= MAX_TURNS:
            raise CommandError(f"bad field {field}")
        max_turns = int(field)
        if self.solver is None:
            self.solver = Solver()
        solution = self.solver.solve(self.state, max_turns)
        if solution is None:
            return [f"no solution within {max_turns} turns"]
        if not solution:
            return ["already solved"]
        return ["solution: " + " ".join(solution)]

    def paint(self, stickers):
        check_painted(stickers)
        self.replace_state(tuple(stickers))

    def new(self):
        self.replace_state(NEW_CUBE)

    def undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        self.state = self.history.pop()

    def show(self):
        text = "".join(self.state)
        upper = ["   " + text[i:i + 3] for i in range(0, 9, 3)]
        belt = [text[i:i + 12] for i in range(9, 45, 12)]
        lower = ["   " + text[i:i + 3] for i in range(45, 54, 3)]
        return upper + belt + lower

    def status(self):
        faces = sum(len({self.state[i] for i in places}) == 1
                    for places in FACE_PLACES.values())
        if faces == len(FACES):
            return ["solved"]
        return [f"edges {self.count_right(EDGES)} of {len(EDGES)}, "
                f"corners {self.count_right(CORNERS)} of {len(CORNERS)}, "
                f"faces {faces} of {len(FACES)}"]

    def count_right(self, pieces):
        """Count the pieces that match the middles of their faces."""
        return sum(all(self.state[i] == self.state[MIDDLES[NEW_CUBE[i]]]
                       for i in piece)
                   for piece in pieces)


def main():
    # Sequences may be nested deeply and hold numbers of any length.
    sys.setrecursionlimit(1_000_000)
    sys.set_int_max_str_digits(0)

    workshop = Workshop()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = workshop.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
