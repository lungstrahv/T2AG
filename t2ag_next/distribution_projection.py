"""Compatibility alias for t2ag_next.projections.distribution_projection."""
import sys
from .projections import distribution_projection as _implementation
sys.modules[__name__] = _implementation
