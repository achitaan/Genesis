"""Runs one checked command and turns problems into output and status."""
import sys

from commands.agenda import agenda
from commands.history import history
from commands.hours import hours
from commands.store_checks import check_against_project
from commands.archive import archive, restore
from commands.change import (add_field, init, new, say, set_fields, set_steps,
                             work)
from commands.checks import Refused
from commands.report import board, list_issues, show
from model.store import Store, StoreProblem, load_store
from request import Request


def run_on_store(store: Store, request: Request) -> int:
    command = request.command
    check_against_project(store, request)
    if command == "field":
        return add_field(store, request)
    if command == "steps":
        return set_steps(store, request)
    if command == "archive":
        return archive(store, request)
    if command == "restore":
        return restore(store, request)
    if command == "new":
        return new(store, request)
    if command == "say":
        return say(store, request)
    if command == "set":
        return set_fields(store, request)
    if command == "show":
        return show(store, request)
    if command == "agenda":
        return agenda(store, request)
    if command == "history":
        return history(store, request)
    if command == "work":
        return work(store, request)
    if command == "hours":
        return hours(store, request)
    if command == "list":
        return list_issues(store, request)
    return board(store, request)


def run_request(request: Request) -> int:
    try:
        if request.command == "init":
            return init(request)
        return run_on_store(load_store(request.store), request)
    except StoreProblem as problem:
        sys.stdout.write(str(problem) + "\n")
        return 3
    except Refused as reason:
        sys.stdout.write("refused: " + str(reason) + "\n")
        return 4
    except OSError:
        sys.stderr.write("cannot write in " + request.store + "\n")
        return 3
