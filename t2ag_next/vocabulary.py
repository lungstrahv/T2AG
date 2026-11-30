"""Compatibility alias for t2ag_next.domains.student.vocabulary."""
import sys
from .domains.student import vocabulary as _implementation
sys.modules[__name__] = _implementation
