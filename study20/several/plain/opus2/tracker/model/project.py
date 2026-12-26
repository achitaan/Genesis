"""A project with its issues."""

from dataclasses import dataclass, field


@dataclass
class Project:
    name: str
    people: list
    labels: list
    issues: list = field(default_factory=list)  # in the order of their IDs, from 1 without a gap

    @property
    def next_id(self):
        return len(self.issues) + 1

    def has_issue(self, number):
        return 1 <= number <= len(self.issues)

    def issue(self, number):
        return self.issues[number - 1]

    def open_needs(self, issue):
        """The IDs of the needed issues that are not closed."""
        return [number for number in issue.needs if not self.issue(number).is_closed]

    def needed_by(self, issue):
        """The IDs of the issues that need this one directly."""
        return [other.id for other in self.issues if issue.id in other.needs]

    def depends_on(self, number, target):
        """Whether an issue is the target or needs it, directly or through others."""
        seen, waiting = {number}, [number]
        while waiting:
            current = waiting.pop()
            if current == target:
                return True
            new = set(self.issue(current).needs) - seen
            seen |= new
            waiting.extend(new)
        return False
