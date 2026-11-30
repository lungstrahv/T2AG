"""Service dispatch and diagnostic views of the domain registry."""
from t2ag_next.runtime_registry import actions, domain_registry

MODULES, ACTION_OWNERS, KIND_OWNERS, CHECK_INPUTS, CHECK_READS = domain_registry()
KNOWN_KINDS = set(KIND_OWNERS)
