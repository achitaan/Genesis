"""Package version resolver.

Reads a package index and a list of requirements from stdin, one command per
line, and finds a consistent set of versions by backtracking search.

Commands:
    package NAME VERSION [: DEP [CONSTRAINT...], ...]
    yank NAME VERSION             hide a version from new resolutions
    require NAME [CONSTRAINT...]  add or replace a root requirement
    drop NAME                     remove a root requirement
    pin NAME VERSION              force one version whenever NAME is needed
    unpin NAME
    strategy newest|oldest        order in which candidates are tried
    versions NAME [CONSTRAINT...] list matching versions
    resolve                       solve and show changes since the last solution
    why NAME                      show the chains that pull NAME in
    outdated                      show installed packages with newer releases

Constraints: =1.2.0  !=1.2.0  >=1.0  >1.0  <=2.0  <2.0  ^1.2 (same major)
~1.2.3 (same minor).  All constraints after a name must hold.
"""

from __future__ import annotations

import operator
import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import total_ordering

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_-]*")
VERSION_PATTERN = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([a-z0-9]+))?")
CONSTRAINT_PATTERN = re.compile(r"(>=|<=|!=|=|>|<|\^|~)(.+)")
MAX_STEPS = 10_000


class CommandError(Exception):
    """A problem with one input line."""


class ResolutionError(Exception):
    """No consistent set of versions exists."""


@total_ordering
@dataclass(frozen=True)
class Version:
    major: int
    minor: int = 0
    patch: int = 0
    prerelease: str = ""

    @classmethod
    def parse(cls, text: str) -> Version:
        match = VERSION_PATTERN.fullmatch(text)
        if match is None:
            raise CommandError(f"invalid version '{text}'")
        major, minor, patch, prerelease = match.groups()
        return cls(int(major), int(minor or 0), int(patch or 0), prerelease or "")

    def _sort_key(self) -> tuple[int, int, int, bool, str]:
        # A release sorts after all of its own prereleases.
        return self.major, self.minor, self.patch, not self.prerelease, self.prerelease

    def __lt__(self, other: Version) -> bool:
        return self._sort_key() < other._sort_key()

    def __str__(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        return f"{base}-{self.prerelease}" if self.prerelease else base


COMPARISONS: dict[str, Callable[[Version, Version], bool]] = {
    "=": operator.eq,
    "!=": operator.ne,
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
}


@dataclass(frozen=True)
class Constraint:
    symbol: str
    version: Version

    @classmethod
    def parse(cls, text: str) -> Constraint:
        match = CONSTRAINT_PATTERN.fullmatch(text)
        if match is None:
            raise CommandError(f"invalid constraint '{text}'")
        return cls(match[1], Version.parse(match[2]))

    def allows(self, candidate: Version) -> bool:
        base = self.version
        if self.symbol == "^":
            return candidate >= base and candidate.major == base.major
        if self.symbol == "~":
            same_minor = (candidate.major, candidate.minor) == (base.major, base.minor)
            return candidate >= base and same_minor
        return COMPARISONS[self.symbol](candidate, base)

    def __str__(self) -> str:
        return f"{self.symbol}{self.version}"


@dataclass(frozen=True)
class Requirement:
    """A package name together with the constraints its version must meet."""

    name: str
    constraints: tuple[Constraint, ...] = ()

    @classmethod
    def parse(cls, words: list[str]) -> Requirement:
        if not words:
            raise CommandError("missing package name")
        name, *constraints = words
        return cls(check_name(name), tuple(map(Constraint.parse, constraints)))

    def allows(self, candidate: Version) -> bool:
        if candidate.prerelease and not self._mentions_prerelease():
            return False
        return all(constraint.allows(candidate) for constraint in self.constraints)

    def _mentions_prerelease(self) -> bool:
        return any(constraint.version.prerelease for constraint in self.constraints)

    def __str__(self) -> str:
        return " ".join([self.name, *map(str, self.constraints)])


@dataclass
class Release:
    name: str
    version: Version
    dependencies: tuple[Requirement, ...]
    yanked: bool = False


@dataclass
class PackageIndex:
    """All known releases, by package name and version."""

    releases: dict[str, dict[Version, Release]] = field(
        default_factory=lambda: defaultdict(dict)
    )

    def add(self, release: Release) -> None:
        versions = self.releases[release.name]
        if release.version in versions:
            raise CommandError(f"{release.name} {release.version} already exists")
        versions[release.version] = release

    def get(self, name: str, version: Version) -> Release:
        try:
            return self.of_package(name)[version]
        except KeyError:
            raise CommandError(f"no release {name} {version}") from None

    def of_package(self, name: str) -> dict[Version, Release]:
        if name not in self.releases:
            raise CommandError(f"unknown package '{name}'")
        return self.releases[name]

    def available(self, name: str) -> list[Version]:
        """Versions of a package that are not yanked, oldest first."""
        releases = self.releases.get(name, {})
        return sorted(v for v, release in releases.items() if not release.yanked)


@dataclass(frozen=True)
class Demand:
    """A requirement and who asked for it, kept for error messages."""

    requirement: Requirement
    source: str

    def __str__(self) -> str:
        return f"{self.source} needs {self.requirement}"


class Resolver:
    """Depth-first search over candidate versions."""

    def __init__(
        self, index: PackageIndex, pins: Mapping[str, Version], newest_first: bool
    ) -> None:
        self.index = index
        self.pins = pins
        self.newest_first = newest_first
        self.steps = 0
        self.first_conflict: str | None = None

    def solve(self, roots: list[Requirement]) -> dict[str, Version]:
        demands = [Demand(requirement, "root") for requirement in roots]
        solution = self._search(demands, {})
        if solution is None:
            raise ResolutionError(self.first_conflict or "no solution")
        return solution

    def _search(
        self, demands: list[Demand], chosen: dict[str, Version]
    ) -> dict[str, Version] | None:
        name = next(
            (d.requirement.name for d in demands if d.requirement.name not in chosen),
            None,
        )
        if name is None:
            return chosen
        relevant = [d for d in demands if d.requirement.name == name]
        candidates = self._candidates(name, relevant)
        if not candidates:
            self._record_conflict(name, relevant)
            return None
        for version in candidates:
            self.steps += 1
            if self.steps > MAX_STEPS:
                raise ResolutionError(f"gave up after {MAX_STEPS} steps")
            added = self._dependency_demands(name, version)
            extended = chosen | {name: version}
            if not self._compatible(added, extended, demands):
                continue
            solution = self._search(demands + added, extended)
            if solution is not None:
                return solution
        return None

    def _candidates(self, name: str, demands: list[Demand]) -> list[Version]:
        if name in self.pins:
            versions = [self.pins[name]]
        else:
            versions = self.index.available(name)
        matching = [
            version
            for version in versions
            if all(demand.requirement.allows(version) for demand in demands)
        ]
        return matching[::-1] if self.newest_first else matching

    def _dependency_demands(self, name: str, version: Version) -> list[Demand]:
        release = self.index.get(name, version)
        source = f"{name} {version}"
        return [Demand(requirement, source) for requirement in release.dependencies]

    def _compatible(
        self, added: list[Demand], chosen: dict[str, Version], demands: list[Demand]
    ) -> bool:
        for demand in added:
            name = demand.requirement.name
            if name in chosen and not demand.requirement.allows(chosen[name]):
                earlier = [d for d in demands if d.requirement.name == name]
                self._record_conflict(name, [*earlier, demand])
                return False
        return True

    def _record_conflict(self, name: str, demands: list[Demand]) -> None:
        if self.first_conflict is not None:
            return
        reasons = "; ".join(map(str, demands))
        if name not in self.index.releases:
            reasons += " (package does not exist)"
        elif name in self.pins:
            reasons += f" (pinned to {self.pins[name]})"
        self.first_conflict = f"no version of {name}: {reasons}"


class Workspace:
    """Holds the session state and carries out commands."""

    def __init__(self) -> None:
        self.index = PackageIndex()
        self.roots: dict[str, Requirement] = {}
        self.pins: dict[str, Version] = {}
        self.newest_first = True
        self.installed: dict[str, Version] = {}
        self.commands: dict[str, Callable[[str], None]] = {
            "package": self.do_package,
            "yank": self.do_yank,
            "require": self.do_require,
            "drop": self.do_drop,
            "pin": self.do_pin,
            "unpin": self.do_unpin,
            "strategy": self.do_strategy,
            "versions": self.do_versions,
            "resolve": self.do_resolve,
            "why": self.do_why,
            "outdated": self.do_outdated,
        }

    def execute(self, line: str) -> None:
        command, _, rest = line.partition(" ")
        handler = self.commands.get(command)
        if handler is None:
            raise CommandError(f"unknown command '{command}'")
        handler(rest.strip())

    def do_package(self, rest: str) -> None:
        head, colon, tail = rest.partition(":")
        name, version = parse_name_version(head)
        clauses = tail.split(",") if colon else []
        dependencies = tuple(Requirement.parse(clause.split()) for clause in clauses)
        if any(dependency.name == name for dependency in dependencies):
            raise CommandError(f"{name} cannot depend on itself")
        self.index.add(Release(name, version, dependencies))

    def do_yank(self, rest: str) -> None:
        release = self.index.get(*parse_name_version(rest))
        if release.yanked:
            raise CommandError(f"{release.name} {release.version} is already yanked")
        release.yanked = True

    def do_require(self, rest: str) -> None:
        requirement = Requirement.parse(rest.split())
        self.roots[requirement.name] = requirement

    def do_drop(self, rest: str) -> None:
        if self.roots.pop(rest, None) is None:
            raise CommandError(f"'{rest}' is not required")

    def do_pin(self, rest: str) -> None:
        name, version = parse_name_version(rest)
        self.index.get(name, version)
        self.pins[name] = version

    def do_unpin(self, rest: str) -> None:
        if self.pins.pop(rest, None) is None:
            raise CommandError(f"'{rest}' is not pinned")

    def do_strategy(self, rest: str) -> None:
        if rest not in ("newest", "oldest"):
            raise CommandError(f"unknown strategy '{rest}'")
        self.newest_first = rest == "newest"

    def do_versions(self, rest: str) -> None:
        requirement = Requirement.parse(rest.split())
        releases = self.index.of_package(requirement.name)
        labels = [
            f"{version} (yanked)" if releases[version].yanked else str(version)
            for version in sorted(releases)
            if requirement.allows(version)
        ]
        print(f"{requirement}: {', '.join(labels) or 'none'}")

    def do_resolve(self, rest: str) -> None:
        reject_arguments(rest)
        resolver = Resolver(self.index, self.pins, self.newest_first)
        try:
            solution = resolver.solve(list(self.roots.values()))
        except ResolutionError as error:
            print(f"cannot resolve: {error}")
            return
        print(f"resolved {len(solution)} packages in {resolver.steps} steps")
        for change in describe_changes(self.installed, solution):
            print(f"  {change}")
        self.installed = solution

    def do_why(self, rest: str) -> None:
        if rest not in self.installed:
            raise CommandError(f"'{rest}' is not installed")
        print(f"why {rest} {self.installed[rest]}:")
        for chain in self._chains_to(rest, ()):
            print(f"  {' -> '.join(chain)}")

    def _chains_to(self, name: str, below: tuple[str, ...]) -> Iterator[tuple[str, ...]]:
        """Yield each path from a root requirement down to the first name asked."""
        chain = (name, *below)
        if name in self.roots:
            yield ("root", *chain)
        for parent in sorted(self.installed):
            if parent in chain:
                continue
            release = self.index.get(parent, self.installed[parent])
            if any(dependency.name == name for dependency in release.dependencies):
                yield from self._chains_to(parent, chain)

    def do_outdated(self, rest: str) -> None:
        reject_arguments(rest)
        stale = 0
        for name, current in sorted(self.installed.items()):
            stable = [v for v in self.index.available(name) if not v.prerelease]
            latest = max(stable, default=current)
            if latest > current:
                stale += 1
                note = " (pinned)" if name in self.pins else ""
                print(f"outdated {name}: {current} < {latest}{note}")
        if not stale:
            print("everything is up to date")


def check_name(text: str) -> str:
    if NAME_PATTERN.fullmatch(text) is None:
        raise CommandError(f"invalid package name '{text}'")
    return text


def parse_name_version(text: str) -> tuple[str, Version]:
    words = text.split()
    if len(words) != 2:
        raise CommandError("expected NAME VERSION")
    return check_name(words[0]), Version.parse(words[1])


def reject_arguments(rest: str) -> None:
    if rest:
        raise CommandError(f"unexpected argument '{rest}'")


def describe_changes(
    old: Mapping[str, Version], new: Mapping[str, Version]
) -> Iterator[str]:
    for name in sorted(old.keys() | new.keys()):
        before, after = old.get(name), new.get(name)
        if before is None:
            yield f"+ {name} {after}"
        elif after is None:
            yield f"- {name} {before}"
        elif before == after:
            yield f"= {name} {after}"
        else:
            verb = "upgrade" if after > before else "downgrade"
            yield f"~ {name} {before} -> {after} ({verb})"


def main() -> None:
    workspace = Workspace()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            workspace.execute(line)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
