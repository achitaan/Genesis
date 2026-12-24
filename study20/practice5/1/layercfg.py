"""Layered configuration resolver.

    [LAYER]  or  [LAYER : PARENT]   start a layer; entries follow
    key.path = value                set a key (${other.key} refers to another key)
    key.path !                      remove a key inherited from the parent
    @schema KEY TYPE [required]     TYPE: int, int(lo..hi), bool, text, one(a|b|c), list(TYPE)
    @show LAYER                     print the resolved layer, checked against the schema
    @get LAYER KEY                  print one resolved value
    @trace LAYER KEY                show which layers set the key
    @diff LAYER LAYER               compare two resolved layers
"""

import re
import sys
from typing import Protocol

HEADER = re.compile(r"\[\s*(\w+)\s*(?::\s*(\w+)\s*)?\]")
KEY = re.compile(r"[A-Za-z]\w*(\.\w+)*")
REFERENCE = re.compile(r"\$\{([^}]*)\}")


class ConfigError(Exception):
    pass


# Value types ---------------------------------------------------------------

class ValueType(Protocol):
    def convert(self, text: str) -> object:
        """Return the typed value, or raise ConfigError."""


class TextType:
    def convert(self, text: str) -> str:
        return text


class BoolType:
    WORDS = {"yes": True, "true": True, "on": True, "no": False, "false": False, "off": False}

    def convert(self, text: str) -> bool:
        try:
            return self.WORDS[text.lower()]
        except KeyError:
            raise ConfigError(f"'{text}' is not a yes/no value") from None


class IntType:
    def __init__(self, low: int | None = None, high: int | None = None):
        self.low = low
        self.high = high

    def convert(self, text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise ConfigError(f"'{text}' is not an integer") from None
        if self.low is not None and not self.low <= value <= self.high:
            raise ConfigError(f"{value} is outside {self.low}..{self.high}")
        return value


class ChoiceType:
    def __init__(self, choices: list[str]):
        self.choices = choices

    def convert(self, text: str) -> str:
        if text not in self.choices:
            raise ConfigError(f"'{text}' is not one of {', '.join(self.choices)}")
        return text


class ListType:
    def __init__(self, element: ValueType):
        self.element = element

    def convert(self, text: str) -> list[object]:
        if not text:
            return []
        return [self.element.convert(part.strip()) for part in text.split(",")]


def parse_type(text: str) -> ValueType:
    simple = {"text": TextType, "bool": BoolType, "int": IntType}
    if text in simple:
        return simple[text]()
    if match := re.fullmatch(r"int\((-?\d+)\.\.(-?\d+)\)", text):
        low, high = map(int, match.groups())
        if low > high:
            raise ConfigError(f"empty range in type '{text}'")
        return IntType(low, high)
    if match := re.fullmatch(r"one\(([^()]+)\)", text):
        return ChoiceType(match[1].split("|"))
    if match := re.fullmatch(r"list\((.+)\)", text):
        return ListType(parse_type(match[1]))
    raise ConfigError(f"unknown type '{text}'")


# Layers --------------------------------------------------------------------

class Layer:
    """Raw settings of one layer. A value of None marks a removed key."""

    def __init__(self, name: str, parent: "Layer | None"):
        self.name = name
        self.parent = parent
        self.entries: dict[str, str | None] = {}

    def ancestry(self) -> list["Layer"]:
        """This layer and its parents, the root first."""
        chain: list[Layer] = []
        layer: Layer | None = self
        while layer is not None:
            chain.append(layer)
            layer = layer.parent
        return chain[::-1]

    def merged(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for layer in self.ancestry():
            for key, value in layer.entries.items():
                if value is None:
                    result.pop(key, None)
                else:
                    result[key] = value
        return result


class Resolver:
    """Expands references between the keys of one merged layer."""

    def __init__(self, layer: Layer):
        self.raw = layer.merged()
        self.done: dict[str, str] = {}

    def value(self, key: str, active: tuple[str, ...] = ()) -> str:
        if key in active:
            cycle = " -> ".join((*active[active.index(key):], key))
            raise ConfigError(f"circular reference {cycle}")
        if key not in self.raw:
            source = f" (used by {active[-1]})" if active else ""
            raise ConfigError(f"no value for '{key}'{source}")
        if key not in self.done:
            self.done[key] = REFERENCE.sub(
                lambda match: self.value(match[1].strip(), (*active, key)), self.raw[key]
            )
        return self.done[key]


def format_value(value: object) -> str:
    match value:
        case bool():
            return "yes" if value else "no"
        case list():
            return "[" + ", ".join(map(format_value, value)) + "]"
        case str():
            return f'"{value}"'
        case _:
            return str(value)


# The command processor -----------------------------------------------------

class ConfigStore:
    def __init__(self):
        self.layers: dict[str, Layer] = {}
        self.current: Layer | None = None
        self.types: dict[str, ValueType] = {}
        self.required: set[str] = set()

    def process(self, line: str) -> None:
        if line.startswith("@"):
            self._directive(line)
        elif line.startswith("["):
            self._open_layer(line)
        else:
            self._entry(line)

    def _open_layer(self, line: str) -> None:
        self.current = None
        match = HEADER.fullmatch(line)
        if match is None:
            raise ConfigError(f"bad layer header '{line}'")
        name, parent_name = match.groups()
        if name in self.layers:
            raise ConfigError(f"layer '{name}' is already defined")
        parent = self._layer(parent_name) if parent_name else None
        self.current = self.layers[name] = Layer(name, parent)

    def _entry(self, line: str) -> None:
        if "=" in line:
            key, value = (part.strip() for part in line.split("=", 1))
        elif line.endswith("!"):
            key, value = line[:-1].strip(), None
        else:
            raise ConfigError(f"expected 'key = value', got '{line}'")
        if not KEY.fullmatch(key):
            raise ConfigError(f"bad key '{key}'")
        if self.current is None:
            raise ConfigError(f"'{key}' is not inside a layer")
        if key in self.current.entries:
            raise ConfigError(f"'{key}' is already set in layer '{self.current.name}'")
        if value is None and key not in self.current.merged():
            raise ConfigError(f"'{key}' is not inherited, so it cannot be removed")
        self.current.entries[key] = value

    def _layer(self, name: str) -> Layer:
        if name not in self.layers:
            raise ConfigError(f"unknown layer '{name}'")
        return self.layers[name]

    def _directive(self, line: str) -> None:
        match line[1:].split():
            case ["schema", key, type_text]:
                self._schema(key, type_text, required=False)
            case ["schema", key, type_text, "required"]:
                self._schema(key, type_text, required=True)
            case ["show", name]:
                self._show(self._layer(name))
            case ["get", name, key]:
                text = Resolver(self._layer(name)).value(key)
                print(f"{name}.{key} = {format_value(self._typed(key, text))}")
            case ["trace", name, key]:
                self._trace(self._layer(name), key)
            case ["diff", left, right]:
                self._diff(self._layer(left), self._layer(right))
            case _:
                raise ConfigError(f"bad directive '{line}'")

    def _schema(self, key: str, type_text: str, required: bool) -> None:
        if not KEY.fullmatch(key):
            raise ConfigError(f"bad key '{key}'")
        self.types[key] = parse_type(type_text)
        if required:
            self.required.add(key)
        else:
            self.required.discard(key)

    def _typed(self, key: str, text: str) -> object:
        return self.types.get(key, TextType()).convert(text)

    def _show(self, layer: Layer) -> None:
        print(f"[{' > '.join(part.name for part in layer.ancestry())}]")
        resolver = Resolver(layer)
        problems = []
        previous: list[str] = []
        for key in sorted(resolver.raw, key=lambda key: key.split(".")):
            try:
                value = format_value(self._typed(key, resolver.value(key)))
            except ConfigError as error:
                problems.append(f"{key}: {error}")
                continue
            *groups, leaf = key.split(".")
            shared = 0
            while shared < min(len(groups), len(previous)) and groups[shared] == previous[shared]:
                shared += 1
            for depth in range(shared, len(groups)):
                print(f"  {'  ' * depth}{groups[depth]}:")
            print(f"  {'  ' * len(groups)}{leaf} = {value}")
            previous = groups
        problems += [
            f"{key}: required but not set" for key in sorted(self.required - resolver.raw.keys())
        ]
        for problem in problems:
            print(f"  ! {problem}")

    def _trace(self, layer: Layer, key: str) -> None:
        print(f"trace {layer.name} {key}")
        found = False
        for source in layer.ancestry():
            if key in source.entries:
                found = True
                value = source.entries[key]
                print(f"  {source.name}: {'removed' if value is None else value}")
        if not found:
            print("  never set")

    def _diff(self, left: Layer, right: Layer) -> None:
        before, after = self._resolved(left), self._resolved(right)
        print(f"diff {left.name} {right.name}")
        changes = 0
        for key in sorted(before.keys() | after.keys()):
            old, new = before.get(key), after.get(key)
            if old == new:
                continue
            changes += 1
            if old is not None:
                print(f"  - {key} = {old}".rstrip())
            if new is not None:
                print(f"  + {key} = {new}".rstrip())
        if not changes:
            print("  no differences")

    @staticmethod
    def _resolved(layer: Layer) -> dict[str, str]:
        resolver = Resolver(layer)
        return {key: resolver.value(key) for key in resolver.raw}


def main() -> None:
    store = ConfigStore()
    for number, line in enumerate(sys.stdin, start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            store.process(line)
        except ConfigError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
