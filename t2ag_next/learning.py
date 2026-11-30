"""Compatibility alias for t2ag_next.domains.course.learning."""
import sys
from .domains.course import learning as _implementation
sys.modules[__name__] = _implementation
