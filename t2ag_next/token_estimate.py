"""Compatibility alias for t2ag_next.guides.token_estimate."""
import sys
from .guides import token_estimate as _implementation
sys.modules[__name__] = _implementation
