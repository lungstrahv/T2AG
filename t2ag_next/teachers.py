"""Compatibility alias for t2ag_next.domains.student.teachers."""
import sys
from .domains.student import teachers as _implementation
sys.modules[__name__] = _implementation
