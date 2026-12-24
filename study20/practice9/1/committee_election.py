"""Elect committees by single transferable vote, with limits per group.

An election file is a list of statements:

    election "Allotment Committee" seats 3
    candidate ANN "Ann Archer" group north
    limit north 2               at most two members from the group
    votes 12: ANN > BOB > CAT   twelve identical papers
    withdraw BOB
    count                       run the count and print every round
    result                      print only the members elected
    support ANN                 how the papers rank one candidate

Papers are transferred at a fractional value (weighted inclusive Gregory
method), kept as exact fractions so no vote is lost to rounding.
"""

import re
import sys
from collections import Counter
from fractions import Fraction
from itertools import groupby


class ElectionError(Exception):
    pass


class Candidate:
    def __init__(self, key, name, group, order):
        self.key = key
        self.name = name
        self.group = group
        self.order = order
        self.withdrawn = False

    def __repr__(self):
        return f"Candidate({self.key!r})"


class Paper:
    """A bundle of identical ballot papers, all worth the same."""

    __slots__ = ("ranking", "count", "value")

    def __init__(self, ranking, count):
        self.ranking = ranking
        self.count = count
        self.value = Fraction(1)

    @property
    def weight(self):
        return self.count * self.value

    def copy(self):
        return Paper(self.ranking, self.count)

    def choice(self, hopeful):
        return next((c for c in self.ranking if c in hopeful), None)


class Election:
    def __init__(self, title, seats):
        self.title = title
        self.seats = seats
        self.candidates = {}
        self.limits = {}
        self.papers = []
        self.spoilt = 0

    def add_candidate(self, key, name, group):
        if key in self.candidates:
            raise ElectionError(f"{key} is already a candidate")
        if self.papers:
            raise ElectionError("nominations closed when the first votes came in")
        self.candidates[key] = Candidate(key, name, group, len(self.candidates))

    def candidate(self, key):
        if key not in self.candidates:
            raise ElectionError(f"no candidate {key}")
        return self.candidates[key]

    def withdraw(self, key):
        candidate = self.candidate(key)
        if candidate.withdrawn:
            raise ElectionError(f"{key} has already withdrawn")
        candidate.withdrawn = True

    def limit(self, group, number):
        if all(c.group != group for c in self.candidates.values()):
            raise ElectionError(f"no candidate belongs to {group}")
        self.limits[group] = number

    def add_votes(self, count, keys):
        """Store papers.  Return a remark if part of the ranking is ignored."""
        ranking = []
        remark = None
        for position, key in enumerate(keys, 1):
            candidate = self.candidates.get(key)
            if candidate is None or candidate in ranking:
                why = "unknown" if candidate is None else "repeated"
                remark = f"preference {position} ({key or 'blank'}) is {why}"
                break
            ranking.append(candidate)
        if ranking:
            self.papers.append(Paper(tuple(ranking), count))
            if remark:
                remark += ", later preferences ignored"
        else:
            self.spoilt += count
            remark = f"{remark}, {count} papers spoilt"
        return remark

    def standing(self):
        return [c for c in self.candidates.values() if not c.withdrawn]


class Count:
    """One run of the count.  The election itself is left unchanged."""

    def __init__(self, election):
        self.election = election
        self.hopeful = set(election.standing())
        self.elected = []
        self.history = []
        self.piles = {c: [] for c in self.hopeful}
        self.exhausted = Fraction(0)
        self.rounds = []
        papers = [p.copy() for p in election.papers]
        self.distribute(papers)
        valid = sum(p.weight for p in papers) - self.exhausted
        if not valid:
            raise ElectionError("there are no valid votes to count")
        self.quota = Fraction(int(valid / (election.seats + 1)) + 1)

    def distribute(self, papers):
        for paper in papers:
            chosen = paper.choice(self.hopeful)
            if chosen is None:
                self.exhausted += paper.weight
            else:
                self.piles[chosen].append(paper)

    def tally(self):
        return {c: sum((p.weight for p in self.piles[c]), Fraction(0))
                for c in self.hopeful}

    def run(self):
        self.bar_full_groups()
        while self.hopeful and len(self.elected) < self.election.seats:
            tally = self.tally()
            self.history.append(tally)
            self.rounds.append((tally, self.exhausted, self.step(tally)))
        return self

    def step(self, tally):
        """Do the one action this round calls for and describe it."""
        vacancies = self.election.seats - len(self.elected)
        leader = self.pick(tally, max)
        if tally[leader] >= self.quota:
            surplus = tally[leader] - self.quota
            action = f"{leader.name} elected"
            if surplus:
                action += f", surplus {show(surplus)}"
            self.elect(leader, surplus / tally[leader])
        elif len(self.hopeful) <= vacancies:
            action = f"{leader.name} elected without quota"
            self.elect(leader, Fraction(0))
        else:
            loser = self.pick(tally, min)
            action = f"{loser.name} excluded"
            self.remove(loser)
        barred = self.bar_full_groups()
        if barred:
            action += "; group full: " + ", ".join(c.name for c in barred)
        return action

    def pick(self, tally, best):
        """Break ties by the latest earlier round that differs, then by order."""
        target = best(tally.values())
        tied = [c for c in tally if tally[c] == target]
        for earlier in reversed(self.history[:-1]):
            if len(tied) == 1:
                break
            target = best(earlier[c] for c in tied)
            tied = [c for c in tied if earlier[c] == target]
        return best(tied, key=lambda c: -c.order)

    def elect(self, candidate, factor):
        self.elected.append(candidate)
        papers = self.piles.pop(candidate)
        self.hopeful.remove(candidate)
        if factor:
            for paper in papers:
                paper.value *= factor
            self.distribute(papers)

    def remove(self, candidate):
        self.hopeful.remove(candidate)
        self.distribute(self.piles.pop(candidate))

    def bar_full_groups(self):
        members = Counter(c.group for c in self.elected)
        barred = sorted(
            (c for c in self.hopeful
             if members[c.group] >= self.election.limits.get(c.group, sys.maxsize)),
            key=lambda c: c.order)
        self.hopeful.difference_update(barred)
        for candidate in barred:
            self.distribute(self.piles.pop(candidate))
        return barred


def show(votes):
    return f"{float(votes):.2f}" if votes.denominator > 1 else str(votes)


class Report:
    def __init__(self, election):
        self.election = election

    def heading(self):
        text = f"{self.election.title} ({self.election.seats} seats)"
        yield text
        yield "=" * len(text)

    def full(self, count):
        yield from self.heading()
        total = sum(p.count for p in self.election.papers)
        yield f"valid {total}, spoilt {self.election.spoilt}, quota {count.quota}"
        for number, (tally, exhausted, action) in enumerate(count.rounds, 1):
            yield f"round {number}: {action}"
            order = sorted(tally, key=lambda c: (-tally[c], c.order))
            for candidate in order:
                yield f"    {candidate.name:<18}{show(tally[candidate]):>8}"
            if exhausted:
                yield f"    {'(exhausted)':<18}{show(exhausted):>8}"
        yield from self.members(count)

    def members(self, count):
        names = [f"{c.name} [{c.group}]" for c in count.elected]
        yield "elected: " + (", ".join(names) or "nobody")
        empty = self.election.seats - len(names)
        if empty:
            yield f"vacant seats: {empty}"

    def support(self, candidate):
        places = []
        for paper in self.election.papers:
            if candidate in paper.ranking:
                places.append((paper.ranking.index(candidate) + 1, paper.count))
        places.sort()
        parts = [f"{sum(n for _, n in papers)} at place {place}"
                 for place, papers in groupby(places, key=lambda p: p[0])]
        status = " (withdrawn)" if candidate.withdrawn else ""
        yield f"{candidate.name}{status}: " + (", ".join(parts) or "on no paper")


class Clerk:
    """Matches statements against patterns and keeps the current election."""

    def __init__(self):
        self.election = None
        self.statements = [
            (re.compile(pattern + r"\s*", re.VERBOSE), action)
            for pattern, action in (
                (r'election \s+ "([^"]+)" \s+ seats \s+ (\d+)', self.open),
                (r'candidate \s+ (\w+) \s+ "([^"]+)" \s+ group \s+ (\w+)', self.nominate),
                (r"limit \s+ (\w+) \s+ (\d+)", self.limit),
                (r"votes \s+ (\d+) \s* : (.*)", self.votes),
                (r"withdraw \s+ (\w+)", self.withdraw),
                (r"(count|result)", self.count),
                (r"support \s+ (\w+)", self.support),
            )]

    def execute(self, line):
        for pattern, action in self.statements:
            match = pattern.fullmatch(line)
            if match:
                if self.election is None and action != self.open:
                    raise ElectionError("open an election first")
                return action(*match.groups()) or ()
        raise ElectionError(f"cannot understand: {line}")

    def open(self, title, seats):
        if int(seats) == 0:
            raise ElectionError("a committee needs at least one seat")
        self.election = Election(title, int(seats))

    def nominate(self, key, name, group):
        self.election.add_candidate(key, name, group)

    def limit(self, group, number):
        self.election.limit(group, int(number))

    def votes(self, count, ranking):
        if int(count) == 0:
            raise ElectionError("a bundle needs at least one paper")
        keys = [key.strip() for key in ranking.split(">")]
        remark = self.election.add_votes(int(count), keys)
        return [f"note: {remark}"] if remark else []

    def withdraw(self, key):
        self.election.withdraw(key)
        return [f"{self.election.candidate(key).name} withdraws"]

    def count(self, word):
        count = Count(self.election).run()
        report = Report(self.election)
        if word == "count":
            return report.full(count)
        return report.members(count)

    def support(self, key):
        return Report(self.election).support(self.election.candidate(key))


def main():
    clerk = Clerk()
    for number, line in enumerate(sys.stdin, 1):
        statement = line.partition("#")[0].strip()
        if not statement:
            continue
        try:
            for text in clerk.execute(statement):
                print(text)
        except ElectionError as error:
            print(f"error on line {number}: {error}")


if __name__ == "__main__":
    main()
