"""Compatibility alias for t2ag_next.core.localization."""
import sys
from .core import localization as _implementation
sys.modules[__name__] = _implementation
