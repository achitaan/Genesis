"""A backtracking dependency resolver with semantic versions.

Input:
    pkg NAME VERSION [deps: NAME CONSTRAINT, ...] [yanked]
    require NAME CONSTRAINT        a root requirement
    pin NAME VERSION               prefer this locked version when possible
    resolve                        solve the current requirements
    drop NAME                      remove a root requirement
    outdated                       compare the last solution with the newest releases

Constraints are comma-free terms joined by '&', alternatives joined by '||':
    *  1.2.3  =1.2.3  >=1.0  <2  ^1.4  ~1.4.2  !=1.5.0
"""
from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from functools import total_ordering

VERSION_RE = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.]+))?")
TERM_RE = re.compile(r"(\^|~|>=|<=|!=|>|<|=)?\s*(\S+)")
NAME_RE = re.compile(r"[a-z][a-z0-9_-]*")


class ParseError(ValueError):
    pass


@total_ordering
@dataclass(frozen=True)
class Version:
    major: int
    minor: int = 0
    patch: int = 0
    pre: str = ""

    @classmethod
    def parse(cls, text: str) -> Version:
        found = VERSION_RE.fullmatch(text)
        if not found:
            raise ParseError(f"invalid version '{text}'")
        major, minor, patch, pre = found.groups()
        return cls(int(major), int(minor or 0), int(patch or 0), pre or "")

    @property
    def core(self) -> tuple[int, int, int]:
        return self.major, self.minor, self.patch

    def _key(self) -> tuple:
        # a release sorts after all of its pre-releases
        parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in self.pre.split("."))
        return (self.core, not self.pre, parts)

    def __lt__(self, other: Version) -> bool:
        return self._key() < other._key()

    def __str__(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        return f"{base}-{self.pre}" if self.pre else base


@dataclass(frozen=True)
class Term:
    op: str
    version: Version

    def allows(self, candidate: Version) -> bool:
        v = self.version
        match self.op:
            case "=":
                return candidate == v
            case "!=":
                return candidate != v
            case ">":
                return candidate > v
            case ">=":
                return candidate >= v
            case "<":
                return candidate < v
            case "<=":
                return candidate <= v
            case "^":
                if v.major:
                    ceiling = (v.major + 1, 0, 0)
                elif v.minor:
                    ceiling = (0, v.minor + 1, 0)
                else:
                    ceiling = (0, 0, v.patch + 1)
                return v <= candidate and candidate.core < ceiling
            case "~":
                return v <= candidate and candidate.core < (v.major, v.minor + 1, 0)
        raise AssertionError(self.op)


@dataclass(frozen=True)
class Constraint:
    text: str
    alternatives: tuple[tuple[Term, ...], ...]

    @classmethod
    def parse(cls, text: str) -> Constraint:
        text = text.strip()
        if not text:
            raise ParseError("empty constraint")
        alternatives = []
        for branch in text.split("||"):
            terms = []
            for piece in branch.split("&"):
                piece = piece.strip()
                if piece == "*":
                    continue
                found = TERM_RE.fullmatch(piece)
                if not found:
                    raise ParseError(f"invalid constraint '{text}'")
                terms.append(Term(found[1] or "=", Version.parse(found[2])))
            alternatives.append(tuple(terms))
        return cls(text, tuple(alternatives))

    def allows(self, version: Version) -> bool:
        # pre-releases must be asked for explicitly
        def branch_ok(terms: tuple[Term, ...]) -> bool:
            if version.pre and not any(t.version.pre and t.version.core == version.core for t in terms):
                return False
            return all(t.allows(version) for t in terms)

        return any(map(branch_ok, self.alternatives))


@dataclass(frozen=True)
class Release:
    name: str
    version: Version
    deps: tuple[tuple[str, Constraint], ...]
    yanked: bool = False


@dataclass(frozen=True)
class Demand:
    name: str
    constraint: Constraint
    source: str  # "root" or "pkg version"


class Resolver:
    def __init__(self, index: dict[str, dict[Version, Release]], pins: dict[str, Version]) -> None:
        self.index = index
        self.pins = pins
        self.steps = 0
        self.backtracks = 0
        self.deepest: tuple[int, str] = (-1, "")

    def candidates(self, name: str, demands: list[Demand]) -> Iterator[Release]:
        releases = self.index.get(name, {})
        pinned = self.pins.get(name)
        order = sorted(releases, reverse=True)
        if pinned in releases:
            order.remove(pinned)
            order.insert(0, pinned)
        for version in order:
            release = releases[version]
            if release.yanked and version != pinned:
                continue
            if all(d.constraint.allows(version) for d in demands):
                yield release

    def explain(self, name: str, demands: list[Demand]) -> str:
        wants = "; ".join(f"{d.source} wants {d.constraint.text}" for d in demands)
        if name not in self.index:
            return f"unknown package {name} ({wants})"
        return f"no version of {name} satisfies: {wants}"

    def solve(self, chosen: dict[str, Release], demands: list[Demand]) -> dict[str, Release] | None:
        self.steps += 1
        if self.steps > 5000:
            raise ParseError("search limit reached")
        by_name: dict[str, list[Demand]] = {}
        for demand in demands:
            by_name.setdefault(demand.name, []).append(demand)
        open_names = [n for n in by_name if n not in chosen]
        if not open_names:
            return chosen
        # decide the most constrained package first
        options = {n: list(self.candidates(n, by_name[n])) for n in open_names}
        name = min(open_names, key=lambda n: (len(options[n]), n))
        if not options[name] and len(chosen) > self.deepest[0]:
            self.deepest = (len(chosen), self.explain(name, by_name[name]))
        for release in options[name]:
            extra = [Demand(dep, c, f"{name} {release.version}") for dep, c in release.deps]
            clash = next(
                (d for d in extra if d.name in chosen and not d.constraint.allows(chosen[d.name].version)),
                None,
            )
            if clash:
                if len(chosen) > self.deepest[0]:
                    picked = chosen[clash.name].version
                    message = f"{clash.source} wants {clash.name} {clash.constraint.text}, but {picked} is selected"
                    self.deepest = (len(chosen), message)
            else:
                result = self.solve({**chosen, name: release}, demands + extra)
                if result is not None:
                    return result
            self.backtracks += 1
        return None


def install_order(solution: dict[str, Release]) -> tuple[list[str], list[str]]:
    """Dependencies first. Returns the order and any cycles that were cut."""
    order: list[str] = []
    cycles: list[str] = []
    state: dict[str, int] = {}

    def visit(name: str, trail: list[str]) -> None:
        if state.get(name) == 2:
            return
        if state.get(name) == 1:
            cycles.append(" -> ".join(trail[trail.index(name):] + [name]))
            return
        state[name] = 1
        for dep, _ in sorted(solution[name].deps, key=lambda d: d[0]):
            visit(dep, trail + [name])
        state[name] = 2
        order.append(name)

    for name in sorted(solution):
        visit(name, [])
    return order, cycles


class Shell:
    def __init__(self) -> None:
        self.index: dict[str, dict[Version, Release]] = {}
        self.roots: dict[str, Constraint] = {}
        self.pins: dict[str, Version] = {}
        self.solution: dict[str, Release] = {}

    def execute(self, line: str) -> None:
        verb, _, rest = line.partition(" ")
        args = rest.split()
        if verb == "pkg":
            self.publish(rest)
        elif verb == "require" and len(args) >= 2:
            self.roots[args[0]] = Constraint.parse(rest.split(maxsplit=1)[1])
        elif verb == "pin" and len(args) == 2:
            version = Version.parse(args[1])
            if version not in self.index.get(args[0], {}):
                raise ParseError(f"cannot pin unpublished {args[0]} {version}")
            self.pins[args[0]] = version
        elif verb == "drop" and len(args) == 1:
            if self.roots.pop(args[0], None) is None:
                raise ParseError(f"{args[0]} is not required")
        elif verb == "resolve" and not args:
            self.resolve()
        elif verb == "outdated" and not args:
            self.outdated()
        else:
            raise ParseError(f"unrecognised command '{line}'")

    def publish(self, rest: str) -> None:
        head, _, dep_text = rest.partition("deps:")
        words = head.split()
        yanked = False
        if dep_text.rstrip().endswith("yanked"):
            yanked, dep_text = True, dep_text.rstrip().removesuffix("yanked")
        elif words[2:] == ["yanked"]:
            yanked, words = True, words[:2]
        if len(words) != 2 or not NAME_RE.fullmatch(words[0]):
            raise ParseError("expected: pkg NAME VERSION [deps: ...]")
        name, version = words[0], Version.parse(words[1])
        deps = []
        for item in filter(None, (s.strip() for s in dep_text.split(","))):
            dep, _, spec = item.partition(" ")
            if not NAME_RE.fullmatch(dep):
                raise ParseError(f"bad dependency name '{dep}'")
            deps.append((dep, Constraint.parse(spec or "*")))
        releases = self.index.setdefault(name, {})
        if version in releases:
            raise ParseError(f"{name} {version} already published")
        releases[version] = Release(name, version, tuple(deps), yanked)

    def resolve(self) -> None:
        print("resolve " + ", ".join(f"{n} {c.text}" for n, c in sorted(self.roots.items())))
        resolver = Resolver(self.index, self.pins)
        demands = [Demand(n, c, "root") for n, c in self.roots.items()]
        solution = resolver.solve({}, demands)
        if solution is None:
            self.solution = {}
            print(f"  FAILED: {resolver.deepest[1]}")
        else:
            self.solution = solution
            order, cycles = install_order(solution)
            for position, name in enumerate(order, 1):
                release = solution[name]
                notes = [n for n, on in (("pinned", self.pins.get(name) == release.version),
                                         ("yanked", release.yanked)) if on]
                suffix = f"  ({', '.join(notes)})" if notes else ""
                print(f"  {position:>2}. {name} {release.version}{suffix}")
            for cycle in cycles:
                print(f"  note: dependency cycle {cycle}")
        print(f"  search: {resolver.steps} nodes, {resolver.backtracks} backtracks")

    def outdated(self) -> None:
        if not self.solution:
            print("outdated: nothing resolved")
            return
        print("outdated:")
        behind = 0
        for name, release in sorted(self.solution.items()):
            stable = [v for v, r in self.index[name].items() if not v.pre and not r.yanked]
            if stable and (latest := max(stable)) > release.version:
                kind = "major" if latest.major > release.version.major else "minor/patch"
                print(f"  {name}: {release.version} -> {latest} ({kind})")
                behind += 1
        if not behind:
            print("  everything is current")


def main() -> None:
    shell = Shell()
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            shell.execute(line)
        except ParseError as exc:
            print(f"line {number}: {exc}")


if __name__ == "__main__":
    main()
