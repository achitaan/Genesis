"""Checks and tests firewall policies (see fence.txt)."""
import sys

from commands import Outcome, audit, check, show, test
from errors import CheckFailed, UsageError
from names import Names
from options import CHECK, SHOW, TEST, Options, parse_options
from reader import read_policies
from textfiles import normal_path, write_file


def run_command(options: Options, names: Names) -> Outcome:
    if options.command == CHECK:
        return check(names)
    if options.command == SHOW:
        return show(names, options.policy, options.style)
    if options.command == TEST:
        return test(names, options.policy, options.style, options.files[1])
    return audit(names, options.policy, options.style)


def run_program(args: list[str]) -> int:
    options = parse_options(args)
    names = Names(read_policies(normal_path(options.files[0])))
    if options.policy not in names.policies:
        raise CheckFailed("no policy " + options.policy)
    outcome = run_command(options, names)
    if options.has_out:
        write_file(options.out, outcome.text)
    else:
        sys.stdout.write(outcome.text)
    return outcome.status


def main() -> int:
    try:
        return run_program(sys.argv[1:])
    except UsageError as error:
        sys.stderr.write("fence: " + str(error) + "\n")
        return 2
    except CheckFailed as error:
        print(str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
