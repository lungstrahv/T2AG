"""Compatibility alias for t2ag_next.guides.skills."""
import sys
from .guides import skills as _implementation
sys.modules[__name__] = _implementation
