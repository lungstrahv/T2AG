"""Compatibility alias for t2ag_next.domains.course.knowledge."""
import sys
from .domains.course import knowledge as _implementation
sys.modules[__name__] = _implementation
