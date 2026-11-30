"""Compatibility alias for t2ag_next.service.issue_recovery."""
import sys
from .service import issue_recovery as _implementation
sys.modules[__name__] = _implementation
