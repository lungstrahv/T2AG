"""Compatibility alias for t2ag_next.domains.groups.planning."""
import sys
from .domains.groups import planning as _implementation
sys.modules[__name__] = _implementation
