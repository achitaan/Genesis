"""Process deposits, withdrawals, transfers and undos from stdin.

Money received by deposit or transfer creates the account if needed. Undo
restores the earlier state exactly, so it also removes an account that the
undone operation created.
"""

import sys
from decimal import Decimal


def apply(balances, source, target, amount):
    """Move amount from source to target; either may be None (outside the bank).

    Return the previous balances of the accounts involved (None for an account
    that did not exist), or None if the operation is rejected.
    """
    if source is not None and (source not in balances or balances[source] < amount):
        return None
    before = {
        name: balances.get(name) for name in (source, target) if name is not None
    }
    if source is not None:
        balances[source] -= amount
    if target is not None:
        balances[target] = balances.get(target, Decimal(0)) + amount
    return before


def restore(balances, before):
    for name, balance in before.items():
        if balance is None:
            del balances[name]
        else:
            balances[name] = balance


def main():
    balances = {}
    history = []
    for number, line in enumerate(sys.stdin, 1):
        match line.split():
            case ["undo"]:
                if history:
                    restore(balances, history.pop())
                else:
                    print("nothing", number)
                continue
            case ["deposit", target, amount]:
                source = None
            case ["withdraw", source, amount]:
                target = None
            case ["transfer", source, target, amount]:
                pass
            case _:
                continue
        before = apply(balances, source, target, Decimal(amount))
        if before is None:
            print("rejected", number)
        else:
            history.append(before)
    for name in sorted(balances):
        print(f"{name} {balances[name]:f}")


if __name__ == "__main__":
    main()
