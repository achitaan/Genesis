"""Layered configuration merger.

Configuration layers are stacked in the order they appear; later layers win.

    layer NAME [when KEY=VALUE]     start a layer, optionally conditional
      [section.path]                prefix for the settings that follow
      key = VALUE                   set a value
      key += VALUE                  append to a list (or join two lists)
      key ?= VALUE                  set only if nothing is set yet
      !key                          delete a key or a whole section
      lock key                      later layers may not change it
    end

Values are JSON scalars and lists or bare text.  Text may refer to other
settings as ${path}, ${path:-fallback}, or ${$path} for a literal ${path}.

Commands outside of layers:

    fact KEY=VALUE      used by "when"
    show [PATH]         merged settings below PATH, as written
    get PATH            one resolved value
    trace PATH          every layer that touched a setting
    diff LAYER LAYER    compare the results of stopping after each layer
    export json|env|ini
    check               report broken references and mixed-type overrides
"""

import json
import re
import sys
from itertools import groupby
from types import SimpleNamespace

KEY = r"[A-Za-z_][\w-]*(?:\.[A-Za-z_][\w-]*)*"
ASSIGNMENT = re.compile(rf"({KEY})\s*(\+=|\?=|=)\s*(.*)")
SECTION = re.compile(rf"\[({KEY})\]")
DELETION = re.compile(rf"!\s*({KEY})")
LOCK = re.compile(rf"lock\s+({KEY})")
REFERENCE = re.compile(r"\$\{(\$?)([^${}:]*)(?::-([^{}]*))?\}")
LAYER = re.compile(r"(\w[\w-]*)(?:\s+when\s+(\w+)=(\S+))?")

MISSING = object()


class ConfigError(Exception):
    pass


# Reading -------------------------------------------------------------------


def parse_value(text):
    """Read JSON where it looks like JSON, otherwise keep the bare text."""
    if not text:
        raise ConfigError("missing value")
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        if text[0] in '["{':
            raise ConfigError(f"malformed value {text}") from None
        return text
    if isinstance(value, dict):
        raise ConfigError("use a [section] instead of an object")
    if isinstance(value, list) and any(isinstance(item, (list, dict)) for item in value):
        raise ConfigError("lists may only contain scalars")
    return value


def parse_statement(text, section):
    """Return an (operation, path, value) tuple for one line of a layer."""

    def full(path):
        return f"{section}.{path}" if section else path

    if match := ASSIGNMENT.fullmatch(text):
        path, symbol, value = match.groups()
        operation = {"=": "set", "+=": "append", "?=": "default"}[symbol]
        return operation, full(path), parse_value(value)
    if match := DELETION.fullmatch(text):
        return "delete", full(match[1]), None
    if match := LOCK.fullmatch(text):
        return "lock", full(match[1]), None
    raise ConfigError(f"cannot understand '{text}'")


# Merging -------------------------------------------------------------------


def is_below(path, ancestor):
    return path == ancestor or path.startswith(ancestor + ".")


def as_list(value):
    return value if isinstance(value, list) else [value]


def apply_statement(settings, locks, layer, statement):
    """Apply one statement to the flat settings; return a problem or None."""
    operation, path, value = statement.operation, statement.path, statement.value
    if operation == "lock":
        locks.setdefault(path, layer)
        return None
    for locked, owner in locks.items():
        touches = is_below(path, locked) or (operation == "delete" and is_below(locked, path))
        if touches and owner != layer:
            return f"{path} is locked by layer {owner}"
    if operation == "delete":
        doomed = [key for key in settings if is_below(key, path)]
        for key in doomed:
            del settings[key]
        return None if doomed else f"nothing to delete at {path}"
    for other in settings:
        if other != path and (is_below(other, path) or is_below(path, other)):
            return f"{path} conflicts with {other}"
    if operation == "append":
        value = as_list(settings.get(path, [])) + as_list(value)
    if operation != "default" or path not in settings:
        settings[path] = value
    return None


def merge(layers, facts, last=None):
    """Merge the active layers up to and including the one called `last`.

    Returns the settings, a list of (line, problem) pairs and the history of
    every path as (layer, line, operation, value after the statement).
    """
    settings, locks, history, problems = {}, {}, {}, []
    for layer in layers.values():
        if is_active(layer, facts):
            for statement in layer.statements:
                problem = apply_statement(settings, locks, layer.name, statement)
                if problem:
                    problems.append((statement.line, problem))
                    continue
                now = settings.get(statement.path, MISSING)
                history.setdefault(statement.path, []).append(
                    (layer.name, statement.line, statement.operation, now)
                )
        if layer.name == last:
            break
    return settings, problems, history


def is_active(layer, facts):
    return layer.condition is None or facts.get(layer.condition[0]) == layer.condition[1]


# Interpolation -------------------------------------------------------------


def to_text(value):
    return value if isinstance(value, str) else json.dumps(value)


def resolve(settings, path, trail=()):
    """Return the value at path with all references replaced."""
    if path in trail:
        raise ConfigError(f"reference cycle: {' -> '.join([*trail, path])}")
    if path not in settings:
        origin = f" (referenced by {trail[-1]})" if trail else ""
        raise ConfigError(f"no setting {path}{origin}")
    return expand(settings, settings[path], (*trail, path))


def expand(settings, value, trail):
    if isinstance(value, list):
        return [expand(settings, item, trail) for item in value]
    if not isinstance(value, str):
        return value

    def lookup(match):
        escape, target, fallback = match.groups()
        if escape:
            return "${" + target + "}"
        if target not in settings and fallback is not None:
            return parse_value(fallback) if fallback else ""
        return resolve(settings, target, trail)

    whole = REFERENCE.fullmatch(value)
    if whole:
        # A lone reference keeps the type of the setting it points at.
        return lookup(whole)
    return REFERENCE.sub(lambda match: to_text(lookup(match)), value)


def resolve_all(settings):
    return {path: resolve(settings, path) for path in sorted(settings)}


# Output --------------------------------------------------------------------


def nest(flat):
    root = {}
    for path, value in flat.items():
        *parents, leaf = path.split(".")
        node = root
        for parent in parents:
            node = node.setdefault(parent, {})
        node[leaf] = value
    return root


def export_json(flat):
    yield json.dumps(nest(flat), indent=2)


def export_env(flat):
    for path, value in flat.items():
        name = re.sub(r"[.-]", "_", path).upper()
        text = ",".join(map(to_text, value)) if isinstance(value, list) else to_text(value)
        if re.search(r"[^\w./:,@-]", text):
            text = "'" + text.replace("'", "'\\''") + "'"
        yield f"{name}={text}"


def export_ini(flat):
    def section_of(path):
        return path.rpartition(".")[0]

    # Settings without a section must come before the first header.
    for section, paths in groupby(sorted(flat, key=lambda p: (section_of(p), p)), section_of):
        if section:
            yield f"[{section}]"
        for path in paths:
            yield f"{path.rpartition('.')[2]} = {to_text(flat[path])}"


EXPORTERS = {"json": export_json, "env": export_env, "ini": export_ini}


# Session -------------------------------------------------------------------


class Session:
    def __init__(self):
        self.layers = {}
        self.facts = {}
        self.layer = None  # the layer being read, if any
        self.section = ""
        self.reported = set()

    def feed(self, line, text):
        if self.layer is not None:
            self.read_layer_line(line, text)
            return
        command, _, argument = text.partition(" ")
        handler = getattr(self, f"cmd_{command}", None)
        if handler is None:
            raise ConfigError(f"unknown command '{command}'")
        handler(argument.strip())

    def read_layer_line(self, line, text):
        if text == "end":
            self.layer = None
        elif match := SECTION.fullmatch(text):
            self.section = match[1]
        else:
            operation, path, value = parse_statement(text, self.section)
            self.layer.statements.append(
                SimpleNamespace(line=line, operation=operation, path=path, value=value)
            )

    def merged(self, last=None):
        """Merge and report each merge problem the first time it shows up."""
        settings, problems, _ = merge(self.layers, self.facts, last)
        for line, problem in problems:
            if (line, problem) not in self.reported:
                self.reported.add((line, problem))
                print(f"line {line}: {problem}")
        return settings

    def cmd_layer(self, argument):
        match = LAYER.fullmatch(argument)
        if match is None:
            raise ConfigError("expected: layer NAME [when KEY=VALUE]")
        name, key, value = match.groups()
        if name in self.layers:
            raise ConfigError(f"layer {name} already exists")
        condition = (key, value) if key else None
        self.layer = SimpleNamespace(name=name, condition=condition, statements=[])
        self.layers[name] = self.layer
        self.section = ""

    def cmd_fact(self, argument):
        key, equals, value = argument.partition("=")
        if not (key and equals and value):
            raise ConfigError("expected: fact KEY=VALUE")
        self.facts[key] = value

    def cmd_show(self, argument):
        settings = self.merged()
        chosen = [p for p in sorted(settings) if not argument or is_below(p, argument)]
        if not chosen:
            raise ConfigError(f"nothing below '{argument}'")
        for path in chosen:
            print(f"{path} = {json.dumps(settings[path])}")

    def cmd_get(self, argument):
        print(f"{argument}: {json.dumps(resolve(self.merged(), argument))}")

    def cmd_trace(self, argument):
        _, _, history = merge(self.layers, self.facts)
        events = [
            (line, layer, operation, path, now)
            for path, entries in history.items()
            if is_below(argument, path)  # deletions and locks of parents count
            for layer, line, operation, now in entries
        ]
        if not events:
            raise ConfigError(f"no layer touches '{argument}'")
        print(f"trace {argument}")
        for line, layer, operation, path, now in sorted(events, key=lambda event: event[0]):
            target = "" if path == argument else f" {path}"
            result = "" if now is MISSING else f" -> {json.dumps(now)}"
            print(f"  line {line} {layer}: {operation}{target}{result}")

    def cmd_diff(self, argument):
        names = argument.split()
        if len(names) != 2:
            raise ConfigError("expected: diff LAYER LAYER")
        for name in names:
            if name not in self.layers:
                raise ConfigError(f"unknown layer '{name}'")
        old, new = map(self.merged, names)
        print(f"diff {names[0]} {names[1]}")
        for path in sorted(old.keys() | new.keys()):
            before, after = (json.dumps(s[path]) if path in s else None for s in (old, new))
            if before is None:
                print(f"  + {path} = {after}")
            elif after is None:
                print(f"  - {path} = {before}")
            elif before != after:
                print(f"  ~ {path}: {before} -> {after}")

    def cmd_export(self, argument):
        if argument not in EXPORTERS:
            raise ConfigError(f"unknown format '{argument}'")
        for text in EXPORTERS[argument](resolve_all(self.merged())):
            print(text)

    def cmd_check(self, argument):
        if argument:
            raise ConfigError("check takes no argument")
        settings = self.merged()
        findings = [*broken_references(settings), *self.type_changes()]
        findings += [
            f"layer {layer.name} is inactive"
            for layer in self.layers.values()
            if not is_active(layer, self.facts)
        ]
        print(f"check: {len(findings)} findings")
        for finding in findings:
            print(f"  {finding}")

    def type_changes(self):
        _, _, history = merge(self.layers, self.facts)
        for path, entries in sorted(history.items()):
            values = [(entry[0], entry[3]) for entry in entries if entry[3] not in (MISSING, None)]
            for (_, before), (layer, after) in zip(values, values[1:]):
                if type(before) is not type(after):
                    old, new = type(before).__name__, type(after).__name__
                    yield f"{path} changes from {old} to {new} in layer {layer}"


def broken_references(settings):
    for path in sorted(settings):
        try:
            resolve(settings, path)
        except ConfigError as error:
            yield f"{path}: {error}"


def main():
    session = Session()
    for line, raw in enumerate(sys.stdin, start=1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        try:
            session.feed(line, text)
        except ConfigError as error:
            print(f"line {line}: {error}")
    if session.layer is not None:
        print(f"layer {session.layer.name} is missing its end")


if __name__ == "__main__":
    main()
