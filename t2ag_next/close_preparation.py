"""Compatibility alias for t2ag_next.service.close_preparation."""
import sys
from .service import close_preparation as _implementation
sys.modules[__name__] = _implementation
