"""Compatibility alias for t2ag_next.core.staging."""
import sys
from .core import staging as _implementation
sys.modules[__name__] = _implementation
