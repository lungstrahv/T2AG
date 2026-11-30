"""Compatibility alias for t2ag_next.projections.lesson_layers."""
import sys
from .projections import lesson_layers as _implementation
sys.modules[__name__] = _implementation
