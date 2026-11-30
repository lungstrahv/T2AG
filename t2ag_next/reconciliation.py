"""Compatibility alias for t2ag_next.domains.governance.reconciliation."""
import sys
from .domains.governance import reconciliation as _implementation
sys.modules[__name__] = _implementation
