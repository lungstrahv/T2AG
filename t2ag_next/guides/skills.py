"""Read-only procedural navigation; neither an executor nor another rule authority.

Built-in task guides, governed custom rules and migrated reference contracts
remain distinct. Source mappings describe responsibility, not proven semantic
equivalence. Discovery never records a rule/method use or grants permission.
"""
from copy import deepcopy
from datetime import date, datetime
import re

from t2ag_next.core.model import DomainError, require
from t2ag_next.guides.skill_assets import SKILL_DOCS, headers, load


_LEGACY_PROTECTION = {"playbook": "ordinary", "core-playbook": "core", "meta-playbook": "meta"}


def _legacy_protection(data):
    """Read only opening header metadata; examples and later prose are not labels."""
    markers, seen_bodies = [], set()
    for source_field in ("body", "original_body"):
        body = data.get(source_field)
        if not isinstance(body, str) or body in seen_bodies:
            continue
        seen_bodies.add(body)
        for line_number, raw in enumerate(body.lstrip("\ufeff").splitlines(), 1):
            if not raw.strip():
                continue
            # Four-space/tab indentation and a fence start an example/body,
            # terminating the opening metadata region rather than scanning it.
            if raw.startswith("\t") or len(raw) - len(raw.lstrip(" ")) >= 4:
                break
            line = raw.strip()
            if line.startswith(">"):
                line = line[1:].lstrip()
            if re.match(r"(?:`{3,}|~{3,})", line):
                break
            if re.match(r"#\s+", line):
                continue
            marker = re.fullmatch(r"\*\*保护级别\*\*\s*[:：]\s*(.*)", line)
            if marker:
                value = marker[1].strip()
                label = re.match(r"(meta-playbook|core-playbook|playbook)(?=$|[\s（(。；;,，.])", value)
                markers.append({"source_field": source_field, "line": line_number,
                                "marker": value, "protection": _LEGACY_PROTECTION[label[1]] if label else None})
            elif not re.match(r"\*\*[^*]+\*\*\s*[:：]", line):
                # Header metadata such as quoted 职能 may precede the marker.
                # A section heading or ordinary paragraph starts the body.
                break
    values = {row["protection"] for row in markers}
    if not markers:
        protection, status, reason = None, "not_declared", "No protection marker in the retained opening header."
    elif None in values:
        protection, status, reason = None, "invalid_marker", "An opening protection marker has an unrecognized value; no level is inferred."
    elif len(values) != 1:
        protection, status, reason = None, "conflict", "Retained opening markers disagree; no level is selected."
    else:
        protection, status, reason = next(iter(values)), "parsed", "Read from retained opening metadata; this does not activate the historical rule."
    return protection, {"source": "legacy_header", "status": status, "reason": reason, "markers": markers}


def _custom_protection(data):
    value = data.get("protection")
    known = isinstance(value, str) and value in {"ordinary", "core", "meta"}
    return value if known else None, {
        "source": "stored_rule", "status": "saved" if known else "not_declared" if value is None else "invalid_value",
        "reason": "Use the saved rule.protection field only; never infer a level from its body or title.",
        "saved_value": deepcopy(value), "maintenance": "gov.rule.*",
    }


# A responsibility index, not a claim that all old prose is now executable.
_CONTRACT_GROUPS = (
    ("first-plan", "planning.py / support.py", "first_run new_course_init book_management", "Plan, sources and type-specific initialization"),
    ("resume-source", "service.context / learning.py", "activity_management context_packet lesson_recover progress_tracking startup_orchestration", "Current route, source closure and exact recovery"),
    ("feedback-save", "learning.py / support.py", "canon_carrier progress_governance", "Original answer, judgment and durable cursor"),
    ("practice-hint", "learning.py / groups.py", "exercise_evidence", "Practice, assistance and exercise evidence"),
    ("exam", "learning.py / groups.py / service.doctor", "exam_bank_spec exam_protocol", "Examination calendar, bank, selection, grading, settlement and attribution"),
    ("retest", "learning.py", "mistake_retest", "Mistakes, class-start checks, variants and retests"),
    ("save-close", "support.py / groups.py", "session_close group_transition course_group_rules", "Distinct activity/course/group closure and remaining work"),
    ("repair", "governance.py / workflows.py", "remediation_governance problemlog_maintenance", "Reproduce, repair, verify and stop repeating failures"),
    ("methods", "support.py / planning.py", "method_distillation keystone_records", "Local/global method evidence, use and calibration"),
    ("project-verify", "support.py", "project_verification environment_assumptions", "Advance project standards and environment boundaries"),
    ("reading-practice", "support.py / reading_bridge.py / cloud.py / continuity.py", "general_learning cross_repo_reference cloud_learning_sync cloud_instructions_template", "Elastic binding and explicit external/compatibility ownership"),
    ("source-ocr", "learning.py / assets.py", "ocr_correct_flow source_page_assets", "Raw source, corrected text, page cache and actual session reading"),
    ("anchor-contract", "docs/entry-teaching.md / service.context / support.py", "anchor_protocol skin_playbook", "Conversational anchors and course-local presentation contracts"),
    ("governance-history", "governance.py / continuity.py / distribution_projection.py", "batch_workorder_spec changelog_management doctor_contracts git_workflow handoff_management host_g1_optional journal_management line_budget naming_conventions okf_adaptation playbook_management rule_admission_gate test_strategy validation_flow", "Governance, navigation, identity, bounded validation and distribution"),
    ("governance-history", "skills.py / workflows.py", "_README t2ag_flow", "Derived human navigation; no independent state authority"),
)


def contract_map():
    """Return every original handbook's owner and task consumer, without activation."""
    return [{"legacy_contract": name + ".md", "owner": owner,
             "consumers": ["builtin/" + skill], "responsibility": meaning,
             "disposition": "responsibility_mapped_reference_retained", "semantic_equivalence_verified": False,
             "historical_text_is_active_rule": False}
            for skill, owner, names, meaning in _CONTRACT_GROUPS for name in names.split()]


def _builtin(header, language, *, full=False):
    name = header["name"]
    identity = header["id"]
    row = {
        "name": name, "title": header["title"][language], "entry": header["entry"], "lane": header["lane"],
        "id": identity, "category": "builtin", "status": "active", "protection": header["protection"],
        "protection_basis": {"source": "product_catalog_declaration", "status": "declared",
                             "reason": header["protection_reason"][language],
                             "maintenance": "development_review_not_gov_rule",
                             "semantic_equivalence_verified": False},
        "automatic_execution": False, "discovery_writes": False,
    }
    if full:
        row.update({key: header[key] for key in ("start", "done", "stop", "checks", "steps", "on_failure")})
        row.update(input=row["start"], output=row["done"], execution="agent_selected_named_actions",
                   asset=next(path for path in SKILL_DOCS if path.endswith(f"/{name}.md")),
                   legacy_contracts=[mapping for mapping in contract_map() if identity in mapping["consumers"]])
        if header["workflow"]:
            row["language"] = language
    return row


def _usage_observation(data, as_of):
    """Observe explicit use days only; discovery never changes lifecycle state."""
    days = []
    for use in data.get("dated_uses", []):
        stamp = use.get("used_at") if isinstance(use, dict) else None
        try:
            moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if moment.tzinfo is not None and moment.date() <= as_of:
                days.append(moment.date())
        except (AttributeError, TypeError, ValueError):
            continue
    last_used = max(days) if days else None
    idle_days = (as_of - last_used).days if last_used else None
    status = ("unknown" if idle_days is None else "active" if idle_days < 14
              else "cold_watch" if idle_days < 40 else "archive_candidate")
    return {"as_of": as_of.isoformat(), "last_used_on": last_used.isoformat() if last_used else None,
            "idle_days": idle_days, "status": status, "source": "dated_uses.used_at",
            "day_basis": "recorded_calendar_date", "automatic_mutation": False}


def _instance_catalog(state, *, full=False, as_of=None):
    for entity in (state or {}).get("objects", {}).values():
        data, kind, identity = entity["data"], entity["kind"], entity["id"]
        if kind == "rule" and data.get("status") == "active":
            protection, basis = _custom_protection(data)
            row = {"id": "rule/" + identity, "title": data.get("title", data.get("owner", identity)),
                           "category": "custom_rule", "status": "active", "inspect": [kind, identity],
                           "protection": protection, "protection_basis": basis,
                           "rule": deepcopy(data) if full else None, "mutation_owner": "gov.rule.*", "automatic_execution": False,
                           "normative_revision": data.get("normative_revision"),
                           "revise": ["action", "gov.rule.update"],
                           "semantic_equivalence_verified": False, "discovery_writes": False}
            if (as_of is not None and protection == "ordinary"
                    and not any(data.get(flag) for flag in ("managed_by", "history_only", "legacy"))):
                row["usage_observation"] = _usage_observation(data, as_of)
            yield row
        elif kind == "rule_contract":
            filename = identity.removesuffix(".md") + ".md"
            protection, basis = _legacy_protection(data)
            yield {"id": "legacy/" + identity, "title": data.get("title", filename),
                           "category": "legacy_reference", "status": "reference_only", "inspect": [kind, identity],
                           "protection": protection, "protection_basis": basis,
                           "contract": deepcopy(data) if full else None, "automatic_execution": False, "discovery_writes": False,
                           "historical_text_is_active_rule": False, "semantic_equivalence_verified": False,
                           "mapping": next((m for m in contract_map() if m["legacy_contract"] == filename), None)}


def list_skills(state=None, *, language="zh", category=None, as_of: date | None = None):
    """Small rows; request get_skill only for the task selected by the user/agent."""
    require(language in {"zh", "en"}, "SKILL_LANGUAGE", "Choose zh or en.")
    require(as_of is None or type(as_of) is date, "SKILL_DATE", "Use a calendar date for as_of.")
    require(category in {None, "builtin", "custom_rule", "legacy_reference"}, "SKILL_CATEGORY", "Unknown skill category.")
    fields = {"id", "title", "category", "status", "protection", "protection_basis",
              "entry", "lane", "inspect", "automatic_execution", "discovery_writes", "usage_observation"}
    rows = []
    if category in {None, "builtin"}:
        rows.extend(_builtin(header, language) for header in headers())
    if category != "builtin":
        rows.extend(row for row in _instance_catalog(state, as_of=as_of) if category is None or row["category"] == category)
    return [{k: deepcopy(v) for k, v in row.items() if k in fields} for row in rows]


def get_skill(identity, state=None, *, language="zh", as_of: date | None = None):
    """Return a fresh full record; it grants no authority and records no use."""
    require(language in {"zh", "en"}, "SKILL_LANGUAGE", "Choose zh or en.")
    require(as_of is None or type(as_of) is date, "SKILL_DATE", "Use a calendar date for as_of.")
    if "/" not in identity or identity.startswith("builtin/"):
        return _builtin(load(identity.removeprefix("builtin/"), language), language, full=True)
    for row in _instance_catalog(state, full=True, as_of=as_of):
        if row["id"] == identity:
            return deepcopy(row)
    raise DomainError("SKILL_NOT_FOUND", f"Unknown skill: {identity}")
