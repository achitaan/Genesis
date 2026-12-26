"""Library management."""
import sys
import textwrap
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field, asdict, replace
from enum import Enum, IntEnum
from typing import Callable, ClassVar, Dict, List, NamedTuple, Optional, Tuple, Union

class Status(Enum):
    AVAILABLE = "available"
    LOANED = "on loan"
    RESERVED = "reserved"
    def __str__(self) -> str:
        return self.value.upper()

class Level(IntEnum):
    BASIC = 1
    GOLD = 5

class LibraryError(Exception):
    """Base error."""
    code = 1
    def __init__(self, message: str, *, hint: Optional[str] = None) -> None:
        super().__init__(message)
        self.hint = hint
class NotFound(LibraryError):
    code = 2
    def __init__(self, kind: str, key: object) -> None:
        super().__init__(f"{kind} {key!r} not found", hint="check the id")
class Limit(LibraryError):
    code = 3

@dataclass(frozen=True)
class Isbn:
    digits: str
    def __post_init__(self) -> None:
        if len(self.digits) != 4 or not self.digits.isdigit():
            raise ValueError(f"invalid isbn: {self.digits}")
    @property
    def check(self) -> int:
        return sum(int(d) * w for d, w in zip(self.digits, (3, 1, 3, 1))) % 10

@dataclass
class Book:
    isbn: Isbn
    title: str
    tags: List[str] = field(default_factory=list)
    status: Status = Status.AVAILABLE
    holder: Optional["Member"] = None
    history: List[Tuple[int, str]] = field(default_factory=list, repr=False)
    MAX: ClassVar[int] = 3
    def log(self, day: int, what: str) -> None:
        self.history.append((day, what))
        if len(self.history) > self.MAX:
            del self.history[0]

@dataclass
class Member:
    name: str
    level: Level = Level.BASIC
    books: "OrderedDict[str, Book]" = field(default_factory=OrderedDict)
    fines: float = 0.0
    @property
    def limit(self) -> int:
        return self.level * 2
    def __hash__(self) -> int:
        return hash(self.name)

class Stats(NamedTuple):
    total: int
    loaned: int
    ratio: float = 0.0

Command = Callable[["Library", List[str]], Union[str, List[str], None]]
COMMANDS: Dict[str, Command] = {}
def command(name: str, args: int = 0, *, usage: str = ""):
    def register(fn: Command) -> Command:
        def checked(lib: "Library", argv: List[str]):
            if len(argv) < args:
                raise LibraryError(f"{name}: needs {args} argument{'s' if args != 1 else ''}", hint=usage or None)
            return fn(lib, argv)
        COMMANDS[name] = checked
        return checked
    return register

class Library:
    def __init__(self) -> None:
        self.books: Dict[str, Book] = {}
        self.members: Dict[str, Member] = {}
        self.day = 0
        self.waiting: Dict[str, List[Member]] = defaultdict(list)
    def book(self, key: str) -> Book:
        try:
            return self.books[key]
        except KeyError:
            raise NotFound("book", key) from None
    def member(self, name: str) -> Member:
        m = self.members.get(name.lower())
        if m is None:
            raise NotFound("member", name)
        return m
    @property
    def stats(self) -> Stats:
        n = len(self.books)
        k = sum(1 for b in self.books.values() if b.status is not Status.AVAILABLE)
        return Stats(n, k, k / n if n else 0.0)

@command("add", 2, usage="add ISBN TITLE [#tag...]")
def add(lib, argv):
    isbn, *rest = argv
    tags = sorted({w[1:] for w in rest if w.startswith("#")})
    title = " ".join(w for w in rest if not w.startswith("#"))
    if isbn in lib.books: raise LibraryError(f"duplicate isbn {isbn}")
    lib.books[isbn] = Book(Isbn(isbn), title, tags)
    return f"added {title!r} (check {lib.books[isbn].isbn.check})"
@command("join", 1)
def join(lib, argv):
    name, level = argv[0], Level[argv[1].upper()] if len(argv) > 1 else Level.BASIC
    lib.members[name.lower()] = Member(name, level)
    return f"welcome {name} ({level.name.title()}, limit {lib.member(name).limit})"
@command("lend", 2)
def lend(lib, argv):
    b, m = lib.book(argv[0]), lib.member(argv[1])
    if b.holder is m: raise LibraryError("already yours")
    if b.status is Status.LOANED:
        lib.waiting[argv[0]].append(m)
        return f"{m.name} waits, position {len(lib.waiting[argv[0]])}"
    if len(m.books) >= m.limit: raise Limit(f"{m.name} has reached {m.limit} books")
    b.status, b.holder = Status.LOANED, m
    m.books[argv[0]] = b; b.log(lib.day, f"lent to {m.name}")
@command("back", 1)
def back(lib, argv):
    b = lib.book(argv[0])
    if b.holder is None: raise LibraryError(f"{b.title} is not on loan")
    b.holder.books.pop(argv[0]); b.log(lib.day, f"returned by {b.holder.name}")
    b.holder, b.status = None, Status.AVAILABLE
    queue = lib.waiting.get(argv[0])
    if queue:
        nxt = queue.pop(0)
        return [f"returned {b.title}", f"next: {nxt.name}", *([lend(lib, [argv[0], nxt.name])] if nxt.books is None else [])]
    return f"returned {b.title}"
@command("list")
def listing(lib, argv):
    rows = [(k, textwrap.shorten(b.title, 16, placeholder="..."), str(b.status), b.holder.name if b.holder else "-", ",".join(b.tags)) for k, b in sorted(lib.books.items(), key=lambda kv: kv[1].title.lower())]
    if not rows: return "(empty)"
    widths = [max(map(len, col)) for col in zip(*rows)]
    return ["  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows]
@command("day", 1)
def day(lib, argv): lib.day += int(argv[0])
@command("log", 1)
def log(lib, argv): return [f"{d:>3}: {w}" for d, w in lib.book(argv[0]).history] or "no history"
@command("stats")
def stats(lib, argv):
    s = lib.stats
    return f"{s.loaned}/{s.total} = {s.ratio:.1%}"

def execute(lib: Library, line: str, no: int) -> int:
    line = line.partition("//")[0].strip()
    if not line: return 0
    name, *argv = line.split()
    try:
        fn = COMMANDS[name]
    except KeyError:
        print(f"{no}: unknown command {name!r}; try {', '.join(sorted(COMMANDS)[:3])}...")
        return 1
    try:
        out = fn(lib, argv)
    except LibraryError as e:
        print(f"{no}: error {e.code}: {e}" + (f" ({e.hint})" if e.hint else ""))
        return e.code
    except (ValueError, KeyError) as e:
        print(f"{no}: {type(e).__name__}: {e}")
        return 9
    if isinstance(out, list): print(*out, sep="\n")
    elif out is not None: print(out)
    return 0

def main() -> int:
    lib = Library()
    script = """add 1234 The Long Way Home #novel #old
    add 9999 Short // comment
    add 12x4 Bad
    add 1234 Again
    join Ann gold
    join Bob
    join Cy silver
    lend 1234 ann
    day 3
    lend 1234 Bob
    lend 1234 Ann
    lend 77 Bob
    lend 9999 Zed
    list
    stats
    back 1234
    back 1234
    log 1234
    dance
    lend
    day x"""
    worst = max(execute(lib, line, i) for i, line in enumerate(script.splitlines(), 1))
    print("worst", worst)
    return worst
if __name__ == "__main__":
    sys.exit(main())
