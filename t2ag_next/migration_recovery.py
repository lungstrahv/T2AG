"""Compatibility alias for t2ag_next.domains.course.migration_recovery."""
import sys
from .domains.course import migration_recovery as _implementation
sys.modules[__name__] = _implementation
