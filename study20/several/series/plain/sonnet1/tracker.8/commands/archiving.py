"""Reads the arguments of `archive` and `restore`."""

import archive
from arguments import Arguments
from commands.common import expect_count
from values import read_date, read_id_ranges


def run_archive(folder: str, arguments: Arguments) -> None:
    expect_count(arguments, 0, 0)
    before = read_date(arguments.required("--before"))
    archive.archive(folder, before, "--dry-run" in arguments.flags)


def run_restore(folder: str, arguments: Arguments) -> None:
    expect_count(arguments, 1, 1)
    archive.restore(folder, read_id_ranges(arguments.positional[0]))
