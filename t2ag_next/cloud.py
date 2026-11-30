"""Compatibility API for cloud rules and application services."""
from .domains.bridges import cloud as _implementation
globals().update({name: value for name, value in vars(_implementation).items() if not name.startswith("__")})
from .service.cloud import classroom_instructions, sync_event, _sync_failure, _attempt_basis_current
