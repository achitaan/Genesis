#!/usr/bin/env python3
"""A make-like build planner working on imaginary files and a logical clock.

Rule syntax:
    NAME = value                      variable, used as $(NAME)
    target ...: prerequisite ...      a rule; '%' makes it a pattern
        @cost N                       indented settings for the rule above
        command                       ($@ target, $< first input, $^ all inputs)
Directives:
    !source FILE...     files that exist          !touch FILE...   modify them
    !build TARGET...    run what is out of date   !dry TARGET...   only show it
    !why TARGET         explain staleness         !order TARGET    build order
    !path TARGET        critical path by cost     !clean
"""

import fnmatch
import re
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field


class BuildError(Exception):
    pass


@dataclass
class Rule:
    target: str
    inputs: list[str]
    commands: list[str] = field(default_factory=list)
    cost: int = 1

    @property
    def is_pattern(self):
        return "%" in self.target

    def instantiate(self, name):
        """A concrete copy of a pattern rule for name, or None."""
        head, _, tail = self.target.partition("%")
        if not fnmatch.fnmatchcase(name, f"{head}?*{tail}"):
            return None
        stem = name[len(head):len(name) - len(tail)]
        inputs = [i.replace("%", stem) for i in self.inputs]
        return Rule(name, inputs, self.commands, self.cost)


class Project:
    def __init__(self):
        self.variables = {}
        self.rules = {}
        self.patterns = []
        self.stamps = {}
        self.clock = 0
        self.open_rules = []

    def expand(self, text, seen=()):
        def lookup(match):
            name = match[1]
            if name in seen:
                raise BuildError(f"variable {name} refers to itself")
            if name not in self.variables:
                raise BuildError(f"undefined variable {name}")
            return self.expand(self.variables[name], (*seen, name))

        return re.sub(r"\$\((\w+)\)", lookup, text)

    def add_rule(self, line):
        left, _, right = line.partition(":")
        targets = self.expand(left).split()
        inputs = self.expand(right).split()
        if not targets:
            raise BuildError("rule without a target")
        made = []
        for target in targets:
            if target.count("%") > 1:
                raise BuildError(f"too many '%' in {target}")
            rule = Rule(target, inputs)
            if rule.is_pattern:
                self.patterns.append(rule)
            elif target in self.rules:
                raise BuildError(f"duplicate rule for {target}")
            else:
                self.rules[target] = rule
            made.append(rule)
        self.open_rules = made

    def add_recipe_line(self, text):
        if not self.open_rules:
            raise BuildError("command outside of a rule")
        if text.startswith("@"):
            match text.split():
                case ["@cost", value] if value.isdigit():
                    for rule in self.open_rules:
                        rule.cost = int(value)
                case _:
                    raise BuildError(f"bad setting {text}")
            return
        for rule in self.open_rules:
            rule.commands.append(text)

    def rule_for(self, name):
        if name in self.rules:
            return self.rules[name]
        for pattern in self.patterns:
            rule = pattern.instantiate(name)
            # A pattern only applies if its inputs can be had.
            if rule and all(self.obtainable(i, {name}) for i in rule.inputs):
                return rule
        return None

    def obtainable(self, name, visiting):
        if name in self.stamps or name in self.rules:
            return True
        # The depth limit stops patterns such as "%: %.x" from recursing for ever.
        if name in visiting or len(visiting) > 20:
            return False
        for pattern in self.patterns:
            rule = pattern.instantiate(name)
            if rule and all(self.obtainable(i, visiting | {name}) for i in rule.inputs):
                return True
        return False

    def plan(self, goals):
        """Return (name, rule) pairs, dependencies before dependants."""
        order, done, stack = [], set(), []

        @contextmanager
        def visiting(name):
            if name in stack:
                cycle = stack[stack.index(name):] + [name]
                raise BuildError(f"dependency cycle: {' -> '.join(cycle)}")
            stack.append(name)
            try:
                yield
            finally:
                stack.pop()

        def walk(name, needed_by):
            if name in done:
                return
            rule = self.rule_for(name)
            if rule is None:
                if name not in self.stamps:
                    suffix = f", needed by {needed_by}" if needed_by else ""
                    raise BuildError(f"no rule to make {name}{suffix}")
            else:
                with visiting(name):
                    for dependency in rule.inputs:
                        walk(dependency, name)
            done.add(name)
            order.append((name, rule))

        for goal in goals:
            walk(goal, None)
        return order

    def stale_reason(self, name, rule, rebuilt):
        if name not in self.stamps:
            return "it does not exist"
        for dependency in rule.inputs:
            if dependency in rebuilt:
                return f"{dependency} will be rebuilt"
            if self.stamps.get(dependency, 0) > self.stamps[name]:
                return f"{dependency} is newer"
        return None

    def outdated(self, goals):
        rebuilt = {}
        for name, rule in self.plan(goals):
            if rule and (reason := self.stale_reason(name, rule, rebuilt)):
                rebuilt[name] = (rule, reason)
        return rebuilt

    def recipe(self, rule):
        automatic = {
            "$@": rule.target,
            "$<": rule.inputs[0] if rule.inputs else "",
            "$^": " ".join(dict.fromkeys(rule.inputs)),
        }
        for command in rule.commands:
            for symbol, value in automatic.items():
                command = command.replace(symbol, value)
            yield self.expand(command)

    def build(self, goals, dry=False):
        work = self.outdated(goals)
        if not work:
            print("nothing to be done")
            return
        # Expand everything first so that a bad recipe leaves no half build.
        steps = [(name, rule, list(self.recipe(rule))) for name, (rule, _) in work.items()]
        for name, rule, commands in steps:
            for command in commands:
                print(f"  {command}")
            if not dry:
                self.clock += 1
                self.stamps[name] = self.clock
        total = sum(rule.cost for _, rule, _ in steps)
        verb = "would build" if dry else "built"
        print(f"{verb} {len(steps)} target(s), cost {total}")

    def critical_path(self, goal):
        best = {}
        for name, rule in self.plan([goal]):
            if rule is None:
                best[name] = (0, [name])
                continue
            cost, path = max((best[i] for i in rule.inputs), default=(0, []),
                             key=lambda item: item[0])
            best[name] = (cost + rule.cost, path + [name])
        return best[goal]

    def touch(self, names, create):
        for name in names:
            if not create and name not in self.stamps:
                raise BuildError(f"{name} does not exist")
            if create and name in self.rules:
                raise BuildError(f"{name} is a target, not a source")
            self.clock += 1
            self.stamps[name] = self.clock

    def directive(self, line):
        verb, *args = line.split()
        self.open_rules = []
        match verb, args:
            case "!source", [_, *_]:
                self.touch(args, create=True)
            case "!touch", [_, *_]:
                self.touch(args, create=False)
            case "!build" | "!dry", [_, *_]:
                self.build(args, dry=verb == "!dry")
            case "!why", [target]:
                work = self.outdated([target])
                if not work:
                    print(f"{target} is up to date")
                for name, (_, reason) in work.items():
                    print(f"{name}: {reason}")
            case "!order", [target]:
                print(" ".join(name for name, _ in self.plan([target])))
            case "!path", [target]:
                cost, path = self.critical_path(target)
                print(f"critical path ({cost}): {' -> '.join(path)}")
            case "!clean", []:
                made = [n for n in self.stamps if self.rule_for(n)]
                for name in made:
                    del self.stamps[name]
                print(f"removed {len(made)} file(s)")
            case _:
                raise BuildError(f"bad directive: {line}")

    def feed(self, raw):
        line = raw.split("#", 1)[0].rstrip()
        if not line:
            return
        if line[0].isspace():
            self.add_recipe_line(line.strip())
        elif line.startswith("!"):
            self.directive(line)
        elif assignment := re.fullmatch(r"(\w+)\s*=\s*(.*)", line):
            self.variables[assignment[1]] = assignment[2]
            self.open_rules = []
        elif ":" in line:
            self.open_rules = []
            self.add_rule(line)
        else:
            self.open_rules = []
            raise BuildError(f"cannot parse: {line}")


def main():
    project = Project()
    for number, raw in enumerate(sys.stdin, 1):
        try:
            project.feed(raw)
        except BuildError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
