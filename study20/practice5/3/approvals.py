"""Purchase request approval workflow.

Users have roles and a spending limit.  A request moves through a small state
machine; larger amounts need approval from more than one level.

  user NAME ROLE LIMIT [manager=NAME]
  new ID REQUESTER AMOUNT DESCRIPTION...
  submit ID ACTOR
  approve ID ACTOR
  reject ID ACTOR REASON...
  revise ID ACTOR AMOUNT
  withdraw ID ACTOR
  pay ID ACTOR
  delegate FROM TO
  revoke FROM
  show ID
  queue ACTOR
  report
"""

import sys
from dataclasses import dataclass, field
from enum import Enum, StrEnum, auto
from functools import wraps


class State(Enum):
    DRAFT = auto()
    PENDING = auto()
    APPROVED = auto()
    REJECTED = auto()
    WITHDRAWN = auto()
    PAID = auto()


class Role(StrEnum):
    STAFF = "staff"
    MANAGER = "manager"
    DIRECTOR = "director"
    FINANCE = "finance"


# action -> {state it may be taken from: state it normally leads to}
TRANSITIONS = {
    "submit": {State.DRAFT: State.PENDING},
    "approve": {State.PENDING: State.APPROVED},
    "reject": {State.PENDING: State.REJECTED},
    "revise": {State.REJECTED: State.DRAFT, State.DRAFT: State.DRAFT},
    "withdraw": {State.DRAFT: State.WITHDRAWN, State.PENDING: State.WITHDRAWN},
    "pay": {State.APPROVED: State.PAID},
}

# amounts above the threshold need that many separate approvals
TIERS = ((10_000, 3), (1_000, 2), (0, 1))


class WorkflowError(Exception):
    pass


@dataclass
class User:
    name: str
    role: Role
    limit: int
    manager: str | None = None


@dataclass
class Request:
    ident: str
    requester: str
    amount: int
    description: str
    state: State = State.DRAFT
    approvals: list[str] = field(default_factory=list)
    history: list[str] = field(default_factory=list)

    @property
    def needed(self) -> int:
        return next(levels for floor, levels in TIERS if self.amount > floor)

    def note(self, text: str) -> None:
        self.history.append(text)


class Office:
    def __init__(self):
        self.users: dict[str, User] = {}
        self.requests: dict[str, Request] = {}
        self.delegates: dict[str, str] = {}

    def user(self, name: str) -> User:
        if (found := self.users.get(name)) is None:
            raise WorkflowError(f"unknown user {name}")
        return found

    def request(self, ident: str) -> Request:
        if (found := self.requests.get(ident)) is None:
            raise WorkflowError(f"unknown request {ident}")
        return found

    def principals(self, actor: User) -> list[User]:
        """The actor plus everyone who has delegated to them."""
        lent = [self.users[a] for a, b in sorted(self.delegates.items()) if b == actor.name]
        return [actor, *lent]

    def authority(self, actor: User, request: Request) -> User | str:
        """Return whose authority the actor can use, or the reason they cannot."""
        if actor.name == request.requester:
            return "you cannot approve your own request"
        if actor.name in request.approvals:
            return "you have already approved this request"
        final = len(request.approvals) == request.needed - 1
        reason = "you have no approval authority"
        for principal in self.principals(actor):
            if principal.role is Role.STAFF or principal.name == request.requester:
                continue
            if not request.approvals:
                boss = self.users[request.requester].manager
                if boss and principal.name != boss and principal.role is not Role.DIRECTOR:
                    reason = f"first approval must come from {boss} or a director"
                    continue
            if final and principal.limit < request.amount:
                reason = f"final approval needs a limit of at least {request.amount}"
                continue
            return principal
        return reason


def transition(action):
    """Check the state machine before running a handler and move the request after."""

    def decorate(handler):
        @wraps(handler)
        def wrapper(office, ident, actor, *rest):
            request = office.request(ident)
            person = office.user(actor)
            allowed = TRANSITIONS[action]
            if request.state not in allowed:
                raise WorkflowError(f"cannot {action} {ident} while it is {request.state.name.lower()}")
            target = handler(office, request, person, *rest)
            request.state = allowed[request.state] if target is None else target
            print(f"{ident}: {action} by {actor} -> {request.state.name}")

        return wrapper

    return decorate


def amount_of(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise WorkflowError(f"'{text}' is not a whole amount") from None
    if not 0 < value <= 10_000_000:
        raise WorkflowError("amount must be between 1 and 10000000")
    return value


def add_user(office, name, role, limit, *options):
    if name in office.users:
        raise WorkflowError(f"user {name} already exists")
    if role not in Role:
        raise WorkflowError(f"unknown role {role}")
    manager = None
    for option in options:
        key, _, value = option.partition("=")
        if key != "manager" or not value:
            raise WorkflowError(f"bad option {option}")
        manager = office.user(value).name
    ceiling = 0 if limit == "0" else amount_of(limit)
    office.users[name] = User(name, Role(role), ceiling, manager)


def new_request(office, ident, requester, amount, *words):
    if ident in office.requests:
        raise WorkflowError(f"request {ident} already exists")
    if not words:
        raise WorkflowError("a request needs a description")
    office.user(requester)
    request = Request(ident, requester, amount_of(amount), " ".join(words))
    request.note(f"created by {requester} for {request.amount}")
    office.requests[ident] = request


def require_owner(request, person):
    if person.name != request.requester:
        raise WorkflowError(f"only {request.requester} may do that")


@transition("submit")
def submit(office, request, person):
    require_owner(request, person)
    request.approvals.clear()
    request.note(f"submitted, needs {request.needed} approval(s)")


@transition("approve")
def approve(office, request, person):
    principal = office.authority(person, request)
    if isinstance(principal, str):
        raise WorkflowError(principal)
    request.approvals.append(person.name)
    via = f" for {principal.name}" if principal is not person else ""
    request.note(f"approved by {person.name}{via}")
    if len(request.approvals) < request.needed:
        return State.PENDING
    return None


@transition("reject")
def reject(office, request, person, *reason):
    if not reason:
        raise WorkflowError("a rejection needs a reason")
    if all(p.role is Role.STAFF for p in office.principals(person)):
        raise WorkflowError("you may not reject requests")
    request.note(f"rejected by {person.name}: {' '.join(reason)}")


@transition("revise")
def revise(office, request, person, amount):
    require_owner(request, person)
    value = amount_of(amount)
    request.note(f"revised from {request.amount} to {value}")
    request.amount = value


@transition("withdraw")
def withdraw(office, request, person):
    require_owner(request, person)
    request.note("withdrawn")


@transition("pay")
def pay(office, request, person):
    if person.role is not Role.FINANCE:
        raise WorkflowError("only finance can pay")
    if person.name in request.approvals:
        raise WorkflowError("an approver cannot also pay the same request")
    request.note(f"paid by {person.name}")


def delegate(office, source, target):
    giver, taker = office.user(source), office.user(target)
    if giver is taker:
        raise WorkflowError("cannot delegate to yourself")
    if giver.role is Role.STAFF:
        raise WorkflowError(f"{source} has nothing to delegate")
    seen = target
    while seen in office.delegates:
        seen = office.delegates[seen]
        if seen == source:
            raise WorkflowError("that would create a delegation loop")
    office.delegates[source] = target
    print(f"{source} delegates to {target}")


def revoke(office, source):
    if office.delegates.pop(source, None) is None:
        raise WorkflowError(f"{source} has no delegation")
    print(f"{source} takes back authority")


def show(office, ident):
    request = office.request(ident)
    print(f"{ident} [{request.state.name}] {request.amount} {request.description}")
    print(f"  requester {request.requester}; approvals {len(request.approvals)}/{request.needed}")
    for step, entry in enumerate(request.history, 1):
        print(f"  {step:>2}. {entry}")


def queue(office, actor):
    person = office.user(actor)
    waiting = [
        r for r in office.requests.values()
        if r.state is State.PENDING and not isinstance(office.authority(person, r), str)
    ]
    print(f"queue for {actor}: {len(waiting)}")
    for request in sorted(waiting, key=lambda r: (-r.amount, r.ident)):
        print(f"  {request.ident} {request.amount} from {request.requester}")


def report(office):
    print("Summary by state")
    for state in State:
        group = [r for r in office.requests.values() if r.state is state]
        if group:
            total = sum(r.amount for r in group)
            names = " ".join(sorted(r.ident for r in group))
            print(f"  {state.name:<10}{len(group):>3}{total:>9}  {names}")


COMMANDS = {
    "user": add_user,
    "new": new_request,
    "submit": submit,
    "approve": approve,
    "reject": reject,
    "revise": revise,
    "withdraw": withdraw,
    "pay": pay,
    "delegate": delegate,
    "revoke": revoke,
    "show": show,
    "queue": queue,
    "report": report,
}


def main():
    office = Office()
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        command, *args = line.split()
        try:
            if command not in COMMANDS:
                raise WorkflowError(f"unknown command {command}")
            try:
                COMMANDS[command](office, *args)
            except TypeError:
                raise WorkflowError(f"wrong number of arguments for {command}") from None
        except WorkflowError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
