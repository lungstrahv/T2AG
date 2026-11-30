"""Compatibility alias for t2ag_next.core.instance_layout."""
import sys
from .core import instance_layout as _implementation
sys.modules[__name__] = _implementation
