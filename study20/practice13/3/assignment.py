"""Assign volunteers to tasks at minimum total cost (Hungarian algorithm).

Input lines:
    task NAME [SLOTS]                 a task needing SLOTS people (default 1)
    person NAME TASK=COST ...         lower cost means a better fit
    forbid PERSON TASK
    require PERSON TASK
    solve

Anyone may be left idle and any slot may stay empty, but filling as many
slots as possible always comes before keeping the cost low.
"""

import sys

MAX_COST = 1000


def hungarian(cost):
    """Return, for each row of a rows <= columns matrix, its chosen column."""
    n, m = len(cost), len(cost[0])
    row_potential = [0] * (n + 1)
    col_potential = [0] * (m + 1)
    owner = [0] * (m + 1)  # owner[j] is the 1-based row holding column j
    for row in range(1, n + 1):
        owner[0] = row
        column = 0
        slack = [float("inf")] * (m + 1)
        previous = [0] * (m + 1)
        visited = [False] * (m + 1)
        while owner[column]:
            visited[column] = True
            current = owner[column]
            delta, best = float("inf"), None
            for j in range(1, m + 1):
                if visited[j]:
                    continue
                reduced = (cost[current - 1][j - 1]
                           - row_potential[current] - col_potential[j])
                if reduced < slack[j]:
                    slack[j], previous[j] = reduced, column
                if slack[j] < delta:
                    delta, best = slack[j], j
            for j in range(m + 1):
                if visited[j]:
                    row_potential[owner[j]] += delta
                    col_potential[j] -= delta
                else:
                    slack[j] -= delta
            column = best
        while column:
            owner[column] = owner[previous[column]]
            column = previous[column]
    chosen = [None] * n
    for j in range(1, m + 1):
        if owner[j]:
            chosen[owner[j] - 1] = j - 1
    return chosen


class Roster:
    def __init__(self):
        self.tasks = {}  # name -> slots
        self.people = {}  # name -> {task: cost}
        self.forbidden = set()
        self.required = {}  # person -> task

    def add_task(self, name, slots=1):
        if name in self.tasks:
            raise ValueError(f"task {name} already exists")
        if not 1 <= slots <= 20:
            raise ValueError("slots must be 1..20")
        self.tasks[name] = slots

    def add_person(self, name, preferences):
        if name in self.people:
            raise ValueError(f"person {name} already exists")
        costs = {}
        for item in preferences:
            task, separator, value = item.partition("=")
            if not separator:
                raise ValueError(f"expected TASK=COST, got {item}")
            if task not in self.tasks:
                raise ValueError(f"unknown task {task}")
            cost = int(value)
            if not 0 <= cost <= MAX_COST:
                raise ValueError(f"cost must be 0..{MAX_COST}")
            costs[task] = cost
        self.people[name] = costs

    def check_pair(self, person, task):
        if person not in self.people:
            raise ValueError(f"unknown person {person}")
        if task not in self.tasks:
            raise ValueError(f"unknown task {task}")

    def forbid(self, person, task):
        self.check_pair(person, task)
        if self.required.get(person) == task:
            raise ValueError(f"{person} is already required on {task}")
        self.forbidden.add((person, task))

    def require(self, person, task):
        self.check_pair(person, task)
        if (person, task) in self.forbidden:
            raise ValueError(f"{person} is forbidden from {task}")
        if task not in self.people[person]:
            raise ValueError(f"{person} did not list {task}")
        if person in self.required:
            raise ValueError(f"{person} is already required elsewhere")
        taken = sum(1 for t in self.required.values() if t == task)
        if taken >= self.tasks[task]:
            raise ValueError(f"no slot left on {task}")
        self.required[person] = task

    def allowed(self, person, task):
        return task in self.people[person] and (person, task) not in self.forbidden

    def solve(self):
        """Return (pairs, idle people, empty slots as task names)."""
        remaining = dict(self.tasks)
        pairs = []
        for person, task in self.required.items():
            remaining[task] -= 1
            pairs.append((person, task))
        people = [p for p in self.people if p not in self.required]
        slots = [task for task, count in remaining.items() for _ in range(count)]

        # Each person also gets a private "stay idle" column. Its price is
        # larger than any possible sum of real costs.
        idle_cost = MAX_COST * (len(people) + 1)
        blocked = idle_cost * (len(people) + 1)
        if people:
            matrix = []
            for index, person in enumerate(people):
                row = [self.people[person][t] if self.allowed(person, t) else blocked
                       for t in slots]
                row += [idle_cost if i == index else blocked
                        for i in range(len(people))]
                matrix.append(row)
            for index, column in enumerate(hungarian(matrix)):
                if column < len(slots):
                    pairs.append((people[index], slots[column]))

        assigned = {person for person, _ in pairs}
        idle = [p for p in self.people if p not in assigned]
        empty = []
        for task, count in self.tasks.items():
            filled = sum(1 for _, t in pairs if t == task)
            empty.extend([task] * (count - filled))
        return pairs, idle, empty


def report(roster, round_number):
    pairs, idle, empty = roster.solve()
    print(f"--- solution {round_number} ---")
    total = 0
    for task, slots in roster.tasks.items():
        names = sorted(p for p, t in pairs if t == task)
        labels = []
        for name in names:
            cost = roster.people[name][task]
            total += cost
            pin = "*" if roster.required.get(name) == task else ""
            labels.append(f"{name}{pin}({cost})")
        print(f"{task} [{len(names)}/{slots}]: {', '.join(labels) or '-'}")
    print(f"total cost: {total}")
    if idle:
        print(f"idle: {', '.join(idle)}")
    for task in sorted(set(empty)):
        willing = [p for p in roster.people if roster.allowed(p, task)]
        reason = "nobody can take it" if not willing else "candidates are busy elsewhere"
        print(f"unfilled: {task} x{empty.count(task)} ({reason})")
    regrets = []
    for person, task in pairs:
        cheapest = min(roster.people[person].values())
        if roster.people[person][task] > cheapest:
            regrets.append(f"{person} +{roster.people[person][task] - cheapest}")
    if regrets:
        print(f"not first choice: {', '.join(sorted(regrets))}")


def main():
    roster = Roster()
    rounds = 0
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        command, args = words[0], words[1:]
        try:
            if command == "task" and len(args) in (1, 2):
                roster.add_task(args[0], *map(int, args[1:]))
            elif command == "person" and args:
                roster.add_person(args[0], args[1:])
            elif command == "forbid" and len(args) == 2:
                roster.forbid(*args)
            elif command == "require" and len(args) == 2:
                roster.require(*args)
            elif command == "solve" and not args:
                if not roster.tasks:
                    raise ValueError("there are no tasks")
                rounds += 1
                report(roster, rounds)
            else:
                raise ValueError(f"bad command: {line.strip()}")
        except ValueError as exc:
            print(f"line {number}: {exc}")


if __name__ == "__main__":
    main()
