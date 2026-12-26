"""gates: check, tabulate and simulate digital circuits."""

import sys

from cli import parse_arguments, read_text
from commands import check, run, table
from design_parser import parse_design
from errors import DesignError, ScriptError, UsageError
from hierarchy import summarize
from rules import check_rules


def execute(arguments: list[str]) -> int:
    request = parse_arguments(arguments)
    design = read_text(request.files[0])
    script = ""
    if request.command == "run":
        script = read_text(request.files[1])
    modules = parse_design(design)
    named = check_rules(modules)
    name = modules[-1].name
    if request.has_top:
        name = request.top
    if name not in named:
        raise UsageError()
    module = named[name]
    summary = summarize(modules)[name]
    if summary.has_loop:
        raise DesignError(0)
    if request.command == "check":
        return check(module, summary)
    if request.command == "table":
        return table(request, module, summary, named)
    return run(request, module, named, script)


def main() -> int:
    try:
        return execute(sys.argv[1:])
    except UsageError:
        sys.stderr.write("usage: gates check|table|run DESIGN [SCRIPT] [options]\n")
        return 2
    except DesignError as error:
        if error.line == 0:
            print("design error: loop")
        else:
            print("design error in line " + str(error.line))
        return 3
    except ScriptError as error:
        print("script error in line " + str(error.line))
        return 4


sys.exit(main())
