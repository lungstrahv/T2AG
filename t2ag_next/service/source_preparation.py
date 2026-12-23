"""Read-only source checks and explicit, attributed page-revision drafts.

These helpers neither inspect images nor certify a teacher's observations.
The returned batch still goes through the ordinary domain and journal gates.
"""
from copy import deepcopy

from t2ag_next.core.model import DomainError, fields, get, key, require, version
from t2ag_next.domains.course.learning import validate_current_page, validate_edition_check


def source_delivery_candidate(state, page_id):
    """Static scan.record fields only; the teacher supplies actual delivery facts."""
    page = validate_current_page(state, page_id)
    source = get(state, "source", page["source_id"])
    candidate = {"page_id": page_id, "source_document_sha256": source["content_sha256"],
                 "printed_page_label": page["printed_page_label"]}
    if page.get("render_blob_sha256"):
        candidate.update(form="render_png", blob_sha256=page["render_blob_sha256"], whole_page=True)
    elif page.get("layout_critical") is False:
        candidate.update(form="verified_text", content=page["verified_text"])
    else:
        candidate.update(form="pdf_direct", whole_page=True)
    return {"candidate": candidate, "requires_actual_fields": ["session_id", "host_reference"],
            "current_session_consumed": False, "delivery_authorization": "not_granted"}


def check_source_editions(state, receipts):
    """Check each receipt against one snapshot without hiding other page failures."""
    require(isinstance(receipts, list) and bool(receipts), "INVALID_LIST",
            "Supply a nonempty list of page receipts.")
    seen = set()
    for receipt in receipts:
        fields(receipt, "page_id")
        page_id = receipt["page_id"]
        require(isinstance(page_id, str) and bool(page_id.strip()), "INVALID_ID",
                "Each receipt needs a page identity.")
        require(page_id not in seen, "RECEIPT_COVERAGE", "A page may occur only once in a check batch.")
        seen.add(page_id)
    results = []
    for receipt in receipts:
        page_id = receipt["page_id"]
        row = {"page_id": page_id}
        try:
            require(set(receipt) <= {"page_id", "reference", "verified_text_sha256",
                                     "source_document_sha256", "edition_check"},
                    "INVALID_PAYLOAD", "A batch row accepts only one page's receipt fields.")
            fields(receipt, "reference", "verified_text_sha256", "source_document_sha256")
            require(isinstance(receipt["reference"], str) and bool(receipt["reference"].strip()),
                    "INVALID_TEXT", "Each batch receipt needs a nonempty actual reading reference.")
            page = validate_current_page(state, page_id)
            source = get(state, "source", page["source_id"])
            row.update(source_id=page["source_id"], pdf_page_index=page["pdf_page_index"],
                       page_head_version=version(state, "page_head", f"{page['source_id']}/{page['pdf_page_index']}"),
                       verified_text_sha256=page["verified_text_sha256"],
                       source_document_sha256=source["content_sha256"],
                       render_blob_sha256=page.get("render_blob_sha256"))
            row.update(validate_edition_check(page, receipt, source["content_sha256"]))
            row.update(status="passed" if row.get("checked") else "not_applicable",
                       delivery=source_delivery_candidate(state, page_id))
        except DomainError as error:
            row.update(error.as_dict())
            row["status"] = "blocked" if error.code in {"NOT_FOUND", "PAGE_SUPERSEDED", "MIGRATION_RECONCILIATION_REQUIRED"} else "failed"
        results.append(row)
    return {"ok": all(row["ok"] for row in results), "read_only": True,
            "all_checked": all(row["ok"] and row.get("checked") is True for row in results),
            "revision": state["revision"], "results": results}


# Copy only immutable physical-page/render metadata. Old OCR lineage, teacher
# verification and the learner's text-only confirmation belong to the old text.
_INHERITED = (
    "source_id", "pdf_page_index", "printed_page_label", "render_blob_sha256",
    "render_profile", "render_parameters", "pixel_width", "pixel_height", "media_box_points", "ppi", "render_bytes",
)
_EXPLICIT = (
    "verified_text", "correction_reason", "verification", "printed_page_label",
    "layout_critical", "layout_critical_source", "layout_confirmation",
)


def _student_evidence(evidence, name):
    """Validate supplied attribution without inventing or interpreting consent."""
    require(isinstance(evidence, dict), "INVALID_PAYLOAD", f"Supply {name} as an evidence object.")
    student = evidence.get("student")
    require(isinstance(student, dict) and student.get("role") == "student", "STUDENT_DECISION_REQUIRED",
            f"{name} requires the actual student's attribution.")
    require(all(isinstance(student.get(field), str) and bool(student[field].strip())
                for field in ("source", "text")), "INVALID_ACTOR",
            f"{name}.student source and text must be nonempty strings.")


def draft_page_revisions(state, spec):
    """Build page.register steps, optionally followed by an explicitly named Scope.

    Each pages item names page_id (old) and new_page_id and supplies the teacher's
    actual verified_text, correction_reason and verification, with an optional
    actor overriding the top-level attribution. No reading, consent,
    verification, observations or Scope membership is invented by this function.
    """
    fields(spec, "request_id", "actor", "pages")
    require(set(spec) <= {"request_id", "actor", "pages", "basis_expected", "scope"},
            "INVALID_PAYLOAD", "Page revision drafts accept pages and an optional explicit scope.")
    pages = spec["pages"]
    require(isinstance(pages, list) and bool(pages), "INVALID_LIST", "Supply at least one page revision.")
    basis = spec.get("basis_expected", {})
    require(isinstance(basis, dict), "INVALID_EXPECTED", "Provide object versions in basis_expected.")
    basis = deepcopy(basis)
    steps, old_ids, new_ids = [], set(), set()
    for item in pages:
        fields(item, "page_id", "new_page_id", "verified_text", "correction_reason", "verification")
        require(set(item) <= {"page_id", "new_page_id", "actor", *_EXPLICIT}, "INVALID_PAYLOAD",
                "Page revision identity and rendering come from the current original page.")
        verification = item["verification"]
        require(isinstance(verification, dict), "INVALID_VERIFICATION", "Verification must identify its evidence.")
        fields(verification, "status", "reference", "source_document_sha256")
        require(isinstance(verification["reference"], str) and bool(verification["reference"].strip()),
                "INVALID_TEXT", "A nonempty text reference to the actual page verification is required.")
        if "layout_confirmation" in item:
            _student_evidence(item["layout_confirmation"], "layout_confirmation")
        old_id, new_id = item["page_id"], item["new_page_id"]
        require(all(isinstance(value, str) and bool(value.strip()) for value in (old_id, new_id)),
                "INVALID_ID", "Name the old and new immutable page identities.")
        require(old_id not in old_ids and new_id not in new_ids, "INVALID_PAYLOAD",
                "Each old page and each new page identity may occur only once.")
        old_ids.add(old_id)
        new_ids.add(new_id)
        page = validate_current_page(state, old_id)
        # page.register itself need not read the old immutable page. Bind the
        # metadata read here too; leave caller-supplied mismatches for the common
        # draft validator to reject rather than silently refreshing them.
        for kind, identity in (("page", old_id), ("source", page["source_id"]),
                               ("page_head", f"{page['source_id']}/{page['pdf_page_index']}")):
            basis.setdefault(key(kind, identity), version(state, kind, identity))
        payload = {name: deepcopy(page[name]) for name in _INHERITED if name in page}
        if page.get("render_blob_sha256") and page.get("layout_critical") is True:
            payload["layout_critical"] = True
            if "layout_critical_source" in page:
                payload["layout_critical_source"] = deepcopy(page["layout_critical_source"])
        payload.update({name: deepcopy(item[name]) for name in _EXPLICIT if name in item})
        payload.update(page_id=new_id, supersedes_page_id=old_id)
        label = payload["printed_page_label"]
        require(type(label) is int or (isinstance(label, str) and bool(label.strip())), "INVALID_PAYLOAD",
                "printed_page_label must be nonempty text or an integer, never a boolean or container.")
        steps.append(("page.register", payload, deepcopy(item.get("actor", spec["actor"]))))
    if "scope" in spec:
        scope = spec["scope"]
        require(isinstance(scope, dict), "INVALID_PAYLOAD", "Supply the complete scope.create payload.")
        require(set(scope) <= {"scope_id", "activity_id", "source_id", "page_ids", "current_page_id", "size_authorization"},
                "INVALID_PAYLOAD", "Scope uses the top-level teacher actor; supply only scope.create fields.")
        if "size_authorization" in scope:
            authorization = scope["size_authorization"]
            _student_evidence(authorization, "size_authorization")
            if "pages" in authorization:
                fields(scope, "page_ids")
                require(isinstance(scope["page_ids"], list), "INVALID_LIST", "Scope page_ids must be a list.")
                require(type(authorization["pages"]) is int and authorization["pages"] == len(scope["page_ids"]),
                        "SCOPE_SIZE", "Explicit size_authorization.pages must equal this Scope's page count.")
        steps.append(("scope.create", deepcopy(scope), deepcopy(spec["actor"])))
    # Import lazily to keep checking usable independently of draft assembly.
    from .preparation_draft import draft_batch

    batch = draft_batch(state, spec["request_id"], steps, basis_expected=basis)
    return {"ok": True, "read_only": True, "source_revision": state["revision"], "batch": batch}
