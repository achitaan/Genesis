"""Merge layered configuration and check it against a schema.

The input is a series of blocks, each starting with a '---' header:

    --- schema
    server.port = int 1..65535 required
    --- layer base
    [server]
    port = 8080
    url = http://${server.host}:${server.port}
    --- query
    get server.url
    explain server.port
    render prod

Layers may extend earlier ones ('--- layer prod extends base'). In a layer,
'key += a, b' appends to a list and 'key = !unset' removes an inherited key.
"""

import json
import re
import sys
from collections import ChainMap

REFERENCE = re.compile(r"\$\{([^${}]*)\}")
KEY = re.compile(r"[A-Za-z_][\w-]*(\.[A-Za-z_][\w-]*)*")
UNSET = object()


class ConfigError(Exception):
    pass


class Layer:
    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent
        self.entries = {}   # key -> (operator, raw value, line number)

    def chain(self):
        """This layer's ancestry, oldest first."""
        node, lineage = self, []
        while node is not None:
            lineage.append(node)
            node = node.parent
        return lineage[::-1]


def resolve_layer(layer):
    """Apply every operator along the ancestry; remember where values came from."""
    values, history = {}, {}
    for step in layer.chain():
        for key, (op, raw, line) in step.entries.items():
            history.setdefault(key, []).append((step.name, op, raw, line))
            if raw is UNSET:
                values.pop(key, None)
            elif op == "+=":
                old = values.get(key, "")
                values[key] = ", ".join(part for part in (old, raw) if part)
            else:
                values[key] = raw
    return values, history


def interpolate(key, values, env, stack=()):
    if key in stack:
        cycle = " -> ".join([*stack[stack.index(key):], key])
        raise ConfigError(f"reference cycle {cycle}")
    scope = ChainMap(values, env)
    if key not in scope:
        raise ConfigError(f"undefined key '{key}'")
    text = scope[key]

    def substitute(match):
        name, sep, fallback = match[1].partition(":-")
        name = name.strip()
        if name in scope:
            return interpolate(name, values, env, (*stack, key))
        if sep:
            return fallback
        raise ConfigError(f"'{key}' refers to unknown '{name}'")

    # repeat so that ${a:-${b}} works from the inside out
    for _ in range(10):
        text, changed = REFERENCE.subn(substitute, text)
        if not changed:
            break
    return text


def to_bool(text):
    lowered = text.lower()
    if lowered in ("true", "yes", "on", "1"):
        return True
    if lowered in ("false", "no", "off", "0"):
        return False
    raise ValueError(f"'{text}' is not a boolean")


def to_duration(text):
    pieces = re.findall(r"(\d+)(ms|s|m|h)", text)
    if not pieces or "".join(n + u for n, u in pieces) != text:
        raise ValueError(f"'{text}' is not a duration")
    scale = {"ms": 1, "s": 1000, "m": 60_000, "h": 3_600_000}
    return sum(int(n) * scale[u] for n, u in pieces)


def to_list(text):
    return [item.strip() for item in text.split(",") if item.strip()]


CONVERTERS = {
    "int": int,
    "bool": to_bool,
    "str": str,
    "duration": to_duration,
    "list": to_list,
}


class Rule:
    def __init__(self, key, spec):
        words = spec.split()
        if not words:
            raise ConfigError("empty rule")
        self.key = key
        self.kind, *options = words
        if self.kind not in CONVERTERS and self.kind != "enum":
            raise ConfigError(f"unknown type '{self.kind}'")
        self.required = "required" in options
        self.low = self.high = None
        self.choices = []
        for option in options:
            if option == "required":
                continue
            if self.kind == "enum":
                self.choices = option.split("|")
            elif self.kind == "int" and ".." in option:
                low, _, high = option.partition("..")
                self.low, self.high = int(low), int(high)
            else:
                raise ConfigError(f"unexpected option '{option}' for {self.kind}")

    def convert(self, text):
        if self.kind == "enum":
            if text not in self.choices:
                raise ValueError(f"'{text}' is not one of {'/'.join(self.choices)}")
            return text
        value = CONVERTERS[self.kind](text)
        if self.low is not None and not self.low <= value <= self.high:
            raise ValueError(f"{value} is outside {self.low}..{self.high}")
        return value


class Project:
    def __init__(self):
        self.layers = {}
        self.schema = {}
        self.env = {}
        self.section = ""
        self.mode = None
        self.current = None

    def header(self, words):
        self.section = ""
        match words:
            case ["schema" | "env" | "query" as mode]:
                self.mode = mode
            case ["layer", name, *rest]:
                self.mode = None
                if name in self.layers:
                    raise ConfigError(f"layer '{name}' already defined")
                parent = None
                if rest:
                    if len(rest) != 2 or rest[0] != "extends":
                        raise ConfigError("expected '--- layer NAME [extends PARENT]'")
                    parent = self.layers.get(rest[1])
                    if parent is None:
                        raise ConfigError(f"unknown parent layer '{rest[1]}'")
                self.current = self.layers[name] = Layer(name, parent)
                self.mode = "layer"
            case _:
                self.mode = None
                raise ConfigError("unknown block header")

    def feed(self, line, number):
        if line.startswith("---"):
            self.header(line[3:].split())
        elif self.mode == "query":
            self.query(line.split())
        elif self.mode == "layer" and line.startswith("["):
            if not line.endswith("]"):
                raise ConfigError("unterminated section header")
            self.section = line[1:-1].strip()
        elif self.mode is None:
            raise ConfigError("line outside any block")
        else:
            self.assignment(line, number)

    def assignment(self, line, number):
        key, sep, value = line.partition("=")
        if not sep:
            raise ConfigError("expected 'key = value'")
        op, key, value = "=", key.strip(), value.strip()
        if key.endswith("+"):
            op, key = "+=", key[:-1].rstrip()
        if self.section:
            key = f"{self.section}.{key}"
        if not KEY.fullmatch(key):
            raise ConfigError(f"bad key '{key}'")
        if self.mode == "schema":
            self.schema[key] = Rule(key, value)
        elif self.mode == "env":
            self.env[key] = value
        else:
            if key in self.current.entries:
                raise ConfigError(f"'{key}' set twice in layer {self.current.name}")
            self.current.entries[key] = (op, UNSET if value == "!unset" else value, number)

    def layer(self, name):
        if name not in self.layers:
            raise ConfigError(f"no layer called '{name}'")
        return self.layers[name]

    def build(self, name):
        """Return (typed values, problems) for one layer."""
        values, _ = resolve_layer(self.layer(name))
        typed, problems = {}, []
        for key in sorted(values):
            try:
                text = interpolate(key, values, self.env)
                rule = self.schema.get(key)
                typed[key] = rule.convert(text) if rule else text
                if rule is None and self.schema:
                    problems.append(f"{key}: not in schema")
            except (ConfigError, ValueError) as exc:
                problems.append(f"{key}: {exc}")
        for key, rule in self.schema.items():
            if rule.required and key not in values:
                problems.append(f"{key}: required but missing")
        return typed, problems

    def query(self, words):
        match words:
            case ["get", layer, key]:
                values, _ = resolve_layer(self.layer(layer))
                print(f"{layer}:{key} = {interpolate(key, values, self.env)}")
            case ["explain", layer, key]:
                _, history = resolve_layer(self.layer(layer))
                if key not in history:
                    raise ConfigError(f"'{key}' is never set for {layer}")
                print(f"{layer}:{key}")
                for source, op, raw, line in history[key]:
                    shown = "(unset)" if raw is UNSET else f"{op} {raw}"
                    print(f"    line {line:>2} [{source}] {shown}")
            case ["render", layer]:
                typed, problems = self.build(layer)
                tree = {}
                for key, value in typed.items():
                    *parents, leaf = key.split(".")
                    node = tree
                    for part in parents:
                        node = node.setdefault(part, {})
                        if not isinstance(node, dict):
                            raise ConfigError(f"'{key}' clashes with a plain value")
                    node[leaf] = value
                print(f"render {layer}:")
                print(json.dumps(tree, indent=2, sort_keys=True))
                for problem in problems:
                    print(f"  problem: {problem}")
            case ["diff", left, right]:
                a, _ = self.build(left)
                b, _ = self.build(right)
                print(f"diff {left} -> {right}:")
                for key in sorted(a.keys() | b.keys()):
                    if key not in b:
                        print(f"  - {key} ({a[key]!r})")
                    elif key not in a:
                        print(f"  + {key} ({b[key]!r})")
                    elif a[key] != b[key]:
                        print(f"  ~ {key}: {a[key]!r} -> {b[key]!r}")
            case ["check"]:
                for name in self.layers:
                    _, problems = self.build(name)
                    print(f"check {name}: {len(problems) or 'no'} problem(s)")
            case _:
                raise ConfigError("unknown query " + " ".join(words))


def main():
    project = Project()
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            project.feed(line, number)
        except ConfigError as exc:
            print(f"line {number}: {exc}")
        except ValueError as exc:
            print(f"line {number}: bad value ({exc})")


if __name__ == "__main__":
    main()
