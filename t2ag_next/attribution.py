"""Compatibility alias for t2ag_next.domains.course.attribution."""
import sys
from .domains.course import attribution as _implementation
sys.modules[__name__] = _implementation
