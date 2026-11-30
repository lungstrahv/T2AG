"""Compatibility alias for t2ag_next.domains.support."""
import sys
from .domains import support as _implementation
sys.modules[__name__] = _implementation
