"""The things read from the files."""
from dataclasses import dataclass, field
from fractions import Fraction


@dataclass
class Use:
    item: str  # lower case
    kind: int
    value: Fraction


@dataclass
class With:
    servings: Fraction
    name: str  # as written


@dataclass
class Recipe:
    name: str
    serves: int = 0
    tags: list = field(default_factory=list)
    ingredients: list = field(default_factory=list)  # Use and With, in order
    steps: list = field(default_factory=list)


@dataclass
class Aisle:
    name: str
    items: list
