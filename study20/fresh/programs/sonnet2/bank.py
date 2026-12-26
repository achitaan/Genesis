#!/usr/bin/env python3
"""Apply account operations from stdin, with undo, and print the balances."""
import sys
from decimal import Decimal


def changes_for(balances, command, args):
    """Return the new balances an operation produces, or None to reject it."""
    *names, amount = args
    amount = Decimal(amount)
    if command == "deposit":
        (name,) = names
        return {name: balances.get(name, 0) + amount}

    source = names[0]
    if source not in balances or balances[source] < amount:
        return None
    changes = {source: balances[source] - amount}
    if command == "transfer":
        target = names[1]
        changes[target] = changes.get(target, balances.get(target, 0)) + amount
    return changes


def main():
    balances = {}
    history = []  # prior balances of the accounts each operation touched
    for number, line in enumerate(sys.stdin.read().splitlines(), start=1):
        command, *args = line.split()
        if command == "undo":
            if not history:
                print("nothing", number)
                continue
            for name, balance in history.pop().items():
                if balance is None:
                    del balances[name]
                else:
                    balances[name] = balance
            continue
        changes = changes_for(balances, command, args)
        if changes is None:
            print("rejected", number)
            continue
        history.append({name: balances.get(name) for name in changes})
        balances.update(changes)
    for name, balance in sorted(balances.items()):
        print(name, balance)


if __name__ == "__main__":
    main()
