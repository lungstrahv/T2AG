"""One evidence-bound repair of legacy problem sections, through the journal."""
from __future__ import annotations

from copy import deepcopy
import re

from t2ag_next.core.journal import Journal
from t2ag_next.migration import _digest, legacy_issue_records
from t2ag_next.core.model import DomainError, put, require


INTERPRETATION = "legacy_issue_sections_v1"


def _result(receipt):
    result = deepcopy(receipt)
    marker = next(e["data"] for e in result["effects"] if e["kind"] == "migration_recovery")
    result["summary"] = {name: deepcopy(marker[name]) for name in
                         ("source", "issue_ids", "created_ids", "updated_ids", "unchanged_ids",
                          "explicit_root_cause_ids", "unknown_root_cause_ids")}
    return result


def recover_legacy_issues(instance, *, actor=None, source=None):
    """Rebuild only untouched imported issues from their retained actual bytes.

    The first caller's attribution is retained. The operation identity binds
    the source and interpretation, so later calls replay the same transaction
    even if other issue work has happened since. A changed original issue or a
    new-system identity collision blocks the entire first repair.
    """
    from t2ag_next import action_registry
    if action_registry.CURRENT >= 6:
        return _recover_governance(instance, actor=actor, source=source)
    journal = Journal(instance)
    initial = journal.read_state()
    sources = [e for e in initial["objects"].values() if e["kind"] == "legacy_file"
               and re.fullmatch(r"(?:main/)?00_core/t2ag_problemlog\.md", e["id"])]
    require(len(sources) == 1, "ISSUE_RECOVERY_SOURCE", "Recovery needs one retained core problem log.")
    source = sources[0]
    source_data = source["data"]
    evidence = {name: source_data[name] for name in
                ("legacy_path", "source_namespace", "snapshot_id", "blob_sha256")}
    raw = journal.read_blob(evidence["blob_sha256"])
    require(len(raw) == source_data["bytes"], "ISSUE_RECOVERY_SOURCE", "Retained source byte count differs.")
    identity = INTERPRETATION + ":" + _digest(evidence)
    request_id = "migration.recover_issues:" + identity
    previous = journal.lookup(request_id)
    if previous is not None:
        return _result(previous)
    try:
        body = raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise DomainError("ISSUE_RECOVERY_ENCODING", "Retained problem log is not UTF-8.") from exc
    records = dict(legacy_issue_records(body, evidence))
    require(bool(records), "ISSUE_RECOVERY_EMPTY", "No named legacy problems were found.")
    migration_key = "migration/" + evidence["snapshot_id"]
    imported = initial["objects"].get(migration_key)
    require(imported is not None and imported["data"].get("source_namespace") == evidence["source_namespace"],
            "ISSUE_RECOVERY_SOURCE", "Retained problem log must belong to its original migration.")
    require(source["version"] == imported["version"], "ISSUE_RECOVERY_CHANGED",
            "The retained source carrier has changed since import; review it before recovery.")
    actor = deepcopy(actor) if actor is not None else {
        "role": "teacher", "source": "recover-legacy-issues caller",
        "text": "Explicit maintenance invocation to recover issues from preserved legacy evidence."}
    require(isinstance(actor, dict) and actor.get("role") in {"teacher", "student"},
            "RECOVERY_ATTRIBUTION", "Keep the actual recovery caller's attribution.")
    source_key = "legacy_file/" + source["id"]
    expected = {name: initial["objects"][name]["version"] for name in
                (source_key, migration_key, *("issue/" + iid for iid in records))
                if name in initial["objects"]}
    request = {"request_id": request_id, "action": "migration.recover_issues", "actor": actor,
               "payload": {"source": evidence, "interpretation": INTERPRETATION}, "expected": expected}

    def plan(state, _request):
        require(state["objects"].get(source_key) == source and
                state["objects"].get(migration_key) == imported, "ISSUE_RECOVERY_CHANGED",
                "Recovery evidence changed; reread the current instance.")
        require(state["objects"].get("migration_recovery/" + identity) is None,
                "ISSUE_RECOVERY_ALREADY_MARKED", "A recovery marker already exists; inspect its transaction.")
        effects, created, updated, unchanged = [], [], [], []
        before = {}
        for iid, data in records.items():
            current = state["objects"].get("issue/" + iid)
            if current is not None:
                require(current["data"].get("legacy") == evidence and
                        current["version"] == imported["version"], "ISSUE_RECOVERY_CHANGED",
                        f"Issue {iid} has subsequent work or another origin; recovery will not overwrite it.")
                before[iid] = {"version": current["version"], "sha256": _digest(current["data"])}
                if current["data"] == data:
                    unchanged.append(iid)
                    continue
                updated.append(iid)
            else:
                created.append(iid)
            effects.append(put("issue", iid, data))
        marker = {"interpretation": INTERPRETATION, "target_kind": "legacy_file", "target_id": source["id"],
                  "source": evidence, "actor": actor, "historical_regrading": False, "future_permission": "none",
                  "evidence_refs": [{"kind": "legacy_file", "id": source["id"], "field": "blob_sha256",
                                     "value_sha256": _digest(evidence["blob_sha256"])}],
                  "issue_ids": sorted(records), "created_ids": sorted(created), "updated_ids": sorted(updated),
                  "unchanged_ids": sorted(unchanged), "before": before,
                  "after_sha256": {iid: _digest(data) for iid, data in records.items()},
                  "explicit_root_cause_ids": sorted(iid for iid, data in records.items()
                                                    if data["root_cause_status"] == "explicit"),
                  "unknown_root_cause_ids": sorted(iid for iid, data in records.items()
                                                   if data["root_cause_status"] == "unknown")}
        effects.append(put("migration_recovery", identity, marker))
        return effects

    return _result(journal.apply(request, plan))


def _recover_governance(instance, *, actor=None, source=None):
    """Recover governance from its retained source digest without opening the main chain."""
    journal = Journal(instance, stream="governance")
    initial = journal.read_state()
    if source is None:
        candidates = { _digest(e["data"]["legacy"]): e["data"]["legacy"]
            for e in initial["objects"].values() if e["kind"] == "issue" and isinstance(e["data"].get("legacy"), dict)
            and re.fullmatch(r"(?:main/)?00_core/t2ag_problemlog\.md", e["data"]["legacy"].get("legacy_path", "")) }
        require(len(candidates) == 1, "ISSUE_RECOVERY_SOURCE", "Supply the original problem-log source evidence when governance has no unique retained source.")
        source = next(iter(candidates.values()))
    require(isinstance(source, dict) and all(source.get(name) for name in ("legacy_path", "source_namespace", "snapshot_id", "blob_sha256")),
            "ISSUE_RECOVERY_SOURCE", "Retain source path, namespace, snapshot and blob digest.")
    evidence = {name: source[name] for name in ("legacy_path", "source_namespace", "snapshot_id", "blob_sha256")}
    raw = journal.read_blob(evidence["blob_sha256"])
    identity = INTERPRETATION + ":" + _digest(evidence)
    request_id = "migration.recover_issues:" + identity
    previous = journal.lookup(request_id)
    if previous is not None:
        return _result(previous)
    try:
        body = raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise DomainError("ISSUE_RECOVERY_ENCODING", "Retained problem log is not UTF-8.") from exc
    records = dict(legacy_issue_records(body, evidence))
    require(bool(records), "ISSUE_RECOVERY_EMPTY", "No named legacy problems were found.")
    # The split preserves the import request identity and its governance effects.
    # Their local revision proves that an issue is still the original import;
    # field presence (including an imported empty occurrences list) cannot do so.
    imported = journal.lookup("migration:" + evidence["snapshot_id"], include_request=True)
    imported_issues = {}
    if imported is not None and imported["request"]["action"] == "migration.install.verified" \
            and imported["request"]["payload"].get("snapshot_id") == evidence["snapshot_id"]:
        imported_issues = {effect["id"]: effect["data"] for effect in imported["effects"]
                           if effect["kind"] == "issue" and effect["data"].get("legacy") == evidence}
    actor = deepcopy(actor) if actor is not None else {"role": "teacher", "source": "recover-legacy-issues caller",
        "text": "Explicit maintenance invocation to recover issues from preserved legacy evidence."}
    require(isinstance(actor, dict) and actor.get("role") in {"teacher", "student"}, "RECOVERY_ATTRIBUTION", "Keep the actual recovery caller's attribution.")
    expected = {"issue/" + iid: initial["objects"]["issue/" + iid]["version"] for iid in records if "issue/" + iid in initial["objects"]}
    request = {"request_id": request_id, "action": "migration.recover_issues", "actor": actor,
        "payload": {"source": evidence, "interpretation": INTERPRETATION}, "expected": expected}

    def plan(state, request):
        require("migration_recovery/" + identity not in state["objects"], "ISSUE_RECOVERY_ALREADY_MARKED", "Inspect the existing recovery marker.")
        effects, created, updated, unchanged, before = [], [], [], [], {}
        for iid, data in records.items():
            old = state["objects"].get("issue/" + iid)
            if old is not None:
                current = old["data"]
                require(iid in imported_issues and old["version"] == imported["revision"]
                        and current == imported_issues[iid],
                        "ISSUE_RECOVERY_CHANGED", "Only an unchanged original imported issue can be rebuilt from its retained source.")
                before[iid] = {"version": old["version"], "sha256": _digest(current)}
                if current == data:
                    unchanged.append(iid)
                    continue
                updated.append(iid)
            else:
                created.append(iid)
            effects.append(put("issue", iid, data))
        marker = {"interpretation": INTERPRETATION, "target_kind": "legacy_file", "target_id": evidence["legacy_path"],
            "source": evidence, "actor": actor, "historical_regrading": False, "future_permission": "none",
            "evidence_refs": [{"kind": "legacy_file", "id": evidence["legacy_path"], "field": "blob_sha256", "value_sha256": _digest(evidence["blob_sha256"])}],
            "issue_ids": sorted(records), "created_ids": sorted(created), "updated_ids": sorted(updated), "unchanged_ids": sorted(unchanged),
            "before": before, "after_sha256": {iid: _digest(data) for iid, data in records.items()},
            "explicit_root_cause_ids": sorted(iid for iid, data in records.items() if data["root_cause_status"] == "explicit"),
            "unknown_root_cause_ids": sorted(iid for iid, data in records.items() if data["root_cause_status"] == "unknown")}
        return effects + [put("migration_recovery", identity, marker)]

    return _result(journal.apply(request, plan))
