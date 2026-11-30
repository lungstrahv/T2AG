"""Compatibility alias for t2ag_next.service.assets."""
import sys
from .service import assets as _implementation
sys.modules[__name__] = _implementation
