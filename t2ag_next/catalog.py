"""Compatibility alias for t2ag_next.projections.catalog."""
import sys
from .projections import catalog as _implementation
sys.modules[__name__] = _implementation
