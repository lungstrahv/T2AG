"""Compatibility alias for t2ag_next.guides.workflows."""
import sys
from .guides import workflows as _implementation
sys.modules[__name__] = _implementation
