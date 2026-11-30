"""Compatibility alias for t2ag_next.domains.course.references."""
import sys
from .domains.course import references as _implementation
sys.modules[__name__] = _implementation
