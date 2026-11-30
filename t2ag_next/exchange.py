"""Compatibility alias for t2ag_next.domains.bridges.exchange."""
import sys
from .domains.bridges import exchange as _implementation
sys.modules[__name__] = _implementation
