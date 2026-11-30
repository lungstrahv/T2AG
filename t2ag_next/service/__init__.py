"""Compatible service API, split by responsibility in W-6."""
from t2ag_next.core.journal import Journal
from t2ag_next.domains import support
from t2ag_next.projections.state import projection, refresh

from .context import ENTRY_LANES, _ContextObjects, context, context_from_snapshot
from .context_teach import teaching_readiness
from .doctor import (
    _check_scope, _selected_checks, _validator_fingerprint, check_plan,
    check_state_basis, doctor, validate_check_plan,
)
from .execute import dispatch, execute, prepare_close, error_response
from .batch_dispatch import execute_batch
from .registry import CHECK_INPUTS, CHECK_READS, KNOWN_KINDS, MODULES, actions
from .state_queries import (
    _effective_cursor, _entities, _group_display_day, _size, related_activities, resolve, working_set,
)
