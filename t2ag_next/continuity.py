"""Compatibility alias for t2ag_next.domains.course.continuity."""
import sys
from .domains.course import continuity as _implementation
sys.modules[__name__] = _implementation
