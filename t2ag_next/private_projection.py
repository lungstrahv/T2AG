"""Compatibility alias for t2ag_next.projections.private_projection."""
import sys
from .projections import private_projection as _implementation
sys.modules[__name__] = _implementation
