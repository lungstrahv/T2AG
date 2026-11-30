"""Maintenance and audit recovery from the same service snapshot."""
from collections import Counter

from t2ag_next import action_registry
from .state_queries import _entities, _size, working_set


def maintenance_context(state, result, scope, level):
    result["learning_ready"] = False
    result["summary"] = {kind: len(_entities(state, kind)) for kind in ("course", "activity", "reading", "engagement", "group", "binding", "pattern", "issue", "rule", "rule_contract", "external")}
    result["navigation"] = ["home", "read memory", "read skills", "read methods", "read interfaces"]
    result["working_set"] = working_set(state, scope=scope, limit=12 if level in ("critical", "L0") else None)
    if action_registry.CURRENT >= 5:
        from .doctor import maintenance_advisories

        advisories = maintenance_advisories(state)
        if advisories:
            result["maintenance_advisories"] = {
                "counts": dict(sorted(Counter(row["code"] for row in advisories).items())),
                "items": advisories[:8] if level in ("critical", "L0") else advisories,
            }
    return _size(result, state)
