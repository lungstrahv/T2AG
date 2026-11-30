"""Compatibility alias for t2ag_next.core.model."""
import sys
from .core import model as _implementation
sys.modules[__name__] = _implementation
