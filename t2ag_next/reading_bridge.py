"""Compatibility alias for t2ag_next.domains.bridges.reading_bridge."""
import sys
from .domains.bridges import reading_bridge as _implementation
sys.modules[__name__] = _implementation
