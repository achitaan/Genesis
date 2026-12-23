#!/usr/bin/env python3
"""Process bank operations with undo."""
import sys
from decimal import Decimal


def apply_operation(balances, parts):
    """Apply one operation; return the previous state, or None if rejected."""
    command, amount = parts[0], Decimal(parts[-1])
    if command == "deposit":
        changes = [(parts[1], amount)]
    elif command == "withdraw":
        if parts[1] not in balances:
            return None
        changes = [(parts[1], -amount)]
    else:
        if parts[1] not in balances:
            return None
        changes = [(parts[1], -amount), (parts[2], amount)]

    updated = {}
    for account, delta in changes:
        updated[account] = updated.get(account, balances.get(account, 0)) + delta
    if any(balance < 0 for balance in updated.values()):
        return None
    # An account only comes into existence once it receives money.
    updated = {account: balance for account, balance in updated.items()
               if account in balances or balance > 0}
    previous = {account: balances.get(account) for account in updated}
    balances.update(updated)
    return previous


def main():
    balances = {}
    history = []
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "undo":
            if not history:
                print("nothing", number)
                continue
            for account, balance in history.pop().items():
                if balance is None:
                    del balances[account]
                else:
                    balances[account] = balance
        else:
            previous = apply_operation(balances, parts)
            if previous is None:
                print("rejected", number)
            else:
                history.append(previous)
    for account in sorted(balances):
        print(account, balances[account])


if __name__ == "__main__":
    main()
