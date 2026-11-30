"""Compatibility alias for t2ag_next.projections.views."""
import sys
from .projections import views as _implementation
sys.modules[__name__] = _implementation
