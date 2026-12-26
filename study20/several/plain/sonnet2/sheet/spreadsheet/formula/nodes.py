"""Syntax tree of a formula."""
from dataclasses import dataclass
from typing import Any, List, Tuple

from ..refs import Area


@dataclass
class Literal:
    value: Any


@dataclass
class Reference:
    area: Area


@dataclass
class LostReference:
    """`#REF!` standing in place of a reference."""


@dataclass
class Negate:
    operand: Any
    times: int


@dataclass
class Chain:
    """Operators of one precedence level, applied from left to right."""
    first: Any
    rest: List[Tuple[str, Any]]


@dataclass
class Call:
    name: str
    arguments: list
