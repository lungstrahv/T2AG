"""Compatibility alias for t2ag_next.domains.compounding."""
import sys
from .domains import compounding as _implementation
sys.modules[__name__] = _implementation
