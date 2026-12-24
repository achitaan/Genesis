#!/usr/bin/env python3
"""Linter for INI-style configuration files embedded in a command stream.

Input:

    rule SECTION.KEY TYPE [required] [min=N] [max=N] [choices=a,b] [default=V]
    disable CODE / enable CODE
    file NAME           the following lines are the file body
    ...
    end
    summary

Types are str, int, bool, float, port, duration and list. A SECTION written
as 'name.*' applies to every section called 'name.something'. Values may
reference other values as ${section.key}.
"""

from __future__ import annotations

import enum
import fnmatch
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from difflib import get_close_matches


class Severity(enum.Enum):
    ERROR = "error"
    WARNING = "warning"


CODES = {
    "E001": (Severity.ERROR, "syntax error"),
    "E002": (Severity.ERROR, "duplicate key"),
    "E003": (Severity.ERROR, "missing required key"),
    "E004": (Severity.ERROR, "invalid value"),
    "E005": (Severity.ERROR, "bad reference"),
    "W001": (Severity.WARNING, "unknown key"),
    "W002": (Severity.WARNING, "duplicate section"),
    "W003": (Severity.WARNING, "style"),
    "W004": (Severity.WARNING, "empty section"),
    "W005": (Severity.WARNING, "redundant default"),
    "W006": (Severity.WARNING, "plaintext secret"),
}

SECTION_RE = re.compile(r"\[\s*(?P<name>[\w.-]+)\s*\]")
ENTRY_RE = re.compile(r"(?P<key>[\w-]+)\s*(?P<sep>[=:])\s*(?P<value>.*)")
REFERENCE_RE = re.compile(r"\$\{([^}]*)\}")
SECRET_RE = re.compile(r"password|secret|token|api_?key", re.IGNORECASE)
DURATION_RE = re.compile(r"(\d+)(ms|s|m|h|d)")
BOOLEANS = {"true", "false", "yes", "no", "on", "off"}


@dataclass(frozen=True, order=True)
class Finding:
    line: int
    code: str
    message: str

    def render(self, filename: str) -> str:
        severity, title = CODES[self.code]
        return (f"{filename}:{self.line}: {severity.value} {self.code} "
                f"[{title}] {self.message}")


@dataclass
class Entry:
    value: str
    line: int


@dataclass
class Section:
    name: str
    line: int
    entries: dict[str, Entry] = field(default_factory=dict)


@dataclass
class Document:
    sections: dict[str, Section] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)

    def report(self, line: int, code: str, message: str) -> None:
        self.findings.append(Finding(line, code, message))

    def entry(self, dotted: str) -> Entry | None:
        section_name, _, key = dotted.rpartition(".")
        section = self.sections.get(section_name)
        return section.entries.get(key) if section else None


def parse_int(text: str) -> int:
    return int(text.replace("_", ""), 10)


def parse_bool(text: str) -> bool:
    if text.lower() not in BOOLEANS:
        raise ValueError("not a boolean")
    return text.lower() in {"true", "yes", "on"}


def parse_port(text: str) -> int:
    port = parse_int(text)
    if not 0 < port < 65536:
        raise ValueError("port out of range")
    return port


def parse_duration(text: str) -> float:
    """Return seconds for strings such as '1h30m' or '250ms'."""
    units = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400}
    parts = DURATION_RE.findall(text)
    if not parts or "".join(n + u for n, u in parts) != text:
        raise ValueError("not a duration")
    return sum(int(number) * units[unit] for number, unit in parts)


def parse_list(text: str) -> list[str]:
    items = [item.strip() for item in text.split(",")]
    if not all(items):
        raise ValueError("list has an empty item")
    return items


PARSERS: dict[str, Callable[[str], object]] = {
    "str": str,
    "int": parse_int,
    "bool": parse_bool,
    "float": float,
    "port": parse_port,
    "duration": parse_duration,
    "list": parse_list,
}


@dataclass(frozen=True)
class Rule:
    section: str
    key: str
    kind: str
    required: bool = False
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    default: str | None = None

    @classmethod
    def parse(cls, words: list[str]) -> Rule:
        if len(words) < 2 or "." not in words[0]:
            raise ValueError("usage: rule SECTION.KEY TYPE [options]")
        target, kind, *options = words
        if kind not in PARSERS:
            raise ValueError(f"unknown type {kind!r}")
        section, _, key = target.rpartition(".")
        settings: dict[str, object] = {}
        for option in options:
            name, _, value = option.partition("=")
            match name:
                case "required":
                    settings["required"] = True
                case "min":
                    settings["minimum"] = float(value)
                case "max":
                    settings["maximum"] = float(value)
                case "choices":
                    settings["choices"] = tuple(value.split(","))
                case "default":
                    settings["default"] = value
                case _:
                    raise ValueError(f"unknown option {option!r}")
        return cls(section, key, kind, **settings)

    def problem(self, text: str) -> str | None:
        """Describe why a value breaks this rule, or return None."""
        try:
            value = PARSERS[self.kind](text)
        except ValueError:
            return f"{text!r} is not a valid {self.kind}"
        if self.choices and text not in self.choices:
            return f"{text!r} is not one of {', '.join(self.choices)}"
        size = len(value) if isinstance(value, (str, list)) else value
        if self.minimum is not None and size < self.minimum:
            return f"{text!r} is below the minimum {self.minimum:g}"
        if self.maximum is not None and size > self.maximum:
            return f"{text!r} is above the maximum {self.maximum:g}"
        return None


def parse_document(lines: list[str]) -> Document:
    document = Document()
    current: Section | None = None
    for number, raw in enumerate(lines, start=1):
        if raw != raw.rstrip():
            document.report(number, "W003", "trailing whitespace")
        if raw.startswith("\t"):
            document.report(number, "W003", "tab indentation")
        text = raw.strip()
        if not text or text[0] in "#;":
            continue
        if match := SECTION_RE.fullmatch(text):
            name = match["name"]
            if name in document.sections:
                first = document.sections[name].line
                document.report(number, "W002", f"[{name}] first seen on line {first}")
            current = document.sections.setdefault(name, Section(name, number))
        elif match := ENTRY_RE.fullmatch(text):
            key, value = match["key"], match["value"]
            if current is None:
                document.report(number, "E001", f"{key!r} appears before any section")
                continue
            if match["sep"] == ":":
                document.report(number, "W003", f"use '=' rather than ':' for {key!r}")
            if key != key.lower():
                document.report(number, "W003", f"key {key!r} is not lower case")
            if key in current.entries:
                first = current.entries[key].line
                document.report(number, "E002", f"{key!r} already set on line {first}")
            current.entries[key] = Entry(value, number)
        else:
            document.report(number, "E001", f"cannot parse {text!r}")
    return document


def resolve(document: Document, value: str, seen: frozenset[str]) -> str:
    """Expand ${section.key} references, rejecting cycles and dangling names."""

    def substitute(match: re.Match[str]) -> str:
        name = match[1]
        if name in seen:
            raise LookupError(f"reference cycle through {name!r}")
        target = document.entry(name)
        if target is None:
            raise LookupError(f"undefined reference {name!r}")
        return resolve(document, target.value, seen | {name})

    return REFERENCE_RE.sub(substitute, value)


class Linter:
    def __init__(self) -> None:
        self.rules: dict[tuple[str, str], Rule] = {}
        self.disabled: set[str] = set()
        self.totals: Counter[str] = Counter()
        self.files = 0

    def add_rule(self, rule: Rule) -> None:
        self.rules[rule.section, rule.key] = rule

    def rules_for(self, section: str) -> dict[str, Rule]:
        """Rules applying to a section; exact names override wildcards."""
        matching = [r for r in self.rules.values()
                    if fnmatch.fnmatchcase(section, r.section)]
        matching.sort(key=lambda r: r.section == section)
        return {r.key: r for r in matching}

    def check_section(self, document: Document, section: Section) -> None:
        rules = self.rules_for(section.name)
        if not section.entries:
            document.report(section.line, "W004", f"[{section.name}] has no keys")
        for key, entry in section.entries.items():
            try:
                value = resolve(document, entry.value,
                                frozenset({f"{section.name}.{key}"}))
            except LookupError as error:
                document.report(entry.line, "E005", str(error))
                continue
            if SECRET_RE.search(key) and value and "${" not in entry.value:
                document.report(entry.line, "W006", f"{key!r} holds a literal secret")
            if rule := rules.get(key):
                if problem := rule.problem(value):
                    document.report(entry.line, "E004", f"{key}: {problem}")
                elif value == rule.default:
                    document.report(entry.line, "W005", f"{key} equals its default")
            elif rules:
                hint = get_close_matches(key, rules, n=1)
                suffix = f"; did you mean {hint[0]!r}?" if hint else ""
                document.report(entry.line, "W001", f"{key!r}{suffix}")

    def missing_keys(self, document: Document) -> Iterator[tuple[int, str]]:
        for rule in self.rules.values():
            if not rule.required:
                continue
            matches = [s for name, s in document.sections.items()
                       if fnmatch.fnmatchcase(name, rule.section)]
            if not matches and "*" not in rule.section:
                yield 0, f"section [{rule.section}] with key {rule.key!r}"
            for section in matches:
                if rule.key not in section.entries:
                    yield section.line, f"[{section.name}] needs {rule.key!r}"

    def lint(self, filename: str, lines: list[str]) -> None:
        document = parse_document(lines)
        for section in document.sections.values():
            self.check_section(document, section)
        for line, message in self.missing_keys(document):
            document.report(line, "E003", message)
        shown = [f for f in sorted(document.findings) if f.code not in self.disabled]
        for finding in shown:
            print(finding.render(filename))
        counts = Counter(CODES[f.code][0] for f in shown)
        print(f"{filename}: {counts[Severity.ERROR]} error(s), "
              f"{counts[Severity.WARNING]} warning(s)")
        self.totals.update(f.code for f in shown)
        self.files += 1

    def toggle(self, command: str, words: list[str]) -> None:
        if len(words) != 1 or words[0] not in CODES:
            raise ValueError(f"usage: {command} CODE (known codes only)")
        if command == "disable":
            self.disabled.add(words[0])
        else:
            self.disabled.discard(words[0])

    def summary(self) -> None:
        print(f"checked {self.files} file(s), {sum(self.totals.values())} finding(s)")
        for code, count in sorted(self.totals.items(), key=lambda p: (-p[1], p[0])):
            print(f"  {code} {CODES[code][1]:<22}{count:>3}")


def read_body(stream: Iterator[tuple[int, str]]) -> list[str] | None:
    """Consume lines up to 'end'; None means the input ran out first."""
    body = []
    for _, line in stream:
        if line == "end":
            return body
        body.append(line)
    return None


def main() -> None:
    linter = Linter()
    stream = enumerate((line.rstrip("\n") for line in sys.stdin), start=1)
    for number, line in stream:
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        command, *args = words
        try:
            match command:
                case "rule":
                    linter.add_rule(Rule.parse(args))
                case "disable" | "enable":
                    linter.toggle(command, args)
                case "file":
                    body = read_body(stream)
                    if body is None:
                        raise ValueError("file block is missing 'end'")
                    if len(args) != 1:
                        raise ValueError("usage: file NAME")
                    linter.lint(args[0], body)
                case "summary":
                    linter.summary()
                case _:
                    raise ValueError(f"unknown command {command!r}")
        except ValueError as error:
            print(f"input line {number}: {error}")


if __name__ == "__main__":
    main()
