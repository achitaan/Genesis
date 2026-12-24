"""Theatre fly system: balance counterweighted battens and run cue sheets."""

import sys

BRICK_WEIGHTS = (12, 6, 3)  # kg, largest first
MAX_IMBALANCE = 4  # kg a flyman can hold safely
GRID_HEIGHT = 15.0
MAX_SPEED = 1.5  # metres per second


class RigError(Exception):
    pass


class Piece:
    def __init__(self, name, weight, height):
        self.name = name
        self.weight = weight
        self.height = height


class LineSet:
    """One batten with its counterweight arbor.

    Heights are measured from the stage floor to the batten; anything hung
    below it occupies the space from (height - drop) upward.
    """

    def __init__(self, number, depth, limit):
        self.number = number
        self.depth = depth
        self.limit = limit
        self.batten_weight = 18
        self.pieces = []
        self.bricks = {w: 0 for w in BRICK_WEIGHTS}
        self.position = GRID_HEIGHT
        self.locked = False

    @property
    def load(self):
        return self.batten_weight + sum(p.weight for p in self.pieces)

    @property
    def counterweight(self):
        return sum(w * n for w, n in self.bricks.items())

    @property
    def imbalance(self):
        return self.load - self.counterweight

    @property
    def drop(self):
        return max((p.height for p in self.pieces), default=0.0)

    @property
    def bottom(self):
        return self.position - self.drop

    def plan_bricks(self):
        """Brick changes that bring the arbor as close to the load as possible."""
        remaining = round(self.load / BRICK_WEIGHTS[-1]) * BRICK_WEIGHTS[-1]
        target = {}
        for weight in BRICK_WEIGHTS:
            target[weight], remaining = divmod(remaining, weight)
        return {w: target[w] - self.bricks[w] for w in BRICK_WEIGHTS}


class Stage:
    def __init__(self):
        self.sets = {}
        self.stock = {12: 30, 6: 12, 3: 8}
        self.clock = 0.0
        self.log = []

    def line_set(self, text):
        number = to_int(text)
        if number not in self.sets:
            raise RigError(f"no line set {number}")
        return self.sets[number]

    def add_set(self, number, depth, limit):
        number, depth = to_int(number), to_float(depth)
        if number in self.sets:
            raise RigError(f"line set {number} already installed")
        for other in self.sets.values():
            if abs(other.depth - depth) < 0.2:
                raise RigError(f"too close to line set {other.number}")
        rail = LineSet(number, depth, to_int(limit))
        self.load_arbor(rail)  # a new set arrives balanced for its bare batten
        self.sets[number] = rail
        return f"set {number} installed at {depth:g} m upstage"

    def hang(self, number, name, weight, height):
        rail = self.line_set(number)
        piece = Piece(name, to_int(weight), to_float(height))
        self.require_loading_position(rail)
        if any(p.name == name for r in self.sets.values() for p in r.pieces):
            raise RigError(f"{name} is already hung")
        if rail.load + piece.weight > rail.limit:
            raise RigError(f"set {rail.number} limit is {rail.limit} kg, "
                           f"would be {rail.load + piece.weight} kg")
        rail.pieces.append(piece)
        rail.locked = True
        return f"hung {name} on set {rail.number}; out of balance {rail.imbalance:+d} kg"

    def strike(self, number, name):
        rail = self.line_set(number)
        self.require_loading_position(rail)
        for piece in rail.pieces:
            if piece.name == name:
                rail.pieces.remove(piece)
                rail.locked = True
                return f"struck {name}; out of balance {rail.imbalance:+d} kg"
        raise RigError(f"{name} is not on set {rail.number}")

    def require_loading_position(self, rail):
        if rail.position > 1.5 + rail.drop:
            raise RigError(f"bring set {rail.number} in to load it "
                           f"(it is at {rail.position:g} m)")

    def balance(self, number):
        rail = self.line_set(number)
        changes = self.load_arbor(rail)
        moves = ", ".join(f"{count:+d} x {w}kg" for w, count in changes.items() if count)
        return f"balanced set {rail.number}: {moves or 'no change'}"

    def load_arbor(self, rail):
        changes = rail.plan_bricks()
        for weight, count in changes.items():
            if count > self.stock[weight]:
                raise RigError(f"only {self.stock[weight]} x {weight} kg bricks left")
        for weight, count in changes.items():
            self.stock[weight] -= count
            rail.bricks[weight] += count
        rail.locked = abs(rail.imbalance) > MAX_IMBALANCE
        return changes

    def fly(self, number, height, seconds):
        rail = self.line_set(number)
        height, seconds = to_float(height), to_float(seconds)
        duration = self.check_move(rail, height, seconds)
        start, rail.position = rail.position, height
        self.clock += duration
        verb = "in" if height < start else "out"
        return f"set {rail.number} flew {verb} to {height:g} m in {seconds:g} s"

    def check_move(self, rail, height, seconds):
        if rail.locked or abs(rail.imbalance) > MAX_IMBALANCE:
            raise RigError(f"set {rail.number} is out of balance "
                           f"({rail.imbalance:+d} kg), rope lock on")
        if not rail.drop <= height <= GRID_HEIGHT:
            raise RigError(f"height must be {rail.drop:g}..{GRID_HEIGHT:g} m")
        if seconds <= 0:
            raise RigError("a move needs a positive time")
        speed = abs(height - rail.position) / seconds
        if speed > MAX_SPEED:
            raise RigError(f"too fast: {speed:.1f} m/s")
        self.check_fouling(rail, height)
        return seconds

    def check_fouling(self, rail, height):
        """Refuse moves that would sweep past a close neighbour."""
        low, high = sorted((rail.position, height))
        swept_bottom = low - rail.drop
        for other in self.sets.values():
            if other is rail or abs(other.depth - rail.depth) >= 0.3:
                continue
            if swept_bottom < other.position and other.bottom < high:
                raise RigError(f"would foul set {other.number}")

    def cue(self, name, moves):
        """Run several moves together: all are checked before any happens."""
        planned = []
        for move in moves:
            parts = move.split(":")
            if len(parts) != 3:
                raise RigError(f"cue {name}: bad move '{move}'")
            rail = self.line_set(parts[0])
            height, seconds = to_float(parts[1]), to_float(parts[2])
            if any(rail is p[0] for p in planned):
                raise RigError(f"cue {name}: set {rail.number} moves twice")
            self.check_move(rail, height, seconds)
            planned.append((rail, height, seconds))
        if not planned:
            raise RigError(f"cue {name} has no moves")
        for rail, height, _ in planned:
            rail.position = height
        length = max(seconds for _, _, seconds in planned)
        self.clock += length
        self.log.append((name, len(planned), self.clock))
        return f"cue {name}: {len(planned)} move(s), {length:g} s"

    def plot(self):
        lines = ["set  depth   load  cwt  height  hanging"]
        for rail in sorted(self.sets.values(), key=lambda r: r.depth):
            names = ", ".join(p.name for p in rail.pieces) or "-"
            flag = " LOCKED" if rail.locked else ""
            lines.append(f"{rail.number:>3}  {rail.depth:5.1f}  {rail.load:5}  "
                         f"{rail.counterweight:3}  {rail.position:6.1f}  {names}{flag}")
        stock = " ".join(f"{w}kg:{n}" for w, n in self.stock.items())
        lines.append(f"brick stock {stock}")
        return "\n".join(lines)


def to_int(text):
    try:
        value = int(text)
    except ValueError:
        raise RigError(f"'{text}' is not an integer") from None
    if value < 0:
        raise RigError("negative values are not allowed")
    return value


def to_float(text):
    try:
        value = float(text)
    except ValueError:
        raise RigError(f"'{text}' is not a number") from None
    if not 0 <= value < 10000:
        raise RigError(f"'{text}' is out of range")
    return value


def dispatch(stage, words):
    match words:
        case ["set", number, depth, limit]:
            return stage.add_set(number, depth, limit)
        case ["hang", number, name, weight, height]:
            return stage.hang(number, name, weight, height)
        case ["strike", number, name]:
            return stage.strike(number, name)
        case ["balance", number]:
            return stage.balance(number)
        case ["fly", number, height, seconds]:
            return stage.fly(number, height, seconds)
        case ["cue", name, *moves]:
            return stage.cue(name, moves)
        case ["plot"]:
            return stage.plot()
        case _:
            raise RigError(f"unrecognised instruction: {' '.join(words)}")


def main():
    stage = Stage()
    errors = 0
    for number, line in enumerate(sys.stdin, 1):
        words = line.split("#")[0].split()
        if not words:
            continue
        try:
            print(dispatch(stage, words))
        except RigError as error:
            errors += 1
            print(f"[{number}] {error}")
    print(f"--- {len(stage.log)} cue(s) run, {stage.clock:g} s of flying, "
          f"{errors} refusal(s)")
    for name, count, finished in stage.log:
        print(f"  {name}: {count} move(s), done at {finished:g} s")


if __name__ == "__main__":
    main()
