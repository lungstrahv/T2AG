"""Compatibility alias for t2ag_next.domains.governance.rules."""
import sys
from .domains.governance import rules as _implementation
sys.modules[__name__] = _implementation
