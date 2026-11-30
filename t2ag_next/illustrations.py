"""Compatibility alias for t2ag_next.domains.course.illustrations."""
import sys
from .domains.course import illustrations as _implementation
sys.modules[__name__] = _implementation
