"""A small modular synthesizer rendered to text.

A patch is a set of modules joined by cables. The program renders the patch
sample by sample and describes any signal with statistics or a drawing.

    rate HZ                             samples per second (default 1000)
    module NAME KIND [PARAM=VALUE ...]  add a module
    set NAME PARAM=VALUE ...            change parameters
    patch FROM -> NAME.INPUT            connect an output to an input
    unpatch NAME.INPUT                  pull the cable out of an input
    notes NAME START+LENGTH ...         gate times in milliseconds for a 'gate' module
    order                               the order in which modules are computed
    measure NAME MS                     peak, RMS and pitch of a module's output
    scope NAME MS [COLUMNS]             draw the waveform
    kinds                               list module kinds with inputs and parameters

Cables may form a loop only if it passes through a 'delay' module.
"""

import math
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar

DEFAULT_RATE = 1000
MAX_SAMPLES = 100_000
SCOPE_ROWS = 9
SHADES = {"empty": " ", "axis": "-", "line": "*"}


class PatchError(Exception):
    """A patch that cannot be built or rendered."""


@dataclass(frozen=True)
class Range:
    """Default and limits of a module parameter."""

    default: float
    low: float
    high: float


# --- modules ---------------------------------------------------------------


class Module(ABC):
    """Base class. Subclasses declare their sockets and compute one sample."""

    KIND: ClassVar[str]
    INPUTS: ClassVar[tuple[str, ...]] = ()
    PARAMS: ClassVar[dict[str, Range]] = {}
    # True when the output depends only on earlier input, so it may close a loop.
    BREAKS_LOOPS: ClassVar[bool] = False

    registry: ClassVar[dict[str, type["Module"]]] = {}

    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        Module.registry[cls.KIND] = cls

    def __init__(self, name: str) -> None:
        self.name = name
        self.params = {param: limits.default for param, limits in self.PARAMS.items()}
        self.cables: dict[str, Module] = {}
        self.output = 0.0

    def configure(self, settings: dict[str, float]) -> None:
        for param, value in settings.items():
            if param not in self.PARAMS:
                raise PatchError(f"{self.KIND} has no parameter '{param}'")
            limits = self.PARAMS[param]
            if not limits.low <= value <= limits.high:
                raise PatchError(f"{param} must be between {limits.low:g} and {limits.high:g}")
        self.params.update(settings)

    def input(self, socket: str, default: float = 0.0) -> float:
        source = self.cables.get(socket)
        return default if source is None else source.output

    def start(self, rate: int) -> None:
        """Prepare for rendering from time zero."""
        self.rate = rate
        self.output = 0.0

    @abstractmethod
    def compute(self, index: int) -> float:
        """The output for sample number `index`."""

    def finish_sample(self) -> None:
        """Called after every module has computed the current sample."""


class Oscillator(Module):
    """Common phase handling; `fm` shifts the frequency by up to `depth` Hz."""

    KIND = "sine"
    INPUTS = ("fm",)
    PARAMS = {"freq": Range(10, 0.01, 20000), "depth": Range(0, 0, 20000), "level": Range(1, 0, 10)}

    def start(self, rate: int) -> None:
        super().start(rate)
        self.phase = 0.0

    def compute(self, index: int) -> float:
        value = self.wave(self.phase) * self.params["level"]
        frequency = self.params["freq"] + self.params["depth"] * self.input("fm")
        self.phase = (self.phase + frequency / self.rate) % 1.0
        return value

    def wave(self, phase: float) -> float:
        return math.sin(2 * math.pi * phase)


class Saw(Oscillator):
    KIND = "saw"

    def wave(self, phase: float) -> float:
        return 2 * phase - 1


class Pulse(Oscillator):
    KIND = "pulse"
    PARAMS = Oscillator.PARAMS | {"width": Range(0.5, 0.01, 0.99)}

    def wave(self, phase: float) -> float:
        return 1.0 if phase < self.params["width"] else -1.0


class Noise(Module):
    """White noise from a 16-bit linear feedback shift register."""

    KIND = "noise"
    PARAMS = {"seed": Range(1, 1, 65535), "level": Range(1, 0, 10)}

    def start(self, rate: int) -> None:
        super().start(rate)
        self.register = int(self.params["seed"])

    def compute(self, index: int) -> float:
        for _ in range(8):
            r = self.register
            bit = (r ^ (r >> 2) ^ (r >> 3) ^ (r >> 5)) & 1
            self.register = (r >> 1) | (bit << 15)
        return (self.register / 32767.5 - 1) * self.params["level"]


class Gate(Module):
    """Outputs one while a programmed note is held, otherwise zero."""

    KIND = "gate"

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.notes: list[tuple[float, float]] = []

    def compute(self, index: int) -> float:
        now = 1000 * index / self.rate
        return float(any(start <= now < start + length for start, length in self.notes))


class Envelope(Module):
    """Linear attack, decay, sustain and release; times in milliseconds."""

    KIND = "adsr"
    INPUTS = ("gate",)
    PARAMS = {"attack": Range(10, 0, 10000), "decay": Range(50, 0, 10000),
              "sustain": Range(0.6, 0, 1), "release": Range(100, 0, 10000)}

    def start(self, rate: int) -> None:
        super().start(rate)
        self.attacking = False
        self.was_open = False
        self.release_from = 0.0

    def compute(self, index: int) -> float:
        is_open = self.input("gate") > 0.5
        if is_open and not self.was_open:
            self.attacking = True
        elif self.was_open and not is_open:
            self.release_from = self.output
        self.was_open = is_open
        if not is_open:
            return max(0.0, self.output - self._step("release", self.release_from))
        if self.attacking:
            level = self.output + self._step("attack", 1.0)
            if level < 1 - 1e-9:
                return level
            self.attacking = False
            return 1.0
        sustain = self.params["sustain"]
        return max(sustain, self.output - self._step("decay", 1 - sustain))

    def _step(self, stage: str, distance: float) -> float:
        """Change per sample needed to cover a distance in the stage's time."""
        samples = self.params[stage] * self.rate / 1000
        return distance / samples if samples >= 1 else max(distance, 1.0)


class Amplifier(Module):
    KIND = "vca"
    INPUTS = ("in", "gain")
    PARAMS = {"level": Range(1, 0, 10)}

    def compute(self, index: int) -> float:
        return self.input("in") * self.input("gain", 1.0) * self.params["level"]


class Mixer(Module):
    KIND = "mixer"
    INPUTS = ("a", "b", "c")
    PARAMS = {socket: Range(1, -10, 10) for socket in INPUTS}

    def compute(self, index: int) -> float:
        return sum(self.input(socket) * self.params[socket] for socket in self.INPUTS)


class LowPass(Module):
    """One-pole low-pass filter; `mod` moves the cutoff by octaves."""

    KIND = "lowpass"
    INPUTS = ("in", "mod")
    PARAMS = {"cutoff": Range(100, 0.1, 20000), "octaves": Range(0, -8, 8)}

    def compute(self, index: int) -> float:
        cutoff = self.params["cutoff"] * 2 ** (self.params["octaves"] * self.input("mod"))
        smoothing = 1 - math.exp(-2 * math.pi * cutoff / self.rate)
        return self.output + smoothing * (self.input("in") - self.output)


class Clipper(Module):
    KIND = "clip"
    INPUTS = ("in",)
    PARAMS = {"drive": Range(1, 0, 100), "limit": Range(1, 0.01, 10)}

    def compute(self, index: int) -> float:
        limit = self.params["limit"]
        return max(-limit, min(limit, self.input("in") * self.params["drive"]))


class Delay(Module):
    """Plays its input back later (by at least one sample)."""

    KIND = "delay"
    INPUTS = ("in",)
    PARAMS = {"time": Range(100, 0, 5000), "level": Range(1, -1, 1)}
    BREAKS_LOOPS = True

    def start(self, rate: int) -> None:
        super().start(rate)
        length = max(1, round(self.params["time"] * rate / 1000))
        self.buffer = [0.0] * length
        self.position = 0

    def compute(self, index: int) -> float:
        return self.buffer[self.position] * self.params["level"]

    def finish_sample(self) -> None:
        self.buffer[self.position] = self.input("in")
        self.position = (self.position + 1) % len(self.buffer)


# --- the rack --------------------------------------------------------------


class Rack:
    """All modules of a patch, and the machinery to run them."""

    def __init__(self) -> None:
        self.rate = DEFAULT_RATE
        self.modules: dict[str, Module] = {}

    def add(self, name: str, kind: str, settings: dict[str, float]) -> None:
        if name in self.modules:
            raise PatchError(f"module '{name}' already exists")
        if kind not in Module.registry:
            raise PatchError(f"unknown module kind '{kind}'")
        module = Module.registry[kind](name)
        module.configure(settings)
        self.modules[name] = module

    def module(self, name: str) -> Module:
        if name not in self.modules:
            raise PatchError(f"unknown module '{name}'")
        return self.modules[name]

    def socket(self, text: str) -> tuple[Module, str]:
        name, _, socket = text.partition(".")
        module = self.module(name)
        if socket not in module.INPUTS:
            raise PatchError(f"{module.KIND} '{name}' has no input '{socket}'")
        return module, socket

    def connect(self, source: str, target: str) -> None:
        module, socket = self.socket(target)
        if socket in module.cables:
            raise PatchError(f"{target} is already connected")
        module.cables[socket] = self.module(source)
        try:
            self.processing_order()
        except PatchError:
            del module.cables[socket]
            raise

    def disconnect(self, target: str) -> None:
        module, socket = self.socket(target)
        if socket not in module.cables:
            raise PatchError(f"{target} is not connected")
        del module.cables[socket]

    def processing_order(self) -> list[Module]:
        """Sources before the modules they feed; loops need a delay."""
        order: list[Module] = []
        trail: list[Module] = []

        def visit(module: Module) -> None:
            if module in order:
                return
            if module in trail:
                loop = trail[trail.index(module):] + [module]
                raise PatchError("loop without delay: " + " <- ".join(m.name for m in loop))
            trail.append(module)
            if not module.BREAKS_LOOPS:
                for source in module.cables.values():
                    visit(source)
            trail.pop()
            order.append(module)

        for module in self.modules.values():
            visit(module)
        return order

    def render(self, name: str, milliseconds: float) -> list[float]:
        probe = self.module(name)
        count = round(milliseconds * self.rate / 1000)
        if not 1 <= count <= MAX_SAMPLES:
            raise PatchError(f"{milliseconds:g} ms is {count} samples, allowed are 1 to {MAX_SAMPLES}")
        order = self.processing_order()
        for module in order:
            module.start(self.rate)
        samples = []
        for index in range(count):
            for module in order:
                module.output = module.compute(index)
            for module in order:
                module.finish_sample()
            samples.append(probe.output)
        return samples


# --- describing signals ----------------------------------------------------


def estimate_pitch(samples: list[float], rate: int) -> float | None:
    """Frequency from the spacing of upward zero crossings."""
    crossings = [
        i - 1 + samples[i - 1] / (samples[i - 1] - samples[i])
        for i in range(1, len(samples))
        if samples[i - 1] < 0 <= samples[i]
    ]
    if len(crossings) < 2:
        return None
    return rate * (len(crossings) - 1) / (crossings[-1] - crossings[0])


def describe(samples: list[float], rate: int) -> str:
    peak = max(abs(sample) for sample in samples)
    rms = math.sqrt(math.fsum(s * s for s in samples) / len(samples))
    mean = math.fsum(samples) / len(samples)
    pitch = estimate_pitch(samples, rate)
    shown = "none" if pitch is None else f"{pitch:.2f} Hz"
    return f"peak {peak:.3f}, rms {rms:.3f}, mean {mean + 0.0:z.3f}, pitch {shown}"


def draw(samples: list[float], columns: int) -> list[str]:
    """Draw the range covered by each column's samples on a symmetric scale."""
    columns = min(columns, len(samples))
    scale = max(abs(sample) for sample in samples) or 1.0
    middle = SCOPE_ROWS // 2
    grid = [[SHADES["empty"]] * columns for _ in range(SCOPE_ROWS)]
    grid[middle] = [SHADES["axis"]] * columns
    for column in range(columns):
        start = column * len(samples) // columns
        stop = (column + 1) * len(samples) // columns
        rows = [middle - round(sample / scale * middle) for sample in samples[start:stop]]
        for row in range(min(rows), max(rows) + 1):
            grid[row][column] = SHADES["line"]
    labels = {0: scale, middle: 0.0, SCOPE_ROWS - 1: -scale}
    return [
        f"{f'{labels[i]:.2f}' if i in labels else '':>7} |{''.join(row)}".rstrip()
        for i, row in enumerate(grid)
    ]


# --- commands --------------------------------------------------------------


def parse_number(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise PatchError(f"'{text}' is not a number")
    return value


def parse_settings(words: list[str]) -> dict[str, float]:
    settings = {}
    for word in words:
        param, equals, value = word.partition("=")
        if not equals:
            raise PatchError(f"expected PARAM=VALUE, not '{word}'")
        settings[param] = parse_number(value)
    return settings


def parse_notes(words: list[str]) -> list[tuple[float, float]]:
    notes = []
    for word in words:
        start, plus, length = word.partition("+")
        if not plus:
            raise PatchError(f"expected START+LENGTH, not '{word}'")
        notes.append((parse_number(start), parse_number(length)))
    return notes


def execute(rack: Rack, line: str) -> None:
    match line.split():
        case ["rate", text]:
            rate = parse_number(text)
            if not 10 <= rate <= 48000 or rate != int(rate):
                raise PatchError("rate must be a whole number from 10 to 48000")
            rack.rate = int(rate)
        case ["module", name, kind, *settings]:
            rack.add(name, kind, parse_settings(settings))
        case ["set", name, *settings] if settings:
            rack.module(name).configure(parse_settings(settings))
        case ["patch", source, "->", target]:
            rack.connect(source, target)
        case ["unpatch", target]:
            rack.disconnect(target)
        case ["notes", name, *notes]:
            module = rack.module(name)
            if not isinstance(module, Gate):
                raise PatchError(f"'{name}' is not a gate")
            module.notes = parse_notes(notes)
        case ["order"]:
            print("order: " + " ".join(module.name for module in rack.processing_order()))
        case ["measure", name, length]:
            samples = rack.render(name, parse_number(length))
            print(f"{name}: {describe(samples, rack.rate)}")
        case ["scope", name, length, *rest] if len(rest) <= 1:
            columns = int(parse_number(rest[0])) if rest else 60
            if not 1 <= columns <= 200:
                raise PatchError("columns must be from 1 to 200")
            samples = rack.render(name, parse_number(length))
            print(f"scope {name}, {length} ms")
            print("\n".join(draw(samples, columns)))
        case ["kinds"]:
            for kind, cls in Module.registry.items():
                params = " ".join(f"{name}={r.default:g}" for name, r in cls.PARAMS.items())
                print(f"  {kind:8} inputs: {' '.join(cls.INPUTS) or '-':8} params: {params or '-'}")
        case _:
            raise PatchError(f"cannot understand '{line}'")


def main() -> None:
    rack = Rack()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            execute(rack, line)
        except PatchError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
