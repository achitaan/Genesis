"""SQL for a list of changes, in one of the dialects."""
from .dialects import DIALECTS
from .statements import script

__all__ = ["DIALECTS", "script"]
