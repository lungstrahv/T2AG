"""Pure reading reactions, immutable supplements and attributed source materials.

These checks bind retained statements and source identities, not natural-language
intent or the accuracy of OCR. Read projections must apply disclosure permission.
"""
from copy import deepcopy
from datetime import datetime
import re

from t2ag_next.core.model import fields, require, require_student
from t2ag_next.domains.common import _provenance, _read


STRUCTURED = {"book_id", "document_id", "location", "reaction", "utterance",
              "quote", "quote_status", "supplements", "chapter", "section"}
OPTIONAL = {"quote", "quote_status", "occurred_at", "reply", "chapter", "section"}
NOTE_FIELDS = STRUCTURED | OPTIONAL | {"id", "reading_id", "body", "evidence"}
REACTIONS = {"question", "disagree", "feeling", "association", "observation"}


def _text(value, name):
    require(isinstance(value, str) and bool(value.strip()), "READING_NOTE_TEXT",
            f"Provide actual nonempty {name}.")


def _coordinate(value):
    """Compare chapter/section labels without changing retained coordinates."""
    if isinstance(value, str):
        return int(value) if value.isdecimal() else value.casefold()
    return value


def _utterance(request, payload):
    actor = require_student(request, payload["body"])
    utterance = payload.get("utterance")
    require(isinstance(utterance, dict), "READING_UTTERANCE", "Retain the complete statement and its selected sentence.")
    require(set(utterance) <= {"text", "source", "start", "end"}, "READING_UTTERANCE",
            "The complete statement supports only text, source, start and end.")
    fields(utterance, "text", "source", "start", "end")
    _text(utterance["text"], "complete statement")
    _text(utterance["source"], "statement source")
    _text(actor["source"], "actor source")
    start, end = utterance["start"], utterance["end"]
    require(type(start) is int and type(end) is int and 0 <= start < end <= len(utterance["text"]),
            "READING_UTTERANCE", "Use Unicode code-point half-open bounds in the complete statement.")
    require(utterance["source"] == actor["source"], "READING_UTTERANCE_SOURCE",
            "The excerpt and complete statement must share their actual source.")
    require(utterance["text"][start:end] == payload["body"], "READING_UTTERANCE_MISMATCH",
            "The note and actor must exactly match the selected original sentence, including punctuation.")
    return actor


def note_data(state, request, reading):
    """Return a new note's data without mutating the AR or its original notes."""
    from t2ag_next.domains.reading_sources import resolve, validate_location

    payload = request["payload"]
    fields(payload, "reading_id", "body", "evidence")
    _text(payload["body"], "reading note")
    require(bool(payload["evidence"]), "EVIDENCE_REQUIRED", "Retain the note's real source.")
    actor = _provenance(request)
    data = {"reading_id": payload["reading_id"], "body": payload["body"],
            "evidence": deepcopy(payload["evidence"]), "attribution": actor}
    if not STRUCTURED.intersection(payload):
        if actor["role"] == "student":
            require_student(request, payload["body"])
        return data

    require(set(payload) <= NOTE_FIELDS, "READING_NOTE_FIELD", "Unsupported structured note fields; put coordinates inside location.")
    fields(payload, "book_id", "document_id", "location", "utterance")
    for name in ("reading_id", "book_id", "document_id"):
        _text(payload[name], name)
    if "id" in payload:
        _text(payload["id"], "note identity")
    require(isinstance(payload["evidence"], list) and bool(payload["evidence"])
            and all(isinstance(item, str) and bool(item.strip()) or isinstance(item, dict) and bool(item)
                    for item in payload["evidence"]),
            "EVIDENCE_REQUIRED", "Structured notes need an explicit list of actual sources.")
    book, document = resolve(reading, payload["book_id"], payload["document_id"])
    validate_location(payload["location"], book, document)
    data["attribution"] = _utterance(request, payload)
    for name in ("book_id", "document_id", "location", "utterance"):
        data[name] = deepcopy(payload[name])
    if "supplements" in payload:
        _text(payload["supplements"], "original note identity")
        original = _read(state, request, "reading_note", payload["supplements"])
        require(not original.get("supplements"), "READING_SUPPLEMENT_TARGET", "Supplement an original reaction, not another supplement.")
        require(all(original.get(name) == payload[name] for name in ("reading_id", "book_id", "document_id", "location")),
                "READING_SUPPLEMENT_SCOPE", "Supplements retain the original AR, edition, document and location.")
        require("reaction" not in payload, "READING_SUPPLEMENT_TARGET", "A supplement is not another reaction.")
        data["supplements"] = payload["supplements"]
        for name in ("chapter", "section"):
            inherited = original.get(name, original.get("location", {}).get(name))
            if name in payload and inherited is not None:
                require(_coordinate(payload[name]) == _coordinate(inherited), "READING_SUPPLEMENT_SCOPE", "A supplement cannot relocate the original chapter or section.")
            elif name not in payload and name in original:
                data[name] = deepcopy(original[name])
    else:
        require(isinstance(payload.get("reaction"), str) and payload["reaction"] in REACTIONS,
                "READING_REACTION", "Record the reader's reaction category.")
        data["reaction"] = payload["reaction"]

    if "quote_status" in payload:
        require(isinstance(payload["quote_status"], str) and payload["quote_status"] in {"pending", "ocr", "confirmed"},
                "READING_QUOTE_STATUS", "Keep pending, OCR and confirmed quotations distinct.")
    if "quote" in payload:
        _text(payload["quote"], "author quotation")
        require("quote_status" in payload, "READING_QUOTE_STATUS", "A quotation needs its explicit confirmation status.")
    if payload.get("quote_status") in {"ocr", "confirmed"}:
        fields(payload, "quote")
    if "occurred_at" in payload:
        value = payload["occurred_at"]
        try:
            instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (AttributeError, TypeError, ValueError):
            instant = None
        require(instant is not None and instant.tzinfo is not None, "READING_NOTE_TIME", "Use an actual ISO timestamp with timezone.")
    if "reply" in payload:
        _text(payload["reply"], "model reply")
    for name in ("chapter", "section"):
        if name in payload:
            validate_location({name: payload[name]}, book, document)
            if name in payload["location"]:
                require(_coordinate(payload[name]) == _coordinate(payload["location"][name]), "READING_NOTE_LOCATION", "Chapter and section must agree with the trigger location.")
    for name in OPTIONAL.intersection(payload):
        data[name] = deepcopy(payload[name])
    return data


def note_members(state, reading_id, book_id, document_id, *, chapter=None, section=None):
    """Yield borrowed (id, data) pairs for trusted projections, without copying prose.

    Supplements match through their original. Check visibility before accessing
    content and detach only the permitted fields when constructing a view.
    """
    for value in (chapter, section):
        require(value is None or type(value) is int and value > 0 or isinstance(value, str) and bool(value.strip()),
                "READING_NOTE_LOCATION", "Chapter and section queries need an actual coordinate label.")
    originals = {}
    rows = []
    for obj in state.get("objects", {}).values():
        if obj.get("kind") != "reading_note":
            continue
        data = obj["data"]
        if (data.get("reading_id"), data.get("book_id"), data.get("document_id")) != (reading_id, book_id, document_id):
            continue
        rows.append((obj["id"], data))
        if not data.get("supplements"):
            originals[obj["id"]] = data
    for identity, data in rows:
        root = originals.get(data["supplements"]) if data.get("supplements") else data
        if root is None:
            continue
        if any(wanted is not None and _coordinate(root.get(name, root.get("location", {}).get(name))) != _coordinate(wanted)
               for name, wanted in (("chapter", chapter), ("section", section))):
            continue
        yield identity, data


def notes_for(state, reading_id, book_id, document_id, *, chapter=None, section=None):
    """Return complete detached rows. No disclosure authorization is implied."""
    members = note_members(state, reading_id, book_id, document_id, chapter=chapter, section=section)
    return [{**deepcopy(data), "id": identity} for identity, data in members]


def validate_materials(reading, additions):
    """Check persisted material provenance and replacement links, without I/O."""
    from t2ag_next.domains.reading_sources import resolve, validate_location

    # Earlier rules allowed arbitrary resources, including material-shaped
    # dictionaries with unusable or duplicate identities. Leave them untouched:
    # unrelated appends must work, but an ambiguous record cannot be replaced.
    materials, seen, ambiguous = {}, set(), set()
    for resource in reading.get("resources", []):
        if not isinstance(resource, dict):
            continue
        identity = resource.get("identity")
        if not isinstance(identity, str) or not identity.strip():
            continue
        if identity in seen:
            ambiguous.add(identity)
            materials.pop(identity, None)
        else:
            seen.add(identity)
            if resource.get("role") == "material":
                materials[identity] = resource
    for material in additions:
        if not isinstance(material, dict) or material.get("role") != "material":
            continue
        fields(material, "identity", "title", "locator", "book_id", "document_id", "kind", "body", "basis", "source_sha256", "range")
        for name in ("identity", "title", "locator", "body"):
            _text(material[name], name)
        require(bool(material["basis"]), "READING_MATERIAL_SOURCE", "Keep the source basis separate from the generated body.")
        require(isinstance(material["kind"], str) and material["kind"] in {"page_summary", "navigation", "section_guide"},
                "READING_MATERIAL_KIND", "Use a supported material kind.")
        fingerprint = material["source_sha256"]
        require(isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-f]{64}", fingerprint) is not None,
                "READING_MATERIAL_SOURCE", "Bind the verified source document's SHA-256.")
        book, document = resolve(reading, material["book_id"], material["document_id"])
        require(document.get("sha256") == fingerprint, "READING_MATERIAL_SOURCE", "An unknown or changed source cannot support a saved material.")
        extent = material["range"]
        require(isinstance(extent, dict) and set(extent) == {"start", "end"}, "READING_MATERIAL_RANGE", "Retain the actual source range's start and end.")
        for location in extent.values():
            validate_location(location, book, document)
        # Only compare known ordered coordinates; position codes are not sortable.
        for name in ("page", "paragraph"):
            start, end = extent["start"].get(name), extent["end"].get(name)
            if type(start) is int and type(end) is int:
                if name == "paragraph" and extent["start"].get("page") != extent["end"].get("page"):
                    continue
                require(start <= end, "READING_MATERIAL_RANGE", "A material range cannot run backwards.")
        if "original_sections" in material:
            require(isinstance(material["original_sections"], list), "READING_MATERIAL_STRUCTURE", "Keep original sections separate from model reorganization.")
        if "rationale" in material:
            _text(material["rationale"], "reorganization rationale")
        if "conflicts" in material:
            require(isinstance(material["conflicts"], list), "READING_MATERIAL_STRUCTURE", "Keep source conflicts as an explicit list.")
        visited = {material["identity"]}
        current = material
        while "replaces" in current:
            target_id = current["replaces"]
            require(isinstance(target_id, str) and target_id in materials
                    and target_id not in ambiguous and target_id not in visited,
                    "READING_MATERIAL_REPLACEMENT", "A replacement must reference an existing material without a cycle.")
            target = materials[target_id]
            require(all(target.get(name) == material[name] for name in ("book_id", "document_id", "kind")),
                    "READING_MATERIAL_REPLACEMENT", "Replacement materials stay within the same book, document and kind.")
            visited.add(target_id)
            current = target
