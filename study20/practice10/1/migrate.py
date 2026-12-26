"""Schema migrator.

Input consists of migration blocks and commands.  A migration is a header
followed by indented operations; everything else starts in column one.

    migration NUMBER TITLE
        create TABLE
        drop TABLE
        add TABLE.COLUMN TYPE [not null] [default VALUE] [references TABLE]
        remove TABLE.COLUMN
        index TABLE.COLUMN [unique]
        unindex TABLE.COLUMN

    up [NUMBER]       apply pending migrations, up to NUMBER if given
    down [COUNT]      roll back the latest COUNT migrations (default 1)
    plan              show the SQL that "up" would run
    undo              show the SQL that "down" would run
    schema [TABLE]    print the current schema
    status            list migrations and whether they are applied

Each operation knows how to change the in-memory schema and how to produce
its own inverse, so rollbacks restore exactly what was there before.  A
migration either applies completely or leaves the schema untouched.
"""

from __future__ import annotations

import copy
import sys
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import ClassVar

TYPES = {
    "integer": "INTEGER",
    "text": "TEXT",
    "boolean": "BOOLEAN",
    "timestamp": "TIMESTAMP",
    "money": "NUMERIC(12,2)",
}


class SyntaxProblem(Exception):
    """The input line cannot be understood."""


class SchemaProblem(Exception):
    """An operation does not fit the current schema."""


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    required: bool = False
    default: str | None = None
    references: str | None = None

    def sql(self) -> str:
        parts = [self.name, TYPES[self.type]]
        if self.required:
            parts.append("NOT NULL")
        if self.default is not None:
            parts.append(f"DEFAULT {self.default}")
        if self.references is not None:
            parts.append(f"REFERENCES {self.references}(id)")
        return " ".join(parts)


@dataclass
class Table:
    name: str
    columns: dict[str, Column] = field(default_factory=dict)
    indexes: dict[str, bool] = field(default_factory=dict)  # column -> unique

    def column(self, name: str) -> Column:
        if name not in self.columns:
            raise SchemaProblem(f"no column {self.name}.{name}")
        return self.columns[name]


class Schema:
    def __init__(self) -> None:
        self.tables: dict[str, Table] = {}

    def table(self, name: str) -> Table:
        if name not in self.tables:
            raise SchemaProblem(f"no table {name}")
        return self.tables[name]

    def add_table(self, table: Table) -> None:
        if table.name in self.tables:
            raise SchemaProblem(f"table {table.name} already exists")
        self.tables[table.name] = table

    def referrers(self, name: str) -> list[str]:
        """Columns of other tables that point at the given table."""
        return [
            f"{table.name}.{column.name}"
            for table in self.tables.values()
            for column in table.columns.values()
            if column.references == name and table.name != name
        ]


class Operation(ABC):
    """One reversible schema change."""

    keyword: ClassVar[str]

    @classmethod
    @abstractmethod
    def parse(cls, words: list[str]) -> Operation:
        """Build the operation from the words after its keyword."""

    @abstractmethod
    def apply(self, schema: Schema) -> Operation:
        """Change the schema and return the operation that undoes the change."""

    @abstractmethod
    def sql(self) -> list[str]:
        """Return the SQL statements for this change."""


@dataclass
class CreateTable(Operation):
    keyword = "create"
    table: Table

    @classmethod
    def parse(cls, words: list[str]) -> CreateTable:
        (name,) = expect_words(words, 1, "create TABLE")
        return cls(Table(identifier(name), {"id": Column("id", "integer", required=True)}))

    def apply(self, schema: Schema) -> Operation:
        # The schema gets its own copy; later operations must not alter ours.
        schema.add_table(copy.deepcopy(self.table))
        return DropTable(self.table.name)

    def sql(self) -> list[str]:
        name = self.table.name
        columns = [
            column.sql() + (" PRIMARY KEY" if column.name == "id" else "")
            for column in self.table.columns.values()
        ]
        statements = [f"CREATE TABLE {name} ({', '.join(columns)})"]
        for column_name, unique in self.table.indexes.items():
            statements += AddIndex(name, column_name, unique).sql()
        return statements


@dataclass
class DropTable(Operation):
    keyword = "drop"
    name: str

    @classmethod
    def parse(cls, words: list[str]) -> DropTable:
        (name,) = expect_words(words, 1, "drop TABLE")
        return cls(name)

    def apply(self, schema: Schema) -> Operation:
        table = schema.table(self.name)
        if referrers := schema.referrers(self.name):
            raise SchemaProblem(f"{self.name} is referenced by {', '.join(referrers)}")
        del schema.tables[self.name]
        return CreateTable(table)

    def sql(self) -> list[str]:
        return [f"DROP TABLE {self.name}"]


@dataclass
class AddColumn(Operation):
    keyword = "add"
    table: str
    column: Column
    index: bool | None = None  # uniqueness of an index to restore, if any

    @classmethod
    def parse(cls, words: list[str]) -> AddColumn:
        if len(words) < 2:
            raise SyntaxProblem("expected: add TABLE.COLUMN TYPE ...")
        table, name = parse_target(words[0])
        column = Column(identifier(name), parse_type(words[1]))
        options = words[2:]
        while options:
            match options:
                case ["not", "null", *options]:
                    column = replace(column, required=True)
                case ["default", value, *options]:
                    column = replace(column, default=value)
                case ["references", target, *options]:
                    column = replace(column, references=target)
                case [word, *_]:
                    raise SyntaxProblem(f"unexpected column option '{word}'")
        return cls(table, column)

    def apply(self, schema: Schema) -> Operation:
        table = schema.table(self.table)
        if self.column.name in table.columns:
            raise SchemaProblem(f"column {self.table}.{self.column.name} already exists")
        if self.column.references is not None:
            schema.table(self.column.references)
        if self.column.required and self.column.default is None and self.index is None:
            raise SchemaProblem(f"{self.table}.{self.column.name} needs a default")
        table.columns[self.column.name] = self.column
        if self.index is not None:
            table.indexes[self.column.name] = self.index
        return RemoveColumn(self.table, self.column.name)

    def sql(self) -> list[str]:
        statements = [f"ALTER TABLE {self.table} ADD COLUMN {self.column.sql()}"]
        if self.index is not None:
            statements += AddIndex(self.table, self.column.name, self.index).sql()
        return statements


@dataclass
class RemoveColumn(Operation):
    keyword = "remove"
    table: str
    name: str

    @classmethod
    def parse(cls, words: list[str]) -> RemoveColumn:
        (target,) = expect_words(words, 1, "remove TABLE.COLUMN")
        return cls(*parse_target(target))

    def apply(self, schema: Schema) -> Operation:
        table = schema.table(self.table)
        column = table.column(self.name)
        if self.name == "id":
            raise SchemaProblem(f"{self.table}.id is the primary key")
        del table.columns[self.name]
        return AddColumn(self.table, column, table.indexes.pop(self.name, None))

    def sql(self) -> list[str]:
        return [f"ALTER TABLE {self.table} DROP COLUMN {self.name}"]


@dataclass
class AddIndex(Operation):
    keyword = "index"
    table: str
    column: str
    unique: bool = False

    @classmethod
    def parse(cls, words: list[str]) -> AddIndex:
        match words:
            case [target]:
                return cls(*parse_target(target))
            case [target, "unique"]:
                return cls(*parse_target(target), unique=True)
        raise SyntaxProblem("expected: index TABLE.COLUMN [unique]")

    def apply(self, schema: Schema) -> Operation:
        table = schema.table(self.table)
        table.column(self.column)
        if self.column in table.indexes:
            raise SchemaProblem(f"{self.table}.{self.column} is already indexed")
        table.indexes[self.column] = self.unique
        return DropIndex(self.table, self.column)

    def sql(self) -> list[str]:
        kind = "UNIQUE INDEX" if self.unique else "INDEX"
        name = f"ix_{self.table}_{self.column}"
        return [f"CREATE {kind} {name} ON {self.table} ({self.column})"]


@dataclass
class DropIndex(Operation):
    keyword = "unindex"
    table: str
    column: str

    @classmethod
    def parse(cls, words: list[str]) -> DropIndex:
        (target,) = expect_words(words, 1, "unindex TABLE.COLUMN")
        return cls(*parse_target(target))

    def apply(self, schema: Schema) -> Operation:
        table = schema.table(self.table)
        if self.column not in table.indexes:
            raise SchemaProblem(f"{self.table}.{self.column} is not indexed")
        return AddIndex(self.table, self.column, table.indexes.pop(self.column))

    def sql(self) -> list[str]:
        return [f"DROP INDEX ix_{self.table}_{self.column}"]


OPERATIONS: dict[str, type[Operation]] = {
    kind.keyword: kind
    for kind in (
        CreateTable, DropTable, AddColumn, RemoveColumn, AddIndex, DropIndex,
    )
}


def expect_words(words: list[str], count: int, usage: str) -> list[str]:
    if len(words) != count:
        raise SyntaxProblem(f"expected: {usage}")
    return words


def identifier(text: str) -> str:
    if not text.isidentifier() or text != text.lower():
        raise SyntaxProblem(f"invalid name '{text}'")
    return text


def parse_target(text: str) -> tuple[str, str]:
    table, dot, column = text.partition(".")
    if not dot or not table or not column:
        raise SyntaxProblem(f"expected TABLE.COLUMN, got '{text}'")
    return table, column


def parse_type(text: str) -> str:
    if text not in TYPES:
        raise SyntaxProblem(f"unknown type '{text}'")
    return text


@dataclass
class Migration:
    number: int
    title: str
    operations: list[Operation] = field(default_factory=list)
    broken: bool = False

    def __str__(self) -> str:
        return f"{self.number:03} {self.title}"


@dataclass
class AppliedMigration:
    migration: Migration
    inverses: list[Operation]


class Migrator:
    def __init__(self) -> None:
        self.schema = Schema()
        self.migrations: dict[int, Migration] = {}
        self.history: list[AppliedMigration] = []
        self.open_block: Migration | None = None

    def feed(self, line: str) -> None:
        words = line.split()
        if line[0].isspace():
            self.add_operation(words)
            return
        self.open_block = None
        match words:
            case ["migration", number, title]:
                self.open_block = self.add_migration(number, title)
            case ["up"]:
                self.up(max(self.migrations, default=0))
            case ["up", number]:
                self.up(parse_number(number))
            case ["down"]:
                self.down(1)
            case ["down", count]:
                self.down(parse_number(count))
            case ["plan"]:
                self.show_plan()
            case ["undo"]:
                self.show_undo()
            case ["schema"]:
                self.show_tables(self.schema.tables.values())
            case ["schema", name]:
                self.show_tables([self.schema.table(name)])
            case ["status"]:
                self.show_status()
            case _:
                raise SyntaxProblem(f"cannot understand '{line.strip()}'")

    def add_migration(self, number_text: str, title: str) -> Migration:
        number = parse_number(number_text)
        if number in self.migrations:
            raise SyntaxProblem(f"migration {number} already exists")
        migration = self.migrations[number] = Migration(number, title)
        return migration

    def add_operation(self, words: list[str]) -> None:
        if self.open_block is None:
            raise SyntaxProblem("operation outside a migration")
        keyword, *arguments = words
        try:
            if keyword not in OPERATIONS:
                raise SyntaxProblem(f"unknown operation '{keyword}'")
            self.open_block.operations.append(OPERATIONS[keyword].parse(arguments))
        except SyntaxProblem:
            self.open_block.broken = True
            raise

    def pending(self, limit: int) -> list[Migration]:
        applied = {entry.migration.number for entry in self.history}
        numbers = sorted(n for n in self.migrations if n <= limit and n not in applied)
        return [self.migrations[number] for number in numbers]

    def up(self, limit: int) -> None:
        pending = self.pending(limit)
        if not pending:
            print("nothing to apply")
        for migration in pending:
            self.schema, inverses = run_migration(migration, self.schema)
            self.history.append(AppliedMigration(migration, inverses))
            print(f"applied {migration}")

    def down(self, count: int) -> None:
        if count > len(self.history):
            raise SchemaProblem(f"only {len(self.history)} migrations are applied")
        for _ in range(count):
            entry = self.history.pop()
            for operation in entry.inverses:
                operation.apply(self.schema)
            print(f"rolled back {entry.migration}")

    def show_plan(self) -> None:
        schema = self.schema
        for migration in self.pending(max(self.migrations, default=0)):
            # A dry run finds operations that would fail.
            schema, _ = run_migration(migration, schema)
            print_script(str(migration), migration.operations)

    def show_undo(self) -> None:
        if not self.history:
            raise SchemaProblem("no migration is applied")
        latest = self.history[-1]
        print_script(f"undo {latest.migration}", latest.inverses)

    def show_tables(self, tables: Iterable[Table]) -> None:
        for table in tables:
            print(f"table {table.name}")
            for column in table.columns.values():
                marks = {None: "", False: " [indexed]", True: " [unique]"}
                print(f"  {column.sql()}{marks[table.indexes.get(column.name)]}")

    def show_status(self) -> None:
        applied = {entry.migration.number for entry in self.history}
        for number, migration in sorted(self.migrations.items()):
            state = "applied" if number in applied else "pending"
            if migration.broken:
                state = "broken"
            print(f"{state:<8} {migration} ({len(migration.operations)} operations)")


def run_migration(migration: Migration, schema: Schema) -> tuple[Schema, list[Operation]]:
    """Apply a migration to a copy; return the copy and the inverse operations."""
    if migration.broken:
        raise SchemaProblem(f"migration {migration} has errors")
    result = copy.deepcopy(schema)
    inverses: list[Operation] = []
    for operation in migration.operations:
        try:
            inverses.append(operation.apply(result))
        except SchemaProblem as problem:
            raise SchemaProblem(f"migration {migration} failed: {problem}") from None
    return result, inverses[::-1]


def parse_number(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise SyntaxProblem(f"expected a positive number, got '{text}'")
    return int(text)


def print_script(title: str, operations: Iterable[Operation]) -> None:
    print(f"-- {title}")
    for operation in operations:
        for statement in operation.sql():
            print(f"{statement};")


def main() -> None:
    migrator = Migrator()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.rstrip()
        if not line or line.lstrip().startswith("--"):
            continue
        try:
            migrator.feed(line)
        except (SyntaxProblem, SchemaProblem) as problem:
            print(f"line {number}: {problem}")


if __name__ == "__main__":
    main()
