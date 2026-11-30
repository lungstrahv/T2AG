"""Compatibility alias for t2ag_next.projections.view_locale."""
import sys
from .projections import view_locale as _implementation
sys.modules[__name__] = _implementation
