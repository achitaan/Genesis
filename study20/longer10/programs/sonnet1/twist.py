#!/usr/bin/env python3
"""Turn a magic cube and study sequences of moves (commands are read from stdin)."""

import re
import sys
from math import lcm
from operator import itemgetter

FACES = "URFDLB"
MAX_LENGTH = 10000
MAX_SOLVE = 6


class CommandError(Exception):
    """A command that cannot be carried out; the message is what gets printed."""


# --------------------------------------------------------------------------
# Geometry: x points to R, y to U, z to F.

NORMALS = {"U": (0, 1, 0), "R": (1, 0, 0), "F": (0, 0, 1),
           "D": (0, -1, 0), "L": (-1, 0, 0), "B": (0, 0, -1)}
FACE_OF_NORMAL = {normal: face for face, normal in NORMALS.items()}


def dot(a, b):
    return sum(p * q for p, q in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def build_stickers():
    """All (position, normal) pairs in the order in which `show` prints them."""
    face_cell = {
        "U": lambda r, c: (c - 1, 1, r - 1),
        "L": lambda r, c: (-1, 1 - r, c - 1),
        "F": lambda r, c: (c - 1, 1 - r, 1),
        "R": lambda r, c: (1, 1 - r, 1 - c),
        "B": lambda r, c: (1 - c, 1 - r, -1),
        "D": lambda r, c: (c - 1, -1, 1 - r),
    }
    order = [("U", r, c) for r in range(3) for c in range(3)]
    order += [(f, r, c) for r in range(3) for f in "LFRB" for c in range(3)]
    order += [("D", r, c) for r in range(3) for c in range(3)]
    return [(face_cell[f](r, c), NORMALS[f]) for f, r, c in order]


STICKERS = build_stickers()
INDEX = {sticker: i for i, sticker in enumerate(STICKERS)}
STICKER_FACE = [FACE_OF_NORMAL[normal] for _, normal in STICKERS]
CENTRE_OF_FACE = {STICKER_FACE[i]: i for i, (pos, normal) in enumerate(STICKERS)
                  if pos == normal}
SOLVED = "".join(STICKER_FACE)

# A permutation p lists for every place the place its new sticker comes from.
IDENTITY = tuple(range(54))


def compose(first, then):
    """The permutation that does `first` and afterwards `then`."""
    return tuple(first[i] for i in then)


def invert(perm):
    result = [0] * len(perm)
    for target, source in enumerate(perm):
        result[source] = target
    return tuple(result)


def rotation(face, layers):
    """A clockwise quarter turn, seen from `face`, of the given layers.

    A layer is the value of `position . axis`: 1 is the face, 0 the middle.
    """
    axis = NORMALS[face]

    def rotate(v):
        along = dot(axis, v)
        return tuple(along * a - c for a, c in zip(axis, cross(axis, v)))

    perm = list(IDENTITY)
    for source, (pos, normal) in enumerate(STICKERS):
        if dot(pos, axis) in layers:
            perm[INDEX[rotate(pos), rotate(normal)]] = source
    return tuple(perm)


def build_moves():
    moves = {}
    for face in FACES:
        moves[face] = rotation(face, {1})
        moves[face.lower()] = rotation(face, {0, 1})
    for letter, face in zip("MES", "LDF"):
        moves[letter] = rotation(face, {0})
    for letter, face in zip("xyz", "RUF"):
        moves[letter] = rotation(face, {-1, 0, 1})
    return moves


MOVES = build_moves()
INVERSE_MOVES = {letter: invert(perm) for letter, perm in MOVES.items()}

# --------------------------------------------------------------------------
# Pieces.


def sticker_name(index):
    position, _ = STICKERS[index]
    others = [f for f in FACES
              if f != STICKER_FACE[index] and dot(NORMALS[f], position) == 1]
    return STICKER_FACE[index] + "".join(others)


NAMES = [sticker_name(i) for i in range(54)]
NAMED = {name: i for i, name in enumerate(NAMES)}


def piece_stickers(name):
    """The stickers of a piece place, the named one first.

    Corners are listed with the same handedness everywhere, so that a piece can
    only show cyclic shifts of its colours.
    """
    first = NAMED[name]
    position = STICKERS[first][0]
    rest = [i for i in range(54) if STICKERS[i][0] == position and i != first]
    if len(rest) == 2:
        a, b, c = (STICKERS[i][1] for i in (first, *rest))
        if dot(cross(a, b), c) > 0:
            rest.reverse()
    return (first, *rest)


CENTRE_PLACES = list("URFDLB")
EDGE_PLACES = "UR UF UL UB RF RD RB FD FL DL DB LB".split()
CORNER_PLACES = "URF URB UFL ULB RFD RDB FDL DLB".split()
PIECES = {name: piece_stickers(name)
          for name in CENTRE_PLACES + EDGE_PLACES + CORNER_PLACES}
PIECE_OF_STICKER = {i: name for name, places in PIECES.items() for i in places}

# --------------------------------------------------------------------------
# Sequences of moves.


class Node:
    """Part of a sequence, kept unexpanded until its total length is known."""

    def __init__(self, length):
        self.length = min(length, MAX_LENGTH + 1)


class Leaf(Node):
    def __init__(self, moves):
        super().__init__(len(moves))
        self.moves = moves  # tuple of (letter, +1 or -1)


class Concat(Node):
    def __init__(self, parts):
        super().__init__(sum(part.length for part in parts))
        self.parts = parts


class Inverse(Node):
    def __init__(self, inner):
        super().__init__(inner.length)
        self.inner = inner


class Repeat(Node):
    def __init__(self, inner, times):
        super().__init__(inner.length * times)
        self.inner = inner
        self.times = times


def concat(parts):
    return parts[0] if len(parts) == 1 else Concat(parts)


def expand(root):
    """Write a sequence out in full (without recursion)."""
    moves = []
    stack = [(root, False)]
    while stack:
        node, inverted = stack.pop()
        if isinstance(node, Leaf):
            if inverted:
                moves.extend((m, -d) for m, d in reversed(node.moves))
            else:
                moves.extend(node.moves)
        elif isinstance(node, Inverse):
            stack.append((node.inner, not inverted))
        elif isinstance(node, Repeat):
            stack.extend([(node.inner, inverted)] * node.times)
        else:
            parts = node.parts if inverted else reversed(node.parts)
            stack.extend((part, inverted) for part in parts)
    return tuple(moves)


def permutation_of(moves):
    perm = IDENTITY
    for letter, direction in moves:
        perm = compose(perm, (MOVES if direction > 0 else INVERSE_MOVES)[letter])
    return perm


TOKEN = re.compile(r"(?P<move>[URFDLBurfdlbMESxyz])|(?P<name>\$[a-z]+)"
                   r"|(?P<number>[0-9]+)|(?P<sign>['()\[\],:=])")


def tokenize(line, start):
    """Cut line[start:] into (kind, text, column) triples."""
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN.match(line, pos)
        if not match:
            raise CommandError(f"column {pos + 1}: unexpected character {line[pos]}")
        kind = match.lastgroup
        text = match.group()
        tokens.append((text if kind == "sign" else kind, text, pos + 1))
        pos = match.end()
    return tokens


class SequenceParser:
    """Parses the tokens of one command; uses a stack so nesting is unlimited."""

    def __init__(self, tokens, names):
        self.tokens = tokens
        self.pos = 0
        self.names = names
        self.semantic_error = None

    def peek(self):
        return self.tokens[self.pos][0] if self.pos < len(self.tokens) else None

    def take(self, kind=None):
        if self.pos >= len(self.tokens):
            raise CommandError("unexpected end of line")
        token = self.tokens[self.pos]
        if kind is not None and token[0] != kind:
            self.unexpected(token)
        self.pos += 1
        return token

    @staticmethod
    def unexpected(token):
        raise CommandError(f"column {token[2]}: unexpected {token[1]}")

    def complain(self, column, message):
        if self.semantic_error is None:
            self.semantic_error = f"column {column}: {message}"

    def parse(self):
        """Parse the remaining tokens as a SEQ and return its moves."""
        # A frame is (closing tokens, items so far, bracket data).
        stack = [((None,), [], None)]
        while True:
            closers, items, bracket = stack[-1]
            if items and self.peek() in closers:
                if len(stack) == 1:
                    break
                sign = self.take()[0]
                stack.pop()
                body = concat(items)
                if sign in (",", ":"):
                    stack.append((("]",), [], (sign, body)))
                    continue
                if sign == "]":
                    body = self.combine(bracket, body)
                stack[-1][1].append(self.suffix(body))
                continue
            kind, text, column = self.take()
            if kind == "move":
                stack[-1][1].append(self.suffix(Leaf(((text, 1),))))
            elif kind == "name":
                if text[1:] not in self.names:
                    self.complain(column, f"unknown sequence {text}")
                stack[-1][1].append(self.suffix(Leaf(self.names.get(text[1:], ()))))
            elif kind == "(":
                stack.append(((")",), [], None))
            elif kind == "[":
                stack.append(((",", ":"), [], None))
            else:
                self.unexpected((kind, text, column))
        if self.peek() is not None:
            self.unexpected(self.tokens[self.pos])
        if self.semantic_error:
            raise CommandError(self.semantic_error)
        root = concat(stack[0][1])
        if root.length > MAX_LENGTH:
            raise CommandError("too long")
        return expand(root)

    @staticmethod
    def combine(bracket, second):
        sign, first = bracket
        parts = [first, second, Inverse(first)]
        if sign == ",":
            parts.append(Inverse(second))
        return Concat(parts)

    def suffix(self, item):
        """Apply an optional number and an optional ' to an item."""
        if self.peek() == "number":
            _, text, column = self.take()
            digits = text.lstrip("0")
            if digits and len(digits) <= 3:
                if int(digits) > 1:
                    item = Repeat(item, int(digits))
            else:
                self.complain(column, f"bad number {text}")
        if self.peek() == "'":
            self.take()
            item = Inverse(item)
        return item


# --------------------------------------------------------------------------
# Studying sequences.

AXIS_GROUPS = ("UuEdDy", "RrMlLx", "FfSbBz")
AXIS_OF = {letter: group for group in AXIS_GROUPS for letter in group}
SUFFIXES = {1: "", 2: "2", 3: "'"}


def simplify(moves):
    runs = []  # (letter group, {letter: quarters mod 4})
    for letter, direction in moves:
        group = AXIS_OF[letter]
        if not runs or runs[-1][0] != group:
            runs.append((group, {}))
        counts = runs[-1][1]
        counts[letter] = (counts.get(letter, 0) + direction) % 4
        if not counts[letter]:
            del counts[letter]
        if not counts:
            runs.pop()
    words = [letter + SUFFIXES[counts[letter]]
             for group, counts in runs for letter in group if letter in counts]
    return f"{len(words)} moves" + (": " + " ".join(words) if words else "")


def destinations(moves):
    """For every sticker place, where the sequence carries its sticker."""
    return invert(permutation_of(moves))


def order_of(moves):
    target = destinations(moves)
    seen = set()
    order = 1
    for start in range(54):
        length = 0
        i = start
        while i not in seen:
            seen.add(i)
            length += 1
            i = target[i]
        if length:
            order = lcm(order, length)
    return order


def describe_cycles(moves):
    target = destinations(moves)
    done = set()
    cycles = []
    for piece, places in PIECES.items():
        if piece in done:
            continue
        start = places[0]
        visited = [start]
        current = target[start]
        done.add(piece)
        while PIECE_OF_STICKER[current] != piece:
            done.add(PIECE_OF_STICKER[current])
            visited.append(current)
            current = target[current]
        text = " ".join(NAMES[i] for i in visited)
        if current != start:
            text += " > " + NAMES[current]
        elif len(visited) == 1:
            continue
        cycles.append(f"({text})")
    return " ".join(cycles) or "nothing moves"


# --------------------------------------------------------------------------
# Solving: meet in the middle between the cube and the solved cube.


def face_turns():
    """The 18 turns, in the order that decides between shortest solutions."""
    turns = []
    for face in FACES:
        quarter = MOVES[face]
        half = compose(quarter, quarter)
        for suffix, perm in (("", quarter), ("2", half),
                             ("'", compose(half, quarter))):
            turns.append((face + suffix, itemgetter(*perm)))
    return turns


class Solver:
    BACK_DEPTH = 3
    TURNS = face_turns()

    def __init__(self):
        self._distance = None

    def distances(self):
        """Distance to the solved cube of all states up to BACK_DEPTH turns."""
        if self._distance is None:
            distance = {tuple(SOLVED): 0}
            frontier = [tuple(SOLVED)]
            for depth in range(1, self.BACK_DEPTH + 1):
                following = []
                for state in frontier:
                    for _, turn in self.TURNS:
                        new = turn(state)
                        if new not in distance:
                            distance[new] = depth
                            following.append(new)
                frontier = following
            self._distance = distance
        return self._distance

    def finish(self, state):
        """The first shortest way from a state of the table to the solved cube."""
        distance = self.distances()
        path = []
        for remaining in range(distance[state] - 1, -1, -1):
            for name, turn in self.TURNS:
                new = turn(state)
                if distance.get(new) == remaining:
                    path.append(name)
                    state = new
                    break
        return path

    def solve(self, state, limit):
        """Turn names that solve `state` (centres in place), or None."""
        distance = self.distances()
        state = tuple(state)
        if state in distance:
            path = self.finish(state)
            return path if len(path) <= limit else None
        # Ordered by the first turn sequence that reaches each state.
        layer = {state: []}
        for _ in range(limit - self.BACK_DEPTH):
            following = {}
            for current, path in layer.items():
                for name, turn in self.TURNS:
                    if path and path[-1][0] == name[0]:
                        continue
                    new = turn(current)
                    if new not in following:
                        following[new] = path + [name]
            layer = following
            for current, path in layer.items():
                if distance.get(current) == self.BACK_DEPTH:
                    return path + self.finish(current)
        return None


# --------------------------------------------------------------------------
# Painting.


def centre_arrangements():
    """The middle colours of all 24 ways to hold a new cube."""
    states = {SOLVED}
    frontier = [SOLVED]
    while frontier:
        state = frontier.pop()
        for letter in "xyz":
            new = "".join(state[i] for i in MOVES[letter])
            if new not in states:
                states.add(new)
                frontier.append(new)
    return {tuple(state[CENTRE_OF_FACE[f]] for f in FACES) for state in states}


ARRANGEMENTS = centre_arrangements()


def is_odd_permutation(mapping):
    seen = set()
    odd = False
    for start in mapping:
        length = 0
        while start not in seen:
            seen.add(start)
            start = mapping[start]
            length += 1
        if length and length % 2 == 0:
            odd = not odd
    return odd


def locate_pieces(cube, solved, places):
    """Which piece is at each place and how far it is turned."""
    pieces = {}
    for name in places:
        colours = tuple(solved[i] for i in PIECES[name])
        for shift in range(len(colours)):
            # The reference sticker lies `shift` steps behind the reference place.
            shown = colours[-shift:] + colours[:-shift] if shift else colours
            pieces[shown] = (name, shift)
    found = {}
    taken = {}
    for name in places:
        shown = tuple(cube[i] for i in PIECES[name])
        if shown not in pieces:
            raise CommandError(f"impossible piece at {name}")
        piece, shift = pieces[shown]
        if piece in taken:
            raise CommandError(f"piece at {name} is also at {taken[piece]}")
        taken[piece] = name
        found[name] = (piece, shift)
    return found


def check_painting(cube):
    if len(cube) != 54 or any(colour not in FACES for colour in cube):
        raise CommandError("malformed cube")
    for colour in FACES:
        if cube.count(colour) != 9:
            raise CommandError(f"{cube.count(colour)} stickers of {colour}")
    if tuple(cube[CENTRE_OF_FACE[f]] for f in FACES) not in ARRANGEMENTS:
        raise CommandError("impossible middles")
    solved = [cube[CENTRE_OF_FACE[face]] for face in STICKER_FACE]
    # Edges first, then corners, as the errors are reported in this order.
    edges = locate_pieces(cube, solved, EDGE_PLACES)
    corners = locate_pieces(cube, solved, CORNER_PLACES)

    problems = []
    if sum(shift for _, shift in corners.values()) % 3:
        problems.append("a corner is twisted")
    if sum(shift for _, shift in edges.values()) % 2:
        problems.append("an edge is flipped")
    odd = [is_odd_permutation({place: piece for place, (piece, _) in group.items()})
           for group in (edges, corners)]
    if odd[0] != odd[1]:
        problems.append("two pieces are swapped")
    if problems:
        raise CommandError("cannot be solved: " + ", ".join(problems))


# --------------------------------------------------------------------------
# Commands.


class Session:
    SEQUENCE_COMMANDS = ("name", "turn", "simplify", "order", "cycles")
    PLAIN_COMMANDS = {"solve": 1, "paint": 1, "new": 0, "undo": 0,
                      "show": 0, "status": 0}

    def __init__(self):
        self.cube = SOLVED
        self.history = []
        self.names = {}
        self.solver = Solver()

    def execute(self, line):
        """Run one command line; return the lines to print."""
        word = line.split()[0]
        if word in self.SEQUENCE_COMMANDS:
            start = line.index(word) + len(word)
            return self.sequence_command(word, tokenize(line, start))
        if word not in self.PLAIN_COMMANDS:
            raise CommandError(f"unknown command {word}")
        fields = line.split()[1:]
        if len(fields) != self.PLAIN_COMMANDS[word]:
            raise CommandError("wrong number of fields")
        return getattr(self, "do_" + word)(*fields)

    def sequence_command(self, word, tokens):
        parser = SequenceParser(tokens, self.names)
        if word == "name":
            name = parser.take("name")[1][1:]
            parser.take("=")
            self.names[name] = parser.parse()
            return []
        moves = parser.parse()
        if word == "turn":
            perm = permutation_of(moves)
            self.change("".join(self.cube[i] for i in perm))
            return []
        if word == "simplify":
            return [simplify(moves)]
        if word == "order":
            return [f"order {order_of(moves)}"]
        return [describe_cycles(moves)]

    def change(self, cube):
        self.history.append(self.cube)
        self.cube = cube

    def centre(self, sticker):
        return self.cube[CENTRE_OF_FACE[STICKER_FACE[sticker]]]

    def uniform_faces(self):
        return sum(
            all(self.cube[i] == self.cube[CENTRE_OF_FACE[face]]
                for i in range(54) if STICKER_FACE[i] == face)
            for face in FACES)

    def do_solve(self, field):
        digits = field.lstrip("0")
        if not re.fullmatch("[0-9]+", field) or len(digits) != 1 \
                or not 1 <= int(digits) <= MAX_SOLVE:
            raise CommandError(f"bad field {field}")
        if self.uniform_faces() == 6:
            return ["already solved"]
        # Rename the colours so that every middle has the letter of its face.
        renaming = str.maketrans(
            "".join(self.cube[CENTRE_OF_FACE[f]] for f in FACES), FACES)
        path = self.solver.solve(self.cube.translate(renaming), int(digits))
        if path is None:
            return [f"no solution within {int(digits)} turns"]
        return ["solution: " + " ".join(path)]

    def do_paint(self, stickers):
        check_painting(stickers)
        self.change(stickers)
        return []

    def do_new(self):
        self.change(SOLVED)
        return []

    def do_undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        self.cube = self.history.pop()
        return []

    def do_show(self):
        c = self.cube
        upper = ["   " + c[i:i + 3] for i in range(0, 9, 3)]
        middle = [c[i:i + 12] for i in range(9, 45, 12)]
        lower = ["   " + c[i:i + 3] for i in range(45, 54, 3)]
        return upper + middle + lower

    def do_status(self):
        faces = self.uniform_faces()
        if faces == 6:
            return ["solved"]
        edges, corners = (
            sum(all(self.cube[i] == self.centre(i) for i in PIECES[name])
                for name in places)
            for places in (EDGE_PLACES, CORNER_PLACES))
        return [f"edges {edges} of 12, corners {corners} of 8, faces {faces} of 6"]


def main():
    session = Session()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        try:
            for output in session.execute(line):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
