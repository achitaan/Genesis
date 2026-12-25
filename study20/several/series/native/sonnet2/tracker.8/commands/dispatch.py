"""Runs one checked command and turns problems into output and status."""
import sys

from request import Request
from commands.agenda import agenda
from commands.archive import archive, restore
from commands.change import init, new, say, set_fields
from commands.define import define_field, set_steps
from commands.history import history
from commands.hours import hours
from commands.own_queries import check_request
from commands.report import board, list_issues, show
from commands.rules import Refused
from commands.work import work
from model.store import Store, StoreProblem, load_store


def run_on_store(store: Store, request: Request) -> int:
    command = request.command
    if command == "new":
        return new(store, request)
    if command == "say":
        return say(store, request)
    if command == "set":
        return set_fields(store, request)
    if command == "show":
        return show(store, request)
    if command == "list":
        return list_issues(store, request)
    if command == "agenda":
        return agenda(store, request)
    if command == "history":
        return history(store, request)
    if command == "field":
        return define_field(store, request)
    if command == "archive":
        return archive(store, request)
    if command == "restore":
        return restore(store, request)
    if command == "steps":
        return set_steps(store, request)
    if command == "work":
        return work(store, request)
    if command == "hours":
        return hours(store, request)
    return board(store, request)


def run_request(request: Request) -> int:
    try:
        if request.command == "init":
            return init(request)
        store = load_store(request.store)
        check_request(store, request)
        return run_on_store(store, request)
    except StoreProblem as problem:
        sys.stdout.write(str(problem) + "\n")
        return 3
    except Refused as reason:
        sys.stdout.write("refused: " + str(reason) + "\n")
        return 4
    except OSError:
        sys.stderr.write("cannot write in " + request.store + "\n")
        return 3
