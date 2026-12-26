"""Process deposits, withdrawals, transfers and undos from stdin."""

import sys
from decimal import Decimal


class Rejected(Exception):
    """The operation is not allowed in the current state."""


def debit(balances, account, amount):
    if account not in balances or balances[account] < amount:
        raise Rejected
    balances[account] -= amount


def credit(balances, account, amount):
    """Add money to an account, opening it if necessary."""
    balances[account] = balances.get(account, Decimal(0)) + amount


def apply(balances, operation, accounts, amount):
    match operation:
        case "deposit":
            credit(balances, accounts[0], amount)
        case "withdraw":
            debit(balances, accounts[0], amount)
        case "transfer":
            source, target = accounts
            debit(balances, source, amount)
            credit(balances, target, amount)


def restore(balances, saved):
    for account, balance in saved.items():
        if balance is None:
            del balances[account]
        else:
            balances[account] = balance


def main():
    balances = {}
    history = []  # per accepted operation: earlier balances, None if missing
    for number, line in enumerate(sys.stdin, start=1):
        fields = line.split()
        if not fields:
            continue
        if fields == ["undo"]:
            if history:
                restore(balances, history.pop())
            else:
                print("nothing", number)
            continue
        operation, *accounts, amount = fields
        saved = {account: balances.get(account) for account in accounts}
        try:
            apply(balances, operation, accounts, Decimal(amount))
        except Rejected:
            print("rejected", number)
        else:
            history.append(saved)
    for account in sorted(balances):
        print(account, balances[account])


if __name__ == "__main__":
    main()
