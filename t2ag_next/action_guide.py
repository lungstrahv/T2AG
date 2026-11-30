"""Compatibility alias for t2ag_next.guides.action_guide."""
import sys
from .guides import action_guide as _implementation
sys.modules[__name__] = _implementation
