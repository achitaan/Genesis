"""The parts that a formula is made of once it is read."""

from dataclasses import dataclass

from addresses import Area


@dataclass
class Literal:
    value: object


@dataclass
class Reference:
    area: Area


@dataclass
class BrokenReference:
    """`#REF!`"""


@dataclass
class Negation:
    operand: object


@dataclass
class Chain:
    """Operators of one line, worked out from left to right."""

    first: object
    rest: list  # pairs of an operator and its right side


@dataclass
class Call:
    function: str
    arguments: list
