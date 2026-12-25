"""The parts of an expression."""

from dataclasses import dataclass

from formula.reference import Reference


@dataclass(frozen=True)
class Constant:
    value: object


@dataclass(frozen=True)
class ReferenceNode:
    reference: Reference


@dataclass(frozen=True)
class Negation:
    operand: object


@dataclass(frozen=True)
class Operation:
    sign: str
    left: object
    right: object


@dataclass(frozen=True)
class Call:
    function: str
    arguments: tuple


@dataclass(frozen=True)
class Formula:
    expression: object
    areas: tuple  # the areas of all references written in it
