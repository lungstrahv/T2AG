"""Shared identifiers for active and retained governance records."""

EVIDENCE_KINDS = {'governance_run', 'governance_verdict', 'version_qualification', 'independent_review'}
LEGACY_ACTIONS = {'issue.open', 'issue.recur', 'issue.resolve', 'rule.register', 'rule.retire', 'rule.use', 'history.record', 'campaign.create', 'campaign.observe'}
# Kinds moved to development/governance/ (REL-030 §3.2): replayed and shown, never written anew.
RETIRED_KINDS = {'evolution', 'adr', 'campaign', 'case_matrix', 'version_record', *EVIDENCE_KINDS, 'validation'}
# Check families that no longer back a new check/tool claim (REL-030 §3.3).
RETIRED_CHECK_FAMILIES = {'rules', 'governance', 'authorization'}  # authorization: registered for --changed, emits no codes (X F1)
