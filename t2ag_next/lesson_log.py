"""Compatibility alias for t2ag_next.projections.lesson_log."""
import sys
from .projections import lesson_log as _implementation
sys.modules[__name__] = _implementation
