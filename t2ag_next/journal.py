"""Compatibility alias for t2ag_next.core.journal."""
import sys
from .core import journal as _implementation
sys.modules[__name__] = _implementation
