"""Compatibility alias for t2ag_next.domains.planning."""
import sys
from .domains import planning as _implementation
sys.modules[__name__] = _implementation
